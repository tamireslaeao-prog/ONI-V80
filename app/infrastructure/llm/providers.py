"""
ONI v2.0 - LLM Providers with Key Rotation and Intelligent Fallback
Support for multiple API keys per provider with automatic rotation on failure.
Fallback chain: OpenRouter → Gemini → Local
"""
import os
import asyncio
from abc import ABC, abstractmethod
from typing import Any, Optional, List
from dataclasses import dataclass, field
import time

import httpx
import structlog

from app.infrastructure.llm.base import GenerationConfig, GenerationResult

logger = structlog.get_logger()


class IntelligentRateLimiter:
    """Rate limiter that learns and prevents 429 errors."""
    
    def __init__(self, requests_per_minute: int = 10):
        self.requests_per_minute = requests_per_minute
        self.request_timestamps: List[float] = []
        self.cooldown_until: Optional[float] = None
        self.adaptive_delay = 1.0  # Start with 1s
        self.min_delay = 0.5
        self.max_delay = 30.0
    
    async def wait_if_needed(self) -> None:
        """Smart wait before making a request."""
        now = time.time()
        
        # If in cooldown, wait
        if self.cooldown_until and now < self.cooldown_until:
            wait_time = self.cooldown_until - now
            logger.info("rate_limiter_cooldown", wait_seconds=round(wait_time, 1))
            await asyncio.sleep(wait_time)
            self.cooldown_until = None
            return
        
        # Remove old timestamps (60s window)
        self.request_timestamps = [
            t for t in self.request_timestamps 
            if now - t < 60
        ]
        
        # If too many recent requests, wait
        if len(self.request_timestamps) >= self.requests_per_minute:
            oldest = self.request_timestamps[0]
            wait_time = 60 - (now - oldest) + 1  # +1s buffer
            if wait_time > 0:
                logger.info("rate_limiter_throttle", wait_seconds=round(wait_time, 1))
                await asyncio.sleep(wait_time)
        
        # Apply adaptive delay
        if self.adaptive_delay > self.min_delay:
            await asyncio.sleep(self.adaptive_delay)
        
        # Record this request
        self.request_timestamps.append(time.time())
    
    def on_429_error(self) -> None:
        """Increase delay when receiving 429."""
        self.adaptive_delay = min(self.max_delay, self.adaptive_delay * 2)
        self.cooldown_until = time.time() + 30  # 30s cooldown
        logger.warning("rate_limiter_429", 
                      cooldown_seconds=30, 
                      new_delay=round(self.adaptive_delay, 1))
    
    def on_success(self) -> None:
        """Gradually reduce delay after success."""
        self.adaptive_delay = max(self.min_delay, self.adaptive_delay * 0.9)
    
    def reset(self) -> None:
        """Reset rate limiter state."""
        self.request_timestamps = []
        self.cooldown_until = None
        self.adaptive_delay = 1.0




@dataclass
class APIKeyPool:
    """Manages a pool of API keys with rotation on failure."""
    keys: List[str] = field(default_factory=list)
    current_index: int = 0
    failed_keys: dict = field(default_factory=dict)  # key -> failure_time
    cooldown_seconds: int = 60  # Time before retrying a failed key
    
    def add_key(self, key: str) -> None:
        """Add a key to the pool if not empty."""
        if key and key not in self.keys:
            self.keys.append(key)
    
    def get_current_key(self) -> Optional[str]:
        """Get the current active key, skipping failed ones."""
        if not self.keys:
            return None
        
        now = time.time()
        attempts = 0
        
        while attempts < len(self.keys):
            key = self.keys[self.current_index]
            
            # Check if key is in cooldown
            if key in self.failed_keys:
                if now - self.failed_keys[key] > self.cooldown_seconds:
                    # Cooldown expired, try again
                    del self.failed_keys[key]
                else:
                    # Still in cooldown, skip
                    self._rotate()
                    attempts += 1
                    continue
            
            return key
        
        # All keys are in cooldown, return the first one anyway
        return self.keys[0] if self.keys else None
    
    def mark_failed(self, key: str) -> None:
        """Mark a key as failed and rotate to next."""
        self.failed_keys[key] = time.time()
        self._rotate()
        logger.warning("api_key_failed_rotating", 
                      failed_keys=len(self.failed_keys), 
                      total_keys=len(self.keys))
    
    def _rotate(self) -> None:
        """Move to the next key."""
        if self.keys:
            self.current_index = (self.current_index + 1) % len(self.keys)
    
    @property
    def has_keys(self) -> bool:
        return len(self.keys) > 0
    
    @property
    def all_keys_exhausted(self) -> bool:
        """Check if all keys are currently in cooldown."""
        if not self.keys:
            return True
        now = time.time()
        return all(
            key in self.failed_keys and (now - self.failed_keys[key]) < self.cooldown_seconds
            for key in self.keys
        )


