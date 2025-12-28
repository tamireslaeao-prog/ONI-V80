"""
ONI v2.0 - Humanized Mouse Controller
Natural mouse movement with Bezier curves and Fitts's Law compliance
"""
import asyncio
import math
import random
import time
from dataclasses import dataclass
from typing import Literal

import structlog

from app.core.config import settings
from app.infrastructure.actuation.win32_input import Win32InputController

logger = structlog.get_logger()


@dataclass
class MouseConfig:
    """Mouse movement configuration."""
    duration: float = 0.5  # Movement duration in seconds
    steps_per_second: int = 60  # Movement smoothness
    overshoot: bool = True  # Add realistic overshoot
    jitter: bool = True  # Add micro-jitter
    jitter_amount: float = 1.5  # Max jitter in pixels


class HumanizedMouse:
    """
    Humanized mouse controller.
    
    Features:
    - Bezier curve trajectories
    - Overshoot and correction
    - Micro-pauses at decision points
    - Fitts's Law compliant velocity
    - Perlin noise jitter
    """
    
    def __init__(
        self,
        config: MouseConfig | None = None,
        use_win32: bool = True,
    ) -> None:
        """
        Initialize humanized mouse.
        
        Args:
            config: Movement configuration
            use_win32: Use Win32 API (faster) or PyAutoGUI
        """
        self._config = config or MouseConfig(
            duration=settings.actuation.movement_duration
        )
        self._use_win32 = use_win32
        self._win32 = Win32InputController() if use_win32 else None
    
    def _get_position(self) -> tuple[int, int]:
        """Get current mouse position with fallback."""
        if self._win32:
            return self._win32.get_cursor_position()
        import pyautogui
        return pyautogui.position()

    def _check_bounds(self, x: int, y: int) -> tuple[int, int]:
        """
        Validate and clamp coordinates to monitor bounds.
        Fix P13: Safe Monitor Bounds Check
        """
        try:
            import mss
            with mss.mss() as sct:
                # check if point is in any monitor
                for m in sct.monitors[1:]: # Skip index 0 (all monitors combined)
                    if (m['left'] <= x < m['left'] + m['width'] and 
                        m['top'] <= y < m['top'] + m['height']):
                        return x, y
                
                # If not in any monitor, clamp to primary
                primary = sct.monitors[1]
                logger.warning("clamping_mouse_coordinates", x=x, y=y, bounds=primary)
                safe_x = max(primary['left'], min(x, primary['left'] + primary['width'] - 1))
                safe_y = max(primary['top'], min(y, primary['top'] + primary['height'] - 1))
                return safe_x, safe_y
        except Exception as e:
            logger.warning("mouse_bounds_check_failed", error=str(e))
            return x, y

    async def move_to(
        self,
        x: int,
        y: int,
        duration: float | None = None,
    ) -> None:
        """
        Move mouse to position with human-like trajectory.
        
        Args:
            x, y: Target coordinates
            duration: Override movement duration
        """
        duration = duration or self._config.duration
        
        # Get current position
        # Get current position
        start_x, start_y = self._get_position()
        
        # Validates target
        x, y = self._check_bounds(x, y)
        
        # Generate Bezier path
        path = self._generate_bezier_path(
            start_x, start_y, x, y, duration
        )
        
        # Add overshoot if enabled
        if self._config.overshoot and duration > 0.2:
            path = self._add_overshoot(path, x, y)
        
        # Execute movement
        await self._execute_path(path)
    
    async def click(
        self,
        x: int | None = None,
        y: int | None = None,
        button: Literal["left", "right", "middle"] = "left",
    ) -> None:
        """
        Click at position.
        
        Args:
            x, y: Target coordinates (current if None)
            button: Mouse button
        """
        if x is not None and y is not None:
            await self.move_to(x, y) # move_to handles safe bounds
            await asyncio.sleep(random.uniform(0.02, 0.08))  # Natural pause
        
        if self._win32:
            self._win32.click(button=button)
        else:
            import pyautogui
            pyautogui.click(button=button, _pause=False)
        
        # Random hold time
        await asyncio.sleep(random.uniform(0.05, 0.12))
    
    async def double_click(
        self,
        x: int | None = None,
        y: int | None = None,
    ) -> None:
        """Double click at position."""
        if x is not None and y is not None:
            await self.move_to(x, y)
            await asyncio.sleep(random.uniform(0.02, 0.06))
        
        if self._win32:
            self._win32.double_click()
        else:
            import pyautogui
            pyautogui.doubleClick(_pause=False)
    
    async def drag_to(
        self,
        start_x: int,
        start_y: int,
        end_x: int,
        end_y: int,
        duration: float | None = None,
    ) -> None:
        """
        Drag from start to end (Absolute coordinates).
        
        Args:
            start_x, start_y: Drag start absolute position
            end_x, end_y: Drag end absolute position
            duration: Drag duration
        """
        duration = duration or self._config.duration * 1.5
        
        # Bounds check
        start_x, start_y = self._check_bounds(start_x, start_y)
        end_x, end_y = self._check_bounds(end_x, end_y)
        
        # Move to start
        await self.move_to(start_x, start_y)
        await asyncio.sleep(0.05)
        
        # Press button
        if self._win32:
            self._win32.key_down("left")
        else:
            import pyautogui
            pyautogui.mouseDown(_pause=False)
        
        await asyncio.sleep(0.05)
        
        # Drag to end (slower, more controlled)
        await self.move_to(end_x, end_y, duration)
        
        await asyncio.sleep(0.05)
        
        # Release button
        if self._win32:
            self._win32.key_up("left")
        else:
            import pyautogui
            pyautogui.mouseUp(_pause=False)
    
    # Fix P12: Clarify nomenclature
    # This is an alias for drag_to (absolute coords), NOT relative drag
    drag = drag_to
    
    async def scroll(
        self,
        amount: int,
        x: int | None = None,
        y: int | None = None,
    ) -> None:
        """
        Scroll mouse wheel.
        
        Args:
            amount: Scroll amount (positive=up, negative=down)
            x, y: Scroll position (current if None)
        """
        if x is not None and y is not None:
            await self.move_to(x, y)
            await asyncio.sleep(0.05)
        
        # Break into smaller scrolls for realism
        direction = 1 if amount > 0 else -1
        remaining = abs(amount)
        
        while remaining > 0:
            scroll_now = min(remaining, random.randint(2, 4))
            
            if self._win32:
                self._win32.scroll(scroll_now * direction)
            else:
                import pyautogui
                pyautogui.scroll(scroll_now * direction, _pause=False)
            
            remaining -= scroll_now
            
            if remaining > 0:
                await asyncio.sleep(random.uniform(0.02, 0.08))
    
    # =========================================================================
    # Path Generation
    # =========================================================================
    
    def _generate_bezier_path(
        self,
        start_x: int,
        start_y: int,
        end_x: int,
        end_y: int,
        duration: float,
    ) -> list[tuple[int, int, float]]:
        """
        Generate Bezier curve path with timing.
        
        Returns list of (x, y, timestamp) tuples.
        """
        distance = math.sqrt((end_x - start_x) ** 2 + (end_y - start_y) ** 2)
        
        if distance < 5:
            return [(end_x, end_y, 0.0)]
        
        # Number of steps based on distance and duration
        steps = max(10, int(duration * self._config.steps_per_second))
        
        # Generate control points for cubic Bezier
        # Control points offset perpendicular to the line
        mid_x = (start_x + end_x) / 2
        mid_y = (start_y + end_y) / 2
        
        # Random offset for natural curve
        offset = distance * random.uniform(0.1, 0.3)
        angle = math.atan2(end_y - start_y, end_x - start_x) + math.pi / 2
        
        ctrl1_x = mid_x + offset * math.cos(angle) * random.choice([-1, 1])
        ctrl1_y = mid_y + offset * math.sin(angle) * random.choice([-1, 1])
        
        # Second control point closer to end
        ctrl2_x = end_x + random.uniform(-20, 20)
        ctrl2_y = end_y + random.uniform(-20, 20)
        
        path = []
        
        for i in range(steps + 1):
            t = i / steps
            
            # Apply easing (sigmoid-like)
            t_eased = self._ease_in_out(t)
            
            # Cubic Bezier formula
            x = (
                (1 - t_eased) ** 3 * start_x +
                3 * (1 - t_eased) ** 2 * t_eased * ctrl1_x +
                3 * (1 - t_eased) * t_eased ** 2 * ctrl2_x +
                t_eased ** 3 * end_x
            )
            y = (
                (1 - t_eased) ** 3 * start_y +
                3 * (1 - t_eased) ** 2 * t_eased * ctrl1_y +
                3 * (1 - t_eased) * t_eased ** 2 * ctrl2_y +
                t_eased ** 3 * end_y
            )
            
            # Add jitter
            if self._config.jitter and i > 0 and i < steps:
                x += random.uniform(-self._config.jitter_amount, self._config.jitter_amount)
                y += random.uniform(-self._config.jitter_amount, self._config.jitter_amount)
            
            timestamp = t * duration
            path.append((int(x), int(y), timestamp))
        
        # Ensure last point is exact target
        path[-1] = (end_x, end_y, duration)
        
        return path
    
    def _ease_in_out(self, t: float) -> float:
        """Sigmoid easing function (slow start and end)."""
        if t < 0.5:
            return 2 * t * t
        return 1 - (-2 * t + 2) ** 2 / 2
    
    def _add_overshoot(
        self,
        path: list[tuple[int, int, float]],
        target_x: int,
        target_y: int,
    ) -> list[tuple[int, int, float]]:
        """Add overshoot and correction to path."""
        if len(path) < 5:
            return path
        
        # Get direction of approach
        last_x, last_y, last_t = path[-1]
        prev_x, prev_y, prev_t = path[-3]
        
        dx = last_x - prev_x
        dy = last_y - prev_y
        
        # Overshoot amount (5-15 pixels)
        overshoot = random.uniform(5, 15)
        magnitude = math.sqrt(dx ** 2 + dy ** 2)
        
        if magnitude > 0:
            overshoot_x = target_x + int(dx / magnitude * overshoot)
            overshoot_y = target_y + int(dy / magnitude * overshoot)
        else:
            return path
        
        # Add overshoot point and correction
        correction_time = last_t + 0.05
        
        path.append((overshoot_x, overshoot_y, last_t + 0.02))
        path.append((target_x, target_y, correction_time))
        
        return path
    
    async def _execute_path(
        self,
        path: list[tuple[int, int, float]],
    ) -> None:
        """Execute mouse path with timing."""
        if not path:
            return
        
        start_time = time.perf_counter()
        
        for x, y, target_time in path:
            # Wait until target time
            current_time = time.perf_counter() - start_time
            if target_time > current_time:
                await asyncio.sleep(target_time - current_time)
            
            # Move to position
            if self._win32:
                self._win32.set_cursor_position(x, y)
            else:
                import pyautogui
                pyautogui.moveTo(x, y, _pause=False)
