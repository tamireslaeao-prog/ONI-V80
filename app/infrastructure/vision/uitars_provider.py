"""
ONI v4.0 - UI-TARS Visual Grounding Provider
Uses UI-TARS model for precise GUI element detection.
"""

import os
import base64
import httpx
from pathlib import Path
from typing import Tuple, Optional, List
from dataclasses import dataclass

import structlog

logger = structlog.get_logger()


@dataclass
class GroundingResult:
    """Result from visual grounding."""
    x: int
    y: int
    confidence: float
    element_type: str  # "button", "text", "input", etc.
    description: str


class UITarsProvider:
    """
    Visual grounding using UI-TARS model.
    
    UI-TARS is specialized for GUI element detection.
    Input: screenshot + description
    Output: precise (x, y) coordinates
    
    Supports:
    - HuggingFace Inference API
    - Local model via vLLM/Transformers
    - CUA VLM Router (cloud)
    """
    
    # Model options
    MODELS = {
        "ui-tars-7b": "ByteDance-Seed/UI-TARS-1.5-7B",
        "ui-tars-2": "cua/bytedance/ui-tars-2",  # CUA cloud
        "moondream3": "moondream/moondream3-preview",
    }
    
    def __init__(
        self,
        model: str = "ui-tars-7b",
        api_key: str = None,
        endpoint_url: str = None,
    ):
        """
        Initialize UI-TARS provider.
        
        Args:
            model: Model to use (ui-tars-7b, ui-tars-2, moondream3)
            api_key: HuggingFace or CUA API key
            endpoint_url: Custom endpoint URL
        """
        self._model = model
        self._model_id = self.MODELS.get(model, model)
        
        # Load API key
        self._api_key = api_key or os.getenv("HUGGINGFACE_API_KEY") or os.getenv("CUA_API_KEY")
        
        # Determine endpoint
        if endpoint_url:
            self._endpoint = endpoint_url
        elif "cua/" in self._model_id:
            self._endpoint = "https://api.cua.ai/vlm/v1/chat/completions"
        else:
            self._endpoint = f"https://api-inference.huggingface.co/models/{self._model_id}"
        
        logger.info("uitars_provider_init", model=self._model_id)
    
    @property
    def is_available(self) -> bool:
        return bool(self._api_key)
    
    async def find_element(
        self,
        screenshot: bytes,
        description: str,
        screen_size: Tuple[int, int] = (1920, 1080),
    ) -> Optional[GroundingResult]:
        """
        Find element on screen by description.
        
        Args:
            screenshot: Screenshot as bytes (PNG)
            description: Text description of element to find
            screen_size: Screen dimensions for coordinate scaling
            
        Returns:
            GroundingResult with coordinates, or None if not found
        """
        if not self._api_key:
            logger.warning("uitars_no_api_key")
            return None
        
        # Encode screenshot to base64
        img_base64 = base64.b64encode(screenshot).decode()
        
        # Build prompt for UI-TARS
        prompt = f"""You are a GUI grounding model. Find the element described and return its center coordinates.

Element to find: {description}

Return ONLY the coordinates in format: (x, y)
Where x and y are pixel coordinates relative to the image.
If element is not found, return: NOT_FOUND
"""
        
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        
        # Format for vision models
        payload = {
            "model": self._model_id,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{img_base64}"}
                    }
                ]
            }],
            "max_tokens": 50,
            "temperature": 0.1,
        }
        
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    self._endpoint,
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
            
            # Parse response
            if isinstance(data, list):
                text = data[0].get("generated_text", "")
            else:
                text = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            
            logger.debug("uitars_response", text=text)
            
            # Extract coordinates
            coords = self._parse_coordinates(text, screen_size)
            if coords:
                return GroundingResult(
                    x=coords[0],
                    y=coords[1],
                    confidence=0.9,
                    element_type="unknown",
                    description=description,
                )
            
            return None
            
        except Exception as e:
            logger.error("uitars_error", error=str(e))
            return None
    
    def _parse_coordinates(
        self,
        text: str,
        screen_size: Tuple[int, int],
    ) -> Optional[Tuple[int, int]]:
        """Parse coordinates from model response."""
        import re
        
        text = text.strip()
        
        if "NOT_FOUND" in text.upper():
            return None
        
        # Try various formats
        # Format: (x, y)
        match = re.search(r'\((\d+),\s*(\d+)\)', text)
        if match:
            x, y = int(match.group(1)), int(match.group(2))
            return (x, y)
        
        # Format: x=123, y=456
        match = re.search(r'x\s*=\s*(\d+).*?y\s*=\s*(\d+)', text, re.IGNORECASE)
        if match:
            x, y = int(match.group(1)), int(match.group(2))
            return (x, y)
        
        # Format: 123 456 or 123, 456
        match = re.search(r'(\d+)[,\s]+(\d+)', text)
        if match:
            x, y = int(match.group(1)), int(match.group(2))
            return (x, y)
        
        # Format: normalized 0.5, 0.3
        match = re.search(r'(0\.\d+)[,\s]+(0\.\d+)', text)
        if match:
            x = int(float(match.group(1)) * screen_size[0])
            y = int(float(match.group(2)) * screen_size[1])
            return (x, y)
        
        return None
    
    async def find_all_elements(
        self,
        screenshot: bytes,
        screen_size: Tuple[int, int] = (1920, 1080),
    ) -> List[GroundingResult]:
        """
        Find ALL clickable elements on screen.
        Returns list of elements with coordinates.
        """
        prompt = """You are a GUI grounding model. Find ALL clickable elements on this screen.

For each element, return: (x, y, type, description)
Where:
- x, y = center coordinates
- type = button/link/input/menu/icon
- description = what the element is

Return as a list, one per line.
"""
        
        # Similar to find_element but parses multiple results
        # Implementation would be similar...
        
        logger.info("uitars_find_all_not_implemented")
        return []