class LLMProvider(ABC):
    """Abstract base class for LLM providers."""
    
    @property
    @abstractmethod
    def name(self) -> str:
        """Provider name."""
        pass
    
    @property
    @abstractmethod
    def is_available(self) -> bool:
        """Check if provider is configured and available."""
        pass
    
    @abstractmethod
    async def generate(self, prompt: str, config: GenerationConfig | None = None) -> GenerationResult:
        """Generate text completion."""
        pass


class GeminiProvider(LLMProvider):
    """Google Gemini API provider with key rotation."""
    
    def __init__(self, api_keys: List[str] | None = None, model: str = "gemini-2.0-flash-exp"):
        self._key_pool = APIKeyPool()
        self._model = os.getenv("GEMINI_MODEL", model)
        self._base_url = "https://generativelanguage.googleapis.com/v1beta"
        
        # Load keys from various sources
        keys = api_keys or []
        
        # Add keys from environment (GEMINI_API_KEY, GEMINI_API_KEY_1, GEMINI_API_KEY_2, ...)
        for suffix in ["", "_1", "_2", "_3", "_4", "_5"]:
            key = os.getenv(f"GEMINI_API_KEY{suffix}", "")
            if key:
                self._key_pool.add_key(key)
        
        # Add explicitly provided keys
        for key in keys:
            self._key_pool.add_key(key)
        
        logger.info("gemini_provider_init", keys_loaded=len(self._key_pool.keys), model=self._model)
    
    @property
    def name(self) -> str:
        return f"Gemini ({self._model})"
    
    @property
    def is_available(self) -> bool:
        """Available if has keys and not all are exhausted."""
        return self._key_pool.has_keys and not self._key_pool.all_keys_exhausted
    
    async def generate(self, prompt: str, config: GenerationConfig | None = None, **kwargs) -> GenerationResult:
        config = config or GenerationConfig()
        
        api_key = self._key_pool.get_current_key()
        if not api_key:
            raise RuntimeError("No Gemini API keys available")
        
        url = f"{self._base_url}/models/{self._model}:generateContent"
        
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": config.temperature,
                "maxOutputTokens": config.max_tokens,
                "topP": config.top_p,
            }
        }
        
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                response = await client.post(
                    url,
                    json=payload,
                    params={"key": api_key},
                    headers={"Content-Type": "application/json"}
                )
                response.raise_for_status()
                data = response.json()
            
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            
            return GenerationResult(
                text=text,
                tokens_generated=len(text) // 4,
                tokens_prompt=len(prompt) // 4,
                generation_time_ms=0,
                finish_reason="stop",
                metadata={"provider": "gemini", "model": self._model}
            )
        except httpx.HTTPStatusError as e:
            if e.response.status_code in [429, 401, 403, 404]:
                self._key_pool.mark_failed(api_key)
            raise


