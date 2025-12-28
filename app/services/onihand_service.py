import structlog
import asyncio
from typing import Optional, Dict, Any, Tuple

from app.core.dependencies import container
from app.infrastructure.vision.uitars_provider import UITarsProvider, GroundingResult

logger = structlog.get_logger()

class OnihandService:
    """
    Implements 'Onihand-like' capabilities for ONI.
    Bridging the gap between High-Level Intent ("Click Login") and Low-Level Action (x=500, y=300).
    
    Innovation from 'tests/gemini-browser':
    - 'Act' paradigm: User says WHAT, Agent finds WHERE.
    - Uses Visual Grounding (UI-TARS/Gemini) to resolving elements.
    """

    def __init__(self):
        self.uitars: Optional[UITarsProvider] = None
        self.mouse = None
        self._initialized = False

    async def initialize(self):
        """Initialize dependencies."""
        if self._initialized:
            return

        # Get UITars (Grounding)
        # We try to get from container or create a new one using available keys
        if container.has("grounding"):
            grounding = container.get("grounding")
            if hasattr(grounding, "ui_tars") and grounding.ui_tars:
                 # If using HybridGrounding
                 self.uitars = grounding.ui_tars.provider if hasattr(grounding.ui_tars, 'provider') else None
        
        # If not found in container, try creating a provider
        if not self.uitars:
             try:
                 # Try to reuse the one from llm_composed if available? 
                 # Or just create new one
                 from app.infrastructure.vision.uitars_provider import get_uitars_provider
                 self.uitars = get_uitars_provider()
             except Exception:
                 logger.warning("onihand_uitars_init_failed")

        # Get Mouse
        if container.has("mouse"):
            self.mouse = container.get("mouse")
            
        self._initialized = True
        logger.info("onihand_service_initialized", uitars=bool(self.uitars))

    async def act(self, instruction: str) -> Dict[str, Any]:
        """
        Execute a high-level action.
        
        Args:
            instruction: "Click the Login button", "Type 'hello' in search"
            
        Returns:
            Dict with success, action_taken, coordinates
        """
        if not self._initialized:
            await self.initialize()

        if not self.uitars or not self.mouse:
            return {
                "success": False, 
                "error": "Onihand dependencies (UITars or Mouse) not available."
            }

        # 1. Capture Screen
        vision = container.get("vision")
        if not vision:
            return {"success": False, "error": "Vision system not available"}
            
        screenshot_data = await vision.capture()
        if not screenshot_data or "image" not in screenshot_data:
             return {"success": False, "error": "Failed to capture screenshot"}
             
        # Decode screenshot bytes
        import base64
        image_bytes = base64.b64decode(screenshot_data["image"])

        # 2. Grounding (Find Element)
        logger.info("onihand_grounding", instruction=instruction)
        
        # We assume the instruction implies a target. 
        # Simple heuristic: extract the noun phrase? 
        # Actually UITars acts on description "Login button", so we pass the whole instruction 
        # or we might need to parse "Click X" -> "X".
        # For now, pass the whole instruction, UITars is smart enough (mostly).
        
        result: Optional[GroundingResult] = await self.uitars.find_element(
            screenshot=image_bytes,
            description=instruction
        )

        if not result:
            return {
                "success": False, 
                "error": f"Could not visually locate element matching: '{instruction}'"
            }

        # 3. Execute Action
        # For simplicity, we assume CLICK for now unless specified otherwise in instruction
        # But Onihand 'act' usually implies interacting with the found element.
        
        target_x, target_y = result.x, result.y
        
        logger.info("onihand_executing", x=target_x, y=target_y, type=result.element_type)
        
        # Move and Click
        await self.mouse.move_to(target_x, target_y)
        await asyncio.sleep(0.1) # Stabilization
        await self.mouse.click()
        
        # 4. Verify (Optional, simplistic)
        return {
            "success": True,
            "action": "click",
            "coordinates": {"x": target_x, "y": target_y},
            "grounding_confidence": result.confidence
        }
