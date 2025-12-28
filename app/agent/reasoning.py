"""
ONI v2.0 - Enhanced Reasoning Engine
Chain-of-thought and causal reasoning with robust parsing and dynamic confidence
"""
import re
import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional
from collections import deque

import structlog

from app.infrastructure.llm.base import GenerationConfig

logger = structlog.get_logger()


class ReasoningType(str, Enum):
    """Type of reasoning."""
    CHAIN_OF_THOUGHT = "cot"
    CAUSAL = "causal"
    COUNTERFACTUAL = "counterfactual"
    ABDUCTIVE = "abductive"
    REFLECTIVE = "reflective"


@dataclass
class Thought:
    """A single thought in the reasoning chain."""
    id: int
    content: str
    reasoning_type: ReasoningType
    confidence: float
    timestamp: datetime = field(default_factory=datetime.now)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ReasoningChain:
    """Complete chain of reasoning."""
    thoughts: list[Thought]
    conclusion: str
    confidence: float
    duration_ms: float


class ResponseParser:
    """Robust parser for LLM responses with multiple format support."""
    
    # Patterns for extracting steps from various formats
    STEP_PATTERNS = [
        r'(\d+)[.\)]\s*(.+?)(?=(?:\d+[.\)]|\Z))',  # "1. Step" or "1) Step"
        r'Step\s*(\d+)[:\s]+(.+?)(?=(?:Step\s*\d+|\Z))',  # "Step 1: ..."
        r'[-•]\s*(.+?)(?=(?:[-•]|\Z))',  # "- Step" or "• Step"
        r'(?:First|Second|Third|Fourth|Fifth|Then|Finally|Next)[,:\s]+(.+?)(?=(?:First|Second|Third|Fourth|Fifth|Then|Finally|Next|\Z))',
    ]
    
    # Words indicating conclusion
    CONCLUSION_MARKERS = [
        r'(?:therefore|thus|so|hence|conclusion|in\s+conclusion|finally|to\s+conclude)[,:\s]+(.+)',
        r'(?:the\s+answer\s+is|answer:?|result:?)[,:\s]*(.+)',
    ]
    
    @classmethod
    def extract_steps(cls, text: str) -> list[str]:
        """Extract reasoning steps from text using multiple patterns."""
        text = text.strip()
        steps = []
        
        # Try each pattern
        for pattern in cls.STEP_PATTERNS:
            matches = re.findall(pattern, text, re.IGNORECASE | re.DOTALL)
            if matches:
                # Handle patterns with numbered groups vs. single groups
                if isinstance(matches[0], tuple):
                    steps = [m[-1].strip() for m in matches if m[-1].strip()]
                else:
                    steps = [m.strip() for m in matches if m.strip()]
                
                if len(steps) >= 2:  # Valid extraction
                    return steps
        
        # Fallback: split by newlines
        lines = [line.strip() for line in text.split('\n') if line.strip()]
        
        # Filter out very short lines (likely just punctuation)
        steps = [line for line in lines if len(line) > 10]
        
        return steps if steps else [text]
    
    @classmethod
    def extract_conclusion(cls, text: str) -> str:
        """Extract conclusion from reasoning."""
        text = text.strip()
        
        # Try conclusion markers
        for pattern in cls.CONCLUSION_MARKERS:
            match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
            if match:
                return match.group(1).strip()
        
        # Fallback: last non-empty line
        lines = [line.strip() for line in text.split('\n') if line.strip()]
        return lines[-1] if lines else text
    
    @classmethod
    def extract_number(cls, text: str, default: float = 5.0) -> float:
        """Extract a number from text."""
        match = re.search(r'(\d+(?:\.\d+)?)', text)
        if match:
            try:
                return float(match.group(1))
            except ValueError:
                pass
        return default


class ConfidenceCalculator:
    """Calculate confidence scores dynamically based on reasoning quality."""
    
    CERTAINTY_WORDS = ['clearly', 'definitely', 'obviously', 'certainly', 'sure', 'confident']
    UNCERTAINTY_WORDS = ['maybe', 'perhaps', 'might', 'unclear', 'unsure', 'possibly', 'not sure']
    
    @classmethod
    def calculate(cls, thoughts: list[Thought], response_text: str) -> float:
        """Calculate dynamic confidence based on multiple factors."""
        base = 0.5
        
        # Factor 1: Number of reasoning steps (more = better)
        if len(thoughts) >= 4:
            base += 0.2
        elif len(thoughts) >= 2:
            base += 0.1
        
        # Factor 2: Certainty language
        text_lower = response_text.lower()
        certainty_count = sum(1 for word in cls.CERTAINTY_WORDS if word in text_lower)
        uncertainty_count = sum(1 for word in cls.UNCERTAINTY_WORDS if word in text_lower)
        
        base += certainty_count * 0.05
        base -= uncertainty_count * 0.1
        
        # Factor 3: Structured response (numbered steps)
        if re.search(r'\d+[.\)]\s+\w', response_text):
            base += 0.1
        
        # Factor 4: Length (too short = low confidence)
        if len(response_text) < 50:
            base -= 0.2
        
        # Factor 5: Conclusion present
        if any(marker in text_lower for marker in ['therefore', 'thus', 'conclusion']):
            base += 0.1
        
        return max(0.1, min(0.95, base))


