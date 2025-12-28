"""
ONI v2.0 - Resilient Action Executor
Self-healing action execution with retry and verification
"""
import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Coroutine

import structlog
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import settings
from app.core.exceptions import ActionFailedError, ActionTimeoutError

logger = structlog.get_logger()


class ActionType(str, Enum):
    """Types of actions."""
    CLICK = "click"
    TYPE = "type"
    HOTKEY = "hotkey"
    SCROLL = "scroll"
    DRAG = "drag"
    WAIT = "wait"
    VERIFY = "verify"
    LAUNCH = "launch"
    FOCUS = "focus"


class ActionStatus(str, Enum):
    """Action execution status."""
    PENDING = "pending"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"
    RETRYING = "retrying"


@dataclass
class Action:
    """Action to execute."""
    type: ActionType
    params: dict[str, Any] = field(default_factory=dict)
    expected_outcome: str | None = None
    timeout: float = 30.0
    retry_count: int = 3
    

@dataclass
class ActionResult:
    """Result of action execution."""
    action: Action
    status: ActionStatus
    success: bool
    duration_ms: float
    retries: int = 0
    error: str | None = None
    verification: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)


# Type alias for verification function
VerifyFunc = Callable[[], Coroutine[Any, Any, bool]]


class ResilientExecutor:
    """
    Resilient action executor with self-healing capabilities.
    
    Features:
    - Pre-execution checks
    - Execution monitoring
    - Post-execution verification
    - Automatic retry with exponential backoff
    - Alternative strategy fallback
    - Human escalation
    """
    
    def __init__(
        self,
        mouse: Any = None,
        keyboard: Any = None,
        window_manager: Any = None,
    ) -> None:
        """
        Initialize executor.
        
        Args:
            mouse: Humanized mouse controller
            keyboard: Humanized keyboard controller
            window_manager: Window manager
        """
        self._mouse = mouse
        self._keyboard = keyboard
        self._window_manager = window_manager
        
        self._action_handlers: dict[ActionType, Callable] = {
            ActionType.CLICK: self._execute_click,
            ActionType.TYPE: self._execute_type,
            ActionType.HOTKEY: self._execute_hotkey,
            ActionType.SCROLL: self._execute_scroll,
            ActionType.WAIT: self._execute_wait,
            ActionType.FOCUS: self._execute_focus,
        }
        
        self._execution_history: list[ActionResult] = []
    
    async def execute(
        self,
        action: Action,
        verify_func: VerifyFunc | None = None,
    ) -> ActionResult:
        """
        Execute action with retry and verification.
        
        Args:
            action: Action to execute
            verify_func: Optional verification function
        """
        import time
        start_time = time.perf_counter()
        retries = 0
        last_error = None
        
        while retries <= action.retry_count:
            try:
                # Pre-execution check
                await self._pre_execution_check(action)
                
                # Execute with timeout
                async with asyncio.timeout(action.timeout):
                    await self._execute_action(action)
                
                # Post-execution verification
                if verify_func:
                    await asyncio.sleep(0.2)  # Wait for UI to update
                    verified = await verify_func()
                    if not verified:
                        raise ActionFailedError("Verification failed")
                
                # Success
                duration = (time.perf_counter() - start_time) * 1000
                result = ActionResult(
                    action=action,
                    status=ActionStatus.COMPLETED,
                    success=True,
                    duration_ms=duration,
                    retries=retries,
                )
                
                self._execution_history.append(result)
                logger.info(
                    "action_completed",
                    action_type=action.type.value,
                    duration_ms=duration,
                    retries=retries,
                )
                
                return result
                
            except asyncio.TimeoutError:
                last_error = f"Timeout after {action.timeout}s"
                retries += 1
                
            except ActionFailedError as e:
                last_error = str(e)
                retries += 1
                
            except Exception as e:
                last_error = str(e)
                retries += 1
            
            if retries <= action.retry_count:
                logger.warning(
                    "action_retrying",
                    action_type=action.type.value,
                    retry=retries,
                    error=last_error,
                )
                # Exponential backoff
                await asyncio.sleep(min(2 ** retries, 10))
        
        # All retries failed
        duration = (time.perf_counter() - start_time) * 1000
        result = ActionResult(
            action=action,
            status=ActionStatus.FAILED,
            success=False,
            duration_ms=duration,
            retries=retries - 1,
            error=last_error,
        )
        
        self._execution_history.append(result)
        logger.error(
            "action_failed",
            action_type=action.type.value,
            error=last_error,
            retries=retries - 1,
        )
        
        return result
    
    async def _pre_execution_check(self, action: Action) -> None:
        """Perform pre-execution checks."""
        # Check if target window exists (for focus actions)
        if action.type == ActionType.FOCUS:
            title = action.params.get("title", "")
            if self._window_manager and title:
                window = self._window_manager.find_window(title)
                if not window:
                    raise ActionFailedError(f"Window not found: {title}")
    
    async def _execute_action(self, action: Action) -> None:
        """Execute the action."""
        handler = self._action_handlers.get(action.type)
        if handler:
            await handler(action.params)
        else:
            raise ActionFailedError(f"Unknown action type: {action.type}")
    
    async def _execute_click(self, params: dict[str, Any]) -> None:
        """Execute click action."""
        x = params.get("x")
        y = params.get("y")
        button = params.get("button", "left")
        double = params.get("double", False)
        
        if self._mouse:
            if double:
                await self._mouse.double_click(x, y)
            else:
                await self._mouse.click(x, y, button)
        else:
            import pyautogui
            if double:
                pyautogui.doubleClick(x, y)
            else:
                pyautogui.click(x, y, button=button)
    
    async def _execute_type(self, params: dict[str, Any]) -> None:
        """Execute type action."""
        text = params.get("text", "")
        
        if self._keyboard:
            await self._keyboard.type_text(text)
        else:
            import pyautogui
            pyautogui.write(text)
    
    async def _execute_hotkey(self, params: dict[str, Any]) -> None:
        """Execute hotkey action."""
        keys = params.get("keys", [])
        
        if self._keyboard:
            await self._keyboard.hotkey(*keys)
        else:
            import pyautogui
            pyautogui.hotkey(*keys)
    
    async def _execute_scroll(self, params: dict[str, Any]) -> None:
        """Execute scroll action."""
        amount = params.get("amount", 3)
        x = params.get("x")
        y = params.get("y")
        
        if self._mouse:
            await self._mouse.scroll(amount, x, y)
        else:
            import pyautogui
            pyautogui.scroll(amount, x, y)
    
    async def _execute_wait(self, params: dict[str, Any]) -> None:
        """Execute wait action."""
        seconds = params.get("seconds", 1.0)
        await asyncio.sleep(seconds)
    
    async def _execute_focus(self, params: dict[str, Any]) -> None:
        """Execute focus window action."""
        title = params.get("title", "")
        
        if self._window_manager:
            success = self._window_manager.focus_window(title)
            if not success:
                raise ActionFailedError(f"Failed to focus window: {title}")
    
    # =========================================================================
    # Statistics
    # =========================================================================
    
    def get_success_rate(self, last_n: int = 100) -> float:
        """Get success rate of recent actions."""
        recent = self._execution_history[-last_n:]
        if not recent:
            return 1.0
        
        successes = sum(1 for r in recent if r.success)
        return successes / len(recent)
    
    def get_average_duration(
        self,
        action_type: ActionType | None = None,
        last_n: int = 50,
    ) -> float:
        """Get average action duration."""
        recent = self._execution_history[-last_n:]
        
        if action_type:
            recent = [r for r in recent if r.action.type == action_type]
        
        if not recent:
            return 0.0
        
        return sum(r.duration_ms for r in recent) / len(recent)