class SetOfMark:
    """
    Set-of-Mark (SOM) visual annotation system.
    
    Overlays numbered labels on detected elements,
    making it easier for LLMs to reference specific elements.
    
    Example: "Click on element [3]" instead of "Click on the OK button"
    """
    
    def __init__(self, grounder: UITarsProvider = None):
        self._grounder = grounder
        self._elements: List[GroundingResult] = []
    
    async def annotate_screenshot(
        self,
        screenshot: bytes,
    ) -> Tuple[bytes, List[GroundingResult]]:
        """
        Annotate screenshot with numbered markers.
        
        Returns:
            Tuple of (annotated_screenshot, list of elements with numbers)
        """
        from PIL import Image, ImageDraw, ImageFont
        import io
        
        # Load screenshot
        img = Image.open(io.BytesIO(screenshot))
        draw = ImageDraw.Draw(img)
        
        # Find all elements
        if self._grounder:
            self._elements = await self._grounder.find_all_elements(screenshot)
        
        # Draw numbered markers
        for i, elem in enumerate(self._elements, 1):
            # Draw circle with number
            x, y = elem.x, elem.y
            radius = 12
            
            # Red circle
            draw.ellipse(
                [x - radius, y - radius, x + radius, y + radius],
                fill="red",
                outline="white",
            )
            
            # White number
            try:
                font = ImageFont.truetype("arial.ttf", 14)
            except:
                font = ImageFont.load_default()
            
            text = str(i)
            bbox = draw.textbbox((0, 0), text, font=font)
            text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
            draw.text(
                (x - text_w // 2, y - text_h // 2),
                text,
                fill="white",
                font=font,
            )
        
        # Save annotated image
        output = io.BytesIO()
        img.save(output, format="PNG")
        
        return output.getvalue(), self._elements
    
    def get_element_by_number(self, number: int) -> Optional[GroundingResult]:
        """Get element by its marker number."""
        if 1 <= number <= len(self._elements):
            return self._elements[number - 1]
        return None


def get_uitars_provider() -> UITarsProvider:
    """Get configured UI-TARS provider."""
    return UITarsProvider()