class OpenRouterProvider(LLMProvider):
    """OpenRouter API provider with key rotation."""
    
    FREE_MODELS = [
        "mistralai/mistral-7b-instruct:free",
        "google/gemma-7b-it:free", 
        "meta-llama/llama-3-8b-instruct:free",
    ]
    
    def __init__(self, api_keys: List[str] | None = None, model: str | None = None):
        self._key_pool = APIKeyPool()
        self._model = model or os.getenv("OPENROUTER_MODEL", self.FREE_MODELS[0])
        self._base_url = "https://openrouter.ai/api/v1"
        
        # Load keys from various sources
        keys = api_keys or []
        
        # Add keys from environment
        for suffix in ["", "_1", "_2", "_3", "_4", "_5"]:
            key = os.getenv(f"OPENROUTER_API_KEY{suffix}", "")
            if key:
                self._key_pool.add_key(key)
        
        # Add explicitly provided keys
        for key in keys:
            self._key_pool.add_key(key)
        
        logger.info("openrouter_provider_init", keys_loaded=len(self._key_pool.keys))
    
    @property
    def name(self) -> str:
        return f"OpenRouter ({self._model})"
    
    @property
    def is_available(self) -> bool:
        """Available if has keys and not all are exhausted."""
        return self._key_pool.has_keys and not self._key_pool.all_keys_exhausted
    
    async def generate(self, prompt: str, config: GenerationConfig | None = None, **kwargs) -> GenerationResult:
        config = config or GenerationConfig()
        
        api_key = self._key_pool.get_current_key()
        if not api_key:
            raise RuntimeError("No OpenRouter API keys available")
        
        payload = {
            "model": self._model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": config.max_tokens,
            "temperature": config.temperature,
            "top_p": config.top_p,
        }
        
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/oni-agent",
            "X-Title": "ONI Desktop Agent"
        }
        
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                response = await client.post(
                    f"{self._base_url}/chat/completions",
                    json=payload,
                    headers=headers
                )
                response.raise_for_status()
                data = response.json()
            
            text = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
            
            return GenerationResult(
                text=text,
                tokens_generated=usage.get("completion_tokens", len(text) // 4),
                tokens_prompt=usage.get("prompt_tokens", len(prompt) // 4),
                generation_time_ms=0,
                finish_reason=data["choices"][0].get("finish_reason", "stop"),
                metadata={"provider": "openrouter", "model": self._model}
            )
        except httpx.HTTPStatusError as e:
            if e.response.status_code in [429, 401, 403]:
                self._key_pool.mark_failed(api_key)
            raise


class HuggingFaceProvider(LLMProvider):
    """HuggingFace Inference API provider."""
    
    FREE_MODELS = [
        "mistralai/Mistral-7B-Instruct-v0.2",
        "meta-llama/Llama-2-7b-chat-hf",
    ]
    
    def __init__(self, api_key: str | None = None, model: str | None = None):
        self._api_key = api_key or os.getenv("HUGGINGFACE_API_KEY", "")
        self._model = model or os.getenv("HUGGINGFACE_MODEL", self.FREE_MODELS[0])
        self._base_url = "https://api-inference.huggingface.co/models"
    
    @property
    def name(self) -> str:
        return f"HuggingFace ({self._model.split('/')[-1]})"
    
    @property
    def is_available(self) -> bool:
        return bool(self._api_key)
    
    async def generate(self, prompt: str, config: GenerationConfig | None = None, **kwargs) -> GenerationResult:
        config = config or GenerationConfig()
        
        payload = {
            "inputs": prompt,
            "parameters": {
                "max_new_tokens": config.max_tokens,
                "temperature": config.temperature,
                "top_p": config.top_p,
                "return_full_text": False,
            }
        }
        
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json"
        }
        
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                f"{self._base_url}/{self._model}",
                json=payload,
                headers=headers
            )
            response.raise_for_status()
            data = response.json()
        
        if isinstance(data, list):
            text = data[0].get("generated_text", "")
        else:
            text = data.get("generated_text", "")
        
        return GenerationResult(
            text=text,
            tokens_generated=len(text) // 4,
            tokens_prompt=len(prompt) // 4,
            generation_time_ms=0,
            finish_reason="stop",
            metadata={"provider": "huggingface", "model": self._model}
        )


class LocalLlamaProvider(LLMProvider):
    """Local llama.cpp provider wrapper."""
    
    def __init__(self, llama_engine: Any = None):
        self._engine = llama_engine
    
    @property
    def name(self) -> str:
        if self._engine:
            return f"Local ({self._engine.model_name})"
        return "Local (not loaded)"
    
    @property
    def is_available(self) -> bool:
        return self._engine is not None and self._engine.is_loaded
    
    async def generate(self, prompt: str, config: GenerationConfig | None = None) -> GenerationResult:
        if not self._engine:
            raise RuntimeError("Local LLM engine not loaded")
        return await self._engine.generate(prompt, config)