class ReasoningCache:
    """Cache for reasoning results to avoid redundant LLM calls."""
    
    def __init__(self, max_size: int = 100, ttl_seconds: int = 3600):
        self._cache: dict[str, tuple[ReasoningChain, datetime]] = {}
        self._max_size = max_size
        self._ttl = ttl_seconds
    
    def _make_key(self, question: str, context: str, reasoning_type: str) -> str:
        """Create cache key."""
        combined = f"{question}|{context}|{reasoning_type}"
        return hashlib.md5(combined.encode()).hexdigest()
    
    def get(self, question: str, context: str, reasoning_type: str) -> Optional[ReasoningChain]:
        """Get cached reasoning if available and not expired."""
        key = self._make_key(question, context, reasoning_type)
        
        if key in self._cache:
            chain, timestamp = self._cache[key]
            age = (datetime.now() - timestamp).total_seconds()
            
            if age < self._ttl:
                logger.debug("reasoning_cache_hit", key=key[:8])
                return chain
            else:
                del self._cache[key]
        
        return None
    
    def set(self, question: str, context: str, reasoning_type: str, chain: ReasoningChain) -> None:
        """Cache a reasoning result."""
        # Cleanup old entries if needed
        if len(self._cache) >= self._max_size:
            # Remove oldest entries
            sorted_items = sorted(self._cache.items(), key=lambda x: x[1][1])
            for key, _ in sorted_items[:len(self._cache) // 4]:
                del self._cache[key]
        
        key = self._make_key(question, context, reasoning_type)
        self._cache[key] = (chain, datetime.now())


class ReasoningEngine:
    """
    Enhanced reasoning engine for complex decision making.
    
    Features:
    - Chain-of-thought prompting with robust parsing
    - Dynamic confidence scoring
    - Reasoning cache
    - Error analysis with pattern detection
    - Trade-off analysis for decisions
    - Recurring issue detection
    """
    
    def __init__(self, llm: Any = None) -> None:
        """Initialize reasoning engine."""
        self._llm = llm
        self._thought_counter = 0
        self._reasoning_history: deque[ReasoningChain] = deque(maxlen=50)
        self._cache = ReasoningCache()
    
    async def reason(
        self,
        question: str,
        context: str = "",
        reasoning_type: ReasoningType = ReasoningType.CHAIN_OF_THOUGHT,
    ) -> ReasoningChain:
        """Perform reasoning on a question."""
        start_time = datetime.now()
        
        # Check cache
        cached = self._cache.get(question, context, reasoning_type.value)
        if cached:
            return cached
        
        # Select reasoning method
        if reasoning_type == ReasoningType.CHAIN_OF_THOUGHT:
            chain = await self._chain_of_thought(question, context)
        elif reasoning_type == ReasoningType.CAUSAL:
            chain = await self._causal_reasoning(question, context)
        elif reasoning_type == ReasoningType.REFLECTIVE:
            chain = await self._reflective_reasoning(question, context)
        else:
            chain = await self._chain_of_thought(question, context)
        
        duration = (datetime.now() - start_time).total_seconds() * 1000
        chain.duration_ms = duration
        
        # Store in history and cache
        self._reasoning_history.append(chain)
        self._cache.set(question, context, reasoning_type.value, chain)
        
        return chain
    
    async def _chain_of_thought(self, question: str, context: str) -> ReasoningChain:
        """Chain-of-thought reasoning with robust parsing."""
        if not self._llm:
            return self._empty_chain("No LLM available")
        
        prompt = f"""Think through this step by step:

Question: {question}
Context: {context}

Provide your reasoning in numbered steps, then give a final conclusion.
Example format:
1. First observation...
2. This leads to...
3. Therefore...

Conclusion: [your answer]

Your reasoning:"""

        try:
            result = await self._llm.generate(
                prompt,
                GenerationConfig(max_tokens=500, temperature=0.4),
            )
            
            response_text = result.text.strip()
            
            # Parse with robust parser
            step_texts = ResponseParser.extract_steps(response_text)
            conclusion = ResponseParser.extract_conclusion(response_text)
            
            thoughts = []
            for i, step in enumerate(step_texts):
                self._thought_counter += 1
                thoughts.append(Thought(
                    id=self._thought_counter,
                    content=step,
                    reasoning_type=ReasoningType.CHAIN_OF_THOUGHT,
                    confidence=0.8,
                ))
            
            # Dynamic confidence
            confidence = ConfidenceCalculator.calculate(thoughts, response_text)
            
            return ReasoningChain(
                thoughts=thoughts,
                conclusion=conclusion,
                confidence=confidence,
                duration_ms=0,
            )
            
        except Exception as e:
            logger.error("chain_of_thought_failed", error=str(e))
            return self._empty_chain(str(e))
    
    async def _causal_reasoning(self, question: str, context: str) -> ReasoningChain:
        """Causal/why reasoning."""
        if not self._llm:
            return self._empty_chain("No LLM available")
        
        prompt = f"""Analyze the causal relationships:

Situation: {question}
Context: {context}

Identify:
1. The direct causes
2. The effects/consequences
3. Any feedback loops
4. Root cause

Be specific and explain the causal chain.

Analysis:"""

        try:
            result = await self._llm.generate(
                prompt,
                GenerationConfig(max_tokens=500, temperature=0.4),
            )
            
            response_text = result.text.strip()
            step_texts = ResponseParser.extract_steps(response_text)
            
            thoughts = []
            for i, step in enumerate(step_texts):
                self._thought_counter += 1
                thoughts.append(Thought(
                    id=self._thought_counter,
                    content=step,
                    reasoning_type=ReasoningType.CAUSAL,
                    confidence=0.75,
                ))
            
            confidence = ConfidenceCalculator.calculate(thoughts, response_text)
            
            return ReasoningChain(
                thoughts=thoughts,
                conclusion=ResponseParser.extract_conclusion(response_text),
                confidence=confidence,
                duration_ms=0,
            )
            
        except Exception as e:
            logger.error("causal_reasoning_failed", error=str(e))
            return self._empty_chain(str(e))
    
    async def _reflective_reasoning(self, question: str, context: str) -> ReasoningChain:
        """Self-reflective reasoning for metacognition."""
        if not self._llm:
            return self._empty_chain("No LLM available")
        
        prompt = f"""Reflect on this situation with metacognition:

Situation: {question}
Context: {context}

Consider:
1. What do I know for certain?
2. What assumptions am I making?
3. What could I be missing?
4. How confident should I be?
5. What would change my conclusion?

Reflection:"""

        try:
            result = await self._llm.generate(
                prompt,
                GenerationConfig(max_tokens=500, temperature=0.5),
            )
            
            response_text = result.text.strip()
            step_texts = ResponseParser.extract_steps(response_text)
            
            thoughts = []
            for step in step_texts:
                self._thought_counter += 1
                thoughts.append(Thought(
                    id=self._thought_counter,
                    content=step,
                    reasoning_type=ReasoningType.REFLECTIVE,
                    confidence=0.7,
                ))
            
            confidence = ConfidenceCalculator.calculate(thoughts, response_text)
            
            return ReasoningChain(
                thoughts=thoughts,
                conclusion=ResponseParser.extract_conclusion(response_text),
                confidence=confidence,
                duration_ms=0,
            )
            
        except Exception as e:
            logger.error("reflective_reasoning_failed", error=str(e))
            return self._empty_chain(str(e))
    
    def _empty_chain(self, reason: str) -> ReasoningChain:
        """Create an empty reasoning chain."""
        return ReasoningChain(
            thoughts=[],
            conclusion=f"Unable to reason: {reason}",
            confidence=0.1,
            duration_ms=0,
        )
    
    async def analyze_error(
        self,
        error: str,
        action_context: dict[str, Any],
    ) -> dict[str, Any]:
        """Analyze an error and suggest recovery."""
        context_str = f"Action: {action_context.get('action', 'unknown')}, Step: {action_context.get('step', 'unknown')}"
        
        chain = await self.reason(
            f"Why did this error occur: {error}",
            context_str,
            ReasoningType.CAUSAL,
        )
        
        recovery = self._extract_recovery(chain, error)
        
        return {
            "analysis": chain.conclusion,
            "confidence": chain.confidence,
            "recovery_action": recovery,
            "thoughts": [t.content for t in chain.thoughts],
        }
    
    def _extract_recovery(self, chain: ReasoningChain, error: str) -> str:
        """Extract recovery suggestion from reasoning chain."""
        error_lower = error.lower()
        
        # Pattern-based recovery suggestions
        if "not found" in error_lower or "cannot find" in error_lower:
            return "Try alternative UI path or visual search"
        elif "timeout" in error_lower:
            return "Add wait steps and retry"
        elif "permission" in error_lower:
            return "Try with elevated permissions or different method"
        elif "click" in error_lower:
            return "Verify element location and try again"
        elif "type" in error_lower:
            return "Clear field and retype slowly"
        
        # Use reasoning conclusion
        if chain.thoughts:
            return chain.conclusion[:100]
        
        return "Retry with observation"
    
    async def compare_options(
        self,
        options: list[dict[str, Any]],
        criteria: list[str],
        weights: Optional[dict[str, float]] = None,
    ) -> dict[str, Any]:
        """
        Compare options using multiple criteria (trade-off analysis).
        
        Args:
            options: List of options with 'description' and optional 'context'
            criteria: List of criteria to evaluate
            weights: Optional weights for each criterion
            
        Returns:
            Dict with chosen option index and score breakdown
        """
        weights = weights or {c: 1.0 for c in criteria}
        scores = {}
        
        for i, option in enumerate(options):
            total_score = 0
            breakdown = {}
            
            for criterion in criteria:
                prompt = f"""Rate this option on '{criterion}' from 0-10:
Option: {option.get('description', str(option))}
Context: {option.get('context', '')}

Score (just the number):"""

                try:
                    result = await self._llm.generate(
                        prompt,
                        GenerationConfig(max_tokens=10, temperature=0.1),
                    )
                    score = ResponseParser.extract_number(result.text, default=5)
                except Exception:
                    score = 5.0
                
                weighted = score * weights.get(criterion, 1.0)
                total_score += weighted
                breakdown[criterion] = score
            
            scores[i] = {"total": total_score, "breakdown": breakdown}
        
        best_idx = max(scores.keys(), key=lambda k: scores[k]["total"])
        
        return {
            "chosen": best_idx,
            "chosen_option": options[best_idx],
            "scores": scores,
        }
    
    async def decide(
        self,
        options: list[str],
        criteria: str,
        context: str = "",
    ) -> tuple[int, str]:
        """Make a decision between options."""
        if not self._llm:
            return 0, "No LLM, choosing first option"
        
        prompt = f"""Choose the best option:

Options:
{chr(10).join(f"{i+1}. {opt}" for i, opt in enumerate(options))}

Criteria: {criteria}
Context: {context}

Which option is best? Explain briefly, then state your choice as a number.

Analysis:"""

        try:
            result = await self._llm.generate(
                prompt,
                GenerationConfig(max_tokens=300, temperature=0.3),
            )
            
            # Extract choice number
            choice = 0
            for i in range(len(options)):
                if str(i + 1) in result.text:
                    choice = i
                    break
            
            return choice, result.text.strip()
            
        except Exception as e:
            return 0, f"Decision failed: {e}"
    
    def detect_recurring_issues(self) -> list[str]:
        """Detect recurring issues in reasoning history."""
        if len(self._reasoning_history) < 5:
            return []
        
        issues = []
        recent = list(self._reasoning_history)[-10:]
        
        # Check for low confidence trend
        low_conf_count = sum(1 for r in recent if r.confidence < 0.5)
        if low_conf_count > 5:
            issues.append("Low confidence reasoning - may need better context or prompts")
        
        # Check for repeated questions
        conclusions = [r.conclusion[:50] for r in recent]
        if len(conclusions) != len(set(conclusions)):
            issues.append("Repetitive reasoning detected - agent may be stuck in loop")
        
        # Check for empty chains
        empty_count = sum(1 for r in recent if not r.thoughts)
        if empty_count > 3:
            issues.append("Multiple empty reasoning chains - LLM may be overloaded")
        
        return issues
    
    def get_reasoning_stats(self) -> dict[str, Any]:
        """Get statistics about reasoning performance."""
        if not self._reasoning_history:
            return {"total": 0}
        
        chains = list(self._reasoning_history)
        
        return {
            "total": len(chains),
            "avg_confidence": sum(c.confidence for c in chains) / len(chains),
            "avg_thoughts": sum(len(c.thoughts) for c in chains) / len(chains),
            "avg_duration_ms": sum(c.duration_ms for c in chains) / len(chains),
            "cache_size": len(self._cache._cache),
            "issues": self.detect_recurring_issues(),
        }