class LLMManagerWithFallback:
    """
    Manager for multiple LLM providers with intelligent fallback.
    
    Fallback chain: OpenRouter → Gemini → Local
    Each provider has key rotation for multiple API keys.
    """
    
    def __init__(self):
        self._providers: dict[str, LLMProvider] = {}
        self._fallback_order: List[str] = ["openrouter", "gemini", "local"]
        self._current_provider: str | None = None
        self._rate_limiter = IntelligentRateLimiter(requests_per_minute=10)
    
    def register_provider(self, name: str, provider: LLMProvider) -> None:
        """Register an LLM provider."""
        self._providers[name] = provider
        logger.info("llm_provider_registered", 
                   name=name, 
                   available=provider.is_available,
                   provider_name=provider.name)
    
    def set_fallback_order(self, order: List[str]) -> None:
        """Set the fallback order for providers."""
        self._fallback_order = order
        logger.info("fallback_order_set", order=order)
    
    @property
    def available_providers(self) -> list[str]:
        """Get list of available providers."""
        return [name for name, p in self._providers.items() if p.is_available]
    
    def get_provider(self, name: str | None = None) -> LLMProvider | None:
        """Get a specific provider or the first available in fallback chain."""
        if name and name in self._providers:
            return self._providers[name] if self._providers[name].is_available else None
        
        # Return first available in fallback order
        for provider_name in self._fallback_order:
            if provider_name in self._providers:
                provider = self._providers[provider_name]
                if provider.is_available:
                    return provider
        
        return None
    
    async def generate(self, prompt: str, config: GenerationConfig | None = None, **kwargs) -> GenerationResult:
        """
        Generate using providers with automatic fallback and rate limiting.
        
        Tries each provider in fallback order until one succeeds.
        Within each provider, key rotation handles individual key failures.
        
        Args:
            prompt: The prompt text
            config: Generation configuration
            **kwargs: Additional params (goal, screenshot, ocr_text, previous_actions)
        """
        # Apply rate limiting BEFORE making request
        await self._rate_limiter.wait_if_needed()
        
        errors = []
        
        for provider_name in self._fallback_order:
            if provider_name not in self._providers:
                continue
            
            provider = self._providers[provider_name]
            if not provider.is_available:
                logger.debug("provider_unavailable_skipping", provider=provider_name)
                continue
            
            try:
                logger.debug("llm_generate_attempt", provider=provider.name)
                # Pass kwargs to provider for goal, screenshot, etc.
                result = await provider.generate(prompt, config, **kwargs)
                
                # Success! Track and reduce delay
                self._rate_limiter.on_success()
                
                if self._current_provider != provider_name:
                    self._current_provider = provider_name
                    logger.info("llm_provider_active", provider=provider_name)
                
                return result
                
            except Exception as e:
                error_msg = str(e)
                errors.append(f"{provider_name}: {error_msg[:50]}")
                
                # Handle rate limiting
                if "429" in error_msg:
                    self._rate_limiter.on_429_error()
                    logger.warning("llm_provider_rate_limited", provider=provider_name)
                else:
                    logger.warning("llm_provider_failed_trying_next", 
                                 provider=provider_name, 
                                 error=error_msg[:100])
                
                # Continue to next provider in fallback chain
                continue
        
        # All providers failed
        raise RuntimeError(f"All LLM providers failed: {'; '.join(errors)}")


# Global manager instance
llm_manager = LLMManagerWithFallback()


def setup_providers(
    local_engine: Any = None,
    fallback_order: List[str] | None = None
) -> LLMManagerWithFallback:
    """
    Setup all LLM providers with automatic key loading from environment.
    
    Keys are loaded from:
    - OPENROUTER_API_KEY, OPENROUTER_API_KEY_1, OPENROUTER_API_KEY_2, ...
    - GEMINI_API_KEY, GEMINI_API_KEY_1, GEMINI_API_KEY_2, ...
    
    Default fallback order: openrouter → gemini → local
    """
    
    # Local (if engine provided)
    if local_engine:
        llm_manager.register_provider("local", LocalLlamaProvider(local_engine))
    else:
        # Register placeholder for local (will be unavailable)
        llm_manager.register_provider("local", LocalLlamaProvider(None))
    
    # Gemini (auto-loads all GEMINI_API_KEY* from env)
    gemini = GeminiProvider()
    if gemini.is_available:
        llm_manager.register_provider("gemini", gemini)
    
    # OpenRouter (auto-loads all OPENROUTER_API_KEY* from env)
    openrouter = OpenRouterProvider()
    if openrouter.is_available:
        llm_manager.register_provider("openrouter", openrouter)
    
    # HuggingFace (single key for now)
    hf_key = os.getenv("HUGGINGFACE_API_KEY")
    if hf_key:
        llm_manager.register_provider("huggingface", HuggingFaceProvider(hf_key))
    
    # Set fallback order - LOCAL FIRST when using local LLM
    order = fallback_order or ["local", "openrouter", "gemini", "huggingface"]
    llm_manager.set_fallback_order(order)
    
    logger.info("llm_providers_ready", 
               available=llm_manager.available_providers, 
               fallback_order=order)
    
    return llm_manager
