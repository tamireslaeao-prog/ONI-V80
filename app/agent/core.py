"""
ONI v2.0 - Enhanced Cognitive Agent Core
Main agent loop implementing OODA-R cycle with improvements
"""
import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable
from collections import deque

import structlog

from app.core.config import settings
from app.core.events import Event, EventBus
from app.agent.planner import HierarchicalPlanner, Plan, PlanStep, PlanStatus
from app.agent.reasoning import ReasoningEngine, ReasoningType

logger = structlog.get_logger()


class AgentState(str, Enum):
    """Agent operational states."""
    IDLE = "idle"
    OBSERVING = "observing"
    ORIENTING = "orienting"
    DECIDING = "deciding"
    ACTING = "acting"
    REFLECTING = "reflecting"
    PAUSED = "paused"
    ERROR = "error"


@dataclass
class Observation:
    """Observation from the environment."""
    screenshot: Any = None  # numpy array
    ocr_results: list[Any] = field(default_factory=list)
    active_window: str = ""
    cursor_position: tuple[int, int] = (0, 0)
    timestamp: datetime = field(default_factory=datetime.now)
    metadata: dict[str, Any] = field(default_factory=dict)
    
    def has_valid_data(self) -> bool:
        """Check if observation has meaningful data."""
        return self.screenshot is not None or bool(self.ocr_results)


@dataclass
class AgentContext:
    """Current agent context."""
    goal: str = ""
    plan: Plan | None = None
    current_step: PlanStep | None = None
    observations: list[Observation] = field(default_factory=list)
    actions_taken: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    start_time: datetime = field(default_factory=datetime.now)
    retry_count: int = 0
    
    def get_recent_observations(self, n: int = 5) -> list[Observation]:
        """Get N most recent observations."""
        return self.observations[-n:] if self.observations else []
    
    def get_action_history(self, n: int = 10) -> list[dict[str, Any]]:
        """Get N most recent actions."""
        return self.actions_taken[-n:] if self.actions_taken else []


class ActionHistory:
    """Track and analyze action patterns to prevent loops."""
    
    def __init__(self, max_history: int = 20):
        self.history: deque = deque(maxlen=max_history)
        self.action_counts: dict[str, int] = {}
    
    def add(self, action: dict[str, Any]) -> None:
        """Add action to history."""
        action_sig = self._get_signature(action)
        self.history.append((action_sig, action))
        self.action_counts[action_sig] = self.action_counts.get(action_sig, 0) + 1
    
    def is_loop_detected(self, window: int = 6, threshold: int = 3) -> bool:
        """Detect if agent is in a loop - balanced detection.
        
        CHANGES:
        - Requires 3+ identical actions in a row (was 2)
        - Uses larger window for pattern detection
        - More specific signature comparison
        """
        if len(self.history) < 3:
            return False
        
        recent = list(self.history)[-window:]
        signatures = [sig for sig, _ in recent]
        
        # Check for same EXACT action 3x in a row = definite LOOP
        if len(signatures) >= 3:
            if signatures[-1] == signatures[-2] == signatures[-3]:
                return True
        
        # Check for repetitive patterns (4+ of same in window)
        for sig in set(signatures):
            if signatures.count(sig) >= threshold + 1:
                return True
        
        # Check for alternating patterns (A->B->A->B->A)
        if len(signatures) >= 5:
            if (signatures[-1] == signatures[-3] == signatures[-5] and 
                signatures[-2] == signatures[-4]):
                return True
        
        return False
    
    def get_recent_actions(self, n: int = 5) -> list[str]:
        """Get recent action signatures."""
        recent = list(self.history)[-n:]
        return [sig for sig, _ in recent]
    
    def _get_signature(self, action: dict[str, Any]) -> str:
        """Create unique signature for action."""
        action_type = action.get('action', action.get('action_type', 'unknown'))
        
        if action_type == 'type':
            text = action.get('text', action.get('params', {}).get('text', ''))[:20]
            return f"type:{text}"
        elif action_type == 'hotkey':
            keys = action.get('keys', action.get('params', {}).get('keys', []))
            return f"hotkey:{','.join(keys)}"
        elif action_type == 'click':
            target = action.get('target', action.get('params', {}).get('target', ''))
            return f"click:{target}"
        else:
            return action_type


class CognitiveAgent:
    """
    Enhanced cognitive agent implementing OODA-R loop.
    
    IMPROVEMENTS:
    - Loop detection and prevention
    - Better error recovery with exponential backoff
    - Smarter vision_decide mode with context awareness
    - Action validation before execution
    - Memory-enhanced decision making
    - Rate limit handling with adaptive delays
    """
    
    def __init__(
        self,
        vision: Any = None,
        actuation: Any = None,
        memory: Any = None,
        llm: Any = None,
        event_bus: EventBus | None = None,
    ) -> None:
        """Initialize cognitive agent."""
        self._vision = vision
        self._actuation = actuation
        self._memory = memory
        self._llm = llm
        self._event_bus = event_bus or EventBus()
        
        self._planner = HierarchicalPlanner(llm)
        self._reasoner = ReasoningEngine(llm)
        
        self._state = AgentState.IDLE
        self._context: AgentContext | None = None
        self._running = False
        self._paused = False
        
        # Enhanced tracking
        self._action_history = ActionHistory()
        self._retry_delays = [1, 2, 4, 8, 16]  # Exponential backoff
        self._rate_limit_cooldown = 0
        
        # Callbacks
        self._on_state_change: Callable[[AgentState], None] | None = None
        self._on_thought: Callable[[str], None] | None = None
        self._on_action: Callable[[dict], None] | None = None
    
    @property
    def state(self) -> AgentState:
        return self._state
    
    @property
    def is_running(self) -> bool:
        return self._running
    
    @property
    def context(self) -> AgentContext | None:
        return self._context
    
    def set_callbacks(
        self,
        on_state_change: Callable[[AgentState], None] | None = None,
        on_thought: Callable[[str], None] | None = None,
        on_action: Callable[[dict], None] | None = None,
    ) -> None:
        """Set callback functions for agent events."""
        self._on_state_change = on_state_change
        self._on_thought = on_thought
        self._on_action = on_action
    
    async def set_goal(self, goal: str) -> Plan:
        """Set a new goal for the agent."""
        logger.info("goal_set", goal=goal[:100])
        
        self._context = AgentContext(goal=goal)
        self._action_history = ActionHistory()  # Reset history
        
        # Generate plan
        self._set_state(AgentState.DECIDING)
        plan = await self._planner.create_plan(goal)
        self._context.plan = plan
        
        # Store in working memory
        if self._memory and hasattr(self._memory, "working"):
            await self._memory.working.set_goal(goal)
        
        self._set_state(AgentState.IDLE)
        return plan
    
    async def start(self) -> None:
        """Start agent execution."""
        if not self._context or not self._context.plan:
            raise ValueError("No goal set. Call set_goal first.")
        
        self._running = True
        self._paused = False
        
        logger.info("agent_started", goal=self._context.goal[:50])
        
        try:
            # First, try to execute with pre-defined routines (faster, more reliable)
            routine_success = await self._try_execute_with_routines(self._context.goal)
            
            if routine_success:
                logger.info("goal_completed_via_routine")
                self._emit_thought("✅ Goal completed using routine!")
                self._running = False
                return
            
            # Fall back to vision-based execution
            await self._run_loop()
        except asyncio.CancelledError:
            logger.info("agent_cancelled")
        except Exception as e:
            logger.error("agent_error", error=str(e))
            self._set_state(AgentState.ERROR)
            self._context.errors.append(str(e))
        finally:
            self._running = False
    
    async def _try_execute_with_routines(self, goal: str) -> bool:
        """
        Execute goal using intelligent task decomposition.
        
        Breaks complex goals into subtasks and executes each using:
        - Routines for known operations (keyboard shortcuts)
        - Vision/mouse for things that require visual feedback
        
        Returns:
            True if goal was fully executed
            False if it needs fallback to vision-only mode
        """
        from app.agent.routines import get_routines
        from app.agent.decomposer import get_decomposer, SmartExecutor
        
        if not self._actuation:
            return False
        
        routines = get_routines(self._actuation)
        decomposer = get_decomposer()
        
        self._emit_thought("🔍 Decomposing goal into subtasks...")
        
        # Decompose goal into subtasks
        subtasks = decomposer.decompose(goal)
        
        if not subtasks:
            self._emit_thought("🔄 No subtasks identified, using vision mode...")
            return False
        
        # Show decomposition
        self._emit_thought(f"📋 Identified {len(subtasks)} subtasks:")
        for i, task in enumerate(subtasks, 1):
            vision_mark = "👁️" if task.requires_vision else "⚡"
            self._emit_thought(f"   {i}. {vision_mark} {task.description}")
        
        # Create executor
        executor = SmartExecutor(routines, self._actuation, self._vision)
        executor.set_thought_callback(self._emit_thought)
        
        # Execute all subtasks
        success = await executor.execute_subtasks(subtasks)
        
        return success
    
    async def pause(self) -> None:
        """Pause agent execution."""
        self._paused = True
        self._set_state(AgentState.PAUSED)
        logger.info("agent_paused")
    
    async def resume(self) -> None:
        """Resume agent execution."""
        self._paused = False
        logger.info("agent_resumed")
    
    async def stop(self) -> None:
        """Stop agent execution."""
        self._running = False
        self._paused = False
        self._set_state(AgentState.IDLE)
        logger.info("agent_stopped")
    
    async def emergency_stop(self) -> None:
        """Emergency stop - immediately halt all actions."""
        self._running = False
        self._paused = False
        
        if self._actuation:
            # Release any held inputs
            pass
        
        self._set_state(AgentState.IDLE)
        logger.warning("emergency_stop_executed")
    
    # =========================================================================
    # OODA-R Loop
    # =========================================================================
    
    async def _run_loop(self) -> None:
        """Main OODA-R execution loop with enhanced error handling."""
        max_iterations = settings.agent.max_iterations
        iteration = 0
        consecutive_failures = 0
        
        while self._running and iteration < max_iterations:
            if self._paused:
                await asyncio.sleep(0.1)
                continue
            
            # Check for rate limit cooldown
            if self._rate_limit_cooldown > 0:
                await asyncio.sleep(1)
                self._rate_limit_cooldown -= 1
                continue
            
            iteration += 1
            logger.debug("loop_iteration", iteration=iteration)
            
            # Check if plan is complete
            if self._is_plan_complete():
                logger.info("plan_completed")
                await self._reflect_on_success()
                break
            
            # Detect loops
            if self._action_history.is_loop_detected():
                self._emit_thought("⚠️ Loop detected! Attempting recovery...")
                await self._handle_loop_recovery()
                consecutive_failures = 0
                continue
            
            # OODA-R cycle
            try:
                observation = await self._observe()
                
                if not observation.has_valid_data():
                    self._emit_thought("⚠️ Invalid observation, retrying...")
                    await asyncio.sleep(0.5)
                    continue
                
                orientation = await self._orient(observation)
                decision = await self._decide(orientation)
                
                if decision is None:
                    break
                
                success = await self._act(decision)
                await self._reflect(decision, success)
                
                if success:
                    consecutive_failures = 0
                else:
                    consecutive_failures += 1
                    
                    # Apply exponential backoff on repeated failures
                    if consecutive_failures > 1:
                        delay = self._retry_delays[min(consecutive_failures - 1, len(self._retry_delays) - 1)]
                        self._emit_thought(f"⏳ Backing off {delay}s after {consecutive_failures} failures")
                        await asyncio.sleep(delay)
                
                # Brief pause between iterations
                await asyncio.sleep(0.1)
                
            except Exception as e:
                logger.error("loop_iteration_error", error=str(e), iteration=iteration)
                consecutive_failures += 1
                
                if consecutive_failures >= 5:
                    self._emit_thought("❌ Too many consecutive failures, stopping")
                    break
        
        self._set_state(AgentState.IDLE)
    
    async def _observe(self) -> Observation:
        """Observe phase - capture current state with error handling."""
        self._set_state(AgentState.OBSERVING)
        self._emit_thought("👁️ Observing environment...")
        
        observation = Observation()
        
        if self._vision:
            # Capture screen
            if hasattr(self._vision, "capture"):
                try:
                    result = await self._vision.capture()
                    observation.screenshot = result.image
                except Exception as e:
                    logger.error("observation_capture_failed", error=str(e))
            
            # Extract text (optional, continue if fails)
            if hasattr(self._vision, "ocr") and observation.screenshot is not None:
                try:
                    ocr_result = await self._vision.ocr.extract(observation.screenshot)
                    observation.ocr_results = ocr_result.boxes
                except Exception as e:
                    logger.warning("ocr_extraction_failed", error=str(e))
            
            # Get active window
            if hasattr(self._vision, "window_manager") and self._vision.window_manager:
                try:
                    window = self._vision.window_manager.get_active_window()
                    if window:
                        observation.active_window = window.title
                except Exception as e:
                    logger.warning("window_info_failed", error=str(e))
        
        self._context.observations.append(observation)
        return observation
    
    async def _orient(self, observation: Observation) -> dict[str, Any]:
        """Orient phase - analyze situation with enhanced context."""
        self._set_state(AgentState.ORIENTING)
        self._emit_thought("🧭 Analyzing current situation...")
        
        # Build situational awareness
        orientation = {
            "active_window": observation.active_window,
            "visible_text": [box.text for box in observation.ocr_results[:20]],
            "current_step": self._context.current_step,
            "plan_progress": self._context.plan.progress if self._context.plan else 0,
            "recent_actions": self._action_history.get_recent_actions(5),
            "retry_count": self._context.retry_count,
        }
        
        # Check for unexpected states
        if self._context.current_step:
            expected = self._context.current_step.postconditions
            # Would compare expected vs actual state
        
        return orientation
    
    async def _decide(self, orientation: dict[str, Any]) -> PlanStep | None:
        """Decide phase - select next action with better recovery."""
        self._set_state(AgentState.DECIDING)
        
        if not self._context.plan:
            return None
        
        # Get next step from plan
        next_step = self._planner.get_next_step(self._context.plan)
        
        if not next_step:
            # Check if plan failed or completed
            if any(s.status == PlanStatus.FAILED for s in self._context.plan.steps):
                failed_step = next(s for s in self._context.plan.steps if s.status == PlanStatus.FAILED)
                self._emit_thought(f"⚠️ Step failed: {failed_step.description}. Replanning...")
                
                self._context.plan = await self._planner.replan(
                    self._context.plan,
                    failed_step.error or "Unknown error",
                    self._context.plan.steps.index(failed_step),
                )
                return self._planner.get_next_step(self._context.plan)
            return None
        
        self._context.current_step = next_step
        next_step.status = PlanStatus.IN_PROGRESS
        
        self._emit_thought(f"🎯 Decided: {next_step.description}")
        return next_step
    
    async def _act(self, step: PlanStep) -> bool:
        """Act phase - execute action with validation."""
        self._set_state(AgentState.ACTING)
        self._emit_thought(f"⚡ Executing: {step.action_type}")
        
        action_record = {
            "step_id": step.id,
            "action": step.action_type,
            "params": step.params,
            "timestamp": datetime.now().isoformat(),
        }
        
        if self._on_action:
            self._on_action(action_record)
        
        try:
            success = await self._execute_action(step)
            
            if success:
                self._planner.mark_step_complete(step)
                action_record["status"] = "completed"
            else:
                self._planner.mark_step_failed(step, "Action verification failed")
                action_record["status"] = "failed"
            
            self._context.actions_taken.append(action_record)
            self._action_history.add(action_record)
            return success
            
        except Exception as e:
            error_msg = str(e)
            self._planner.mark_step_failed(step, error_msg)
            action_record["status"] = "error"
            action_record["error"] = error_msg
            self._context.actions_taken.append(action_record)
            self._context.errors.append(error_msg)
            
            # Handle rate limiting
            if "429" in error_msg or "rate" in error_msg.lower():
                self._rate_limit_cooldown = 10
                self._emit_thought("⏸️ Rate limited - cooling down 10s")
            
            return False
    
    async def _execute_action(self, step: PlanStep) -> bool:
        """Execute a single action with robust post-action verification.
        
        IMPROVEMENTS:
        - Captures state BEFORE action for comparison
        - Waits for state change conditionally (not fixed time.sleep)
        - Verifies action effect through visual/state feedback
        - Retries with fallback if verification fails
        """
        if not self._actuation:
            logger.warning("no_actuation_system")
            await asyncio.sleep(0.5)
            return True
        
        action_type = step.action_type
        params = step.params
        
        # Special actions that need the full step object and don't use standard verification
        if action_type == "plan_next":
            return await self._execute_plan_next(step)
        elif action_type == "vision_decide":
            return await self._execute_vision_decide(step)
        
        # Capture pre-action state for verification
        pre_state = await self._capture_verification_state()
        
        # Execute the action
        action_executed = await self._perform_action(action_type, params)
        
        if not action_executed:
            return False
        
        # Verify action effect with conditional wait
        verified = await self._verify_action_effect(
            action_type, params, pre_state, 
            max_wait=params.get("verify_timeout", 3.0),
            expected_change=params.get("expected_change", None)
        )
        
        if not verified:
            logger.warning("action_verification_failed", 
                          action=action_type, 
                          params=params)
            # Optionally retry once
            if params.get("allow_retry", True):
                self._emit_thought("⚠️ Verification failed, retrying...")
                action_executed = await self._perform_action(action_type, params)
                if action_executed:
                    verified = await self._verify_action_effect(
                        action_type, params, pre_state, max_wait=2.0
                    )
        
        return verified
    
    async def _capture_verification_state(self) -> dict:
        """Capture current state for post-action verification."""
        state = {
            "timestamp": datetime.now(),
            "active_window": "",
            "visible_text": [],
            "cursor_pos": (0, 0)
        }
        
        try:
            if self._vision:
                # Get active window title
                if hasattr(self._vision, "window_manager") and self._vision.window_manager:
                    window = self._vision.window_manager.get_active_window()
                    if window:
                        state["active_window"] = window.title
                
                # Quick screen capture for text detection
                if hasattr(self._vision, "capture"):
                    result = await self._vision.capture()
                    if result and result.image is not None:
                        if hasattr(self._vision, "ocr"):
                            ocr_result = await self._vision.ocr.extract(result.image)
                            state["visible_text"] = [box.text for box in ocr_result.boxes[:30]]
            
            # Get cursor position
            if self._actuation and hasattr(self._actuation.mouse, "get_position"):
                state["cursor_pos"] = self._actuation.mouse.get_position()
                
        except Exception as e:
            logger.warning("state_capture_failed", error=str(e))
        
        return state
    
    async def _perform_action(self, action_type: str, params: dict) -> bool:
        """Perform the actual action execution."""
        try:
            if action_type == "click":
                x = params.get("x")
                y = params.get("y")
                
                if "target" in params and self._vision:
                    target = params["target"]
                    if hasattr(self._vision, "locator"):
                        match = self._vision.locator.find(target, self._context.observations[-1].ocr_results)
                        if match:
                            x, y = match.center
                
                if x is not None and y is not None:
                    await self._actuation.mouse.click(x, y)
                    return True
                return False
                    
            elif action_type == "type":
                text = params.get("text", "")
                if text:
                    await self._actuation.keyboard.type_text(text)
                    return True
                return False
                
            elif action_type == "hotkey":
                keys = params.get("keys", [])
                if keys:
                    await self._actuation.keyboard.hotkey(*keys)
                    return True
                return False
                
            elif action_type == "scroll":
                amount = params.get("amount", 3)
                await self._actuation.mouse.scroll(amount)
                return True
                
            elif action_type == "wait":
                seconds = params.get("seconds", 1.0)
                await asyncio.sleep(seconds)
                return True
                
            elif action_type == "observe":
                return True
            
            # plan_next and vision_decide are handled in _execute_action directly
            # since they need the full step object
            
            return False
            
        except Exception as e:
            logger.error("action_execution_error", action=action_type, error=str(e))
            return False
    
    async def _verify_action_effect(
        self, 
        action_type: str, 
        params: dict, 
        pre_state: dict,
        max_wait: float = 3.0,
        expected_change: str | None = None
    ) -> bool:
        """Verify that the action had the expected effect.
        
        Uses conditional waiting - polls for state change instead of fixed sleep.
        """
        # Some actions don't need verification
        if action_type in ["wait", "observe"]:
            return True
        
        # Define verification criteria based on action type
        poll_interval = 0.2
        elapsed = 0.0
        
        while elapsed < max_wait:
            await asyncio.sleep(poll_interval)
            elapsed += poll_interval
            
            # Capture post-action state
            post_state = await self._capture_verification_state()
            
            # Check for state change based on action type
            if action_type == "hotkey":
                keys = params.get("keys", [])
                
                # Win key should change window or show Start Menu
                if "win" in keys:
                    if self._detect_start_menu(post_state["visible_text"]):
                        logger.info("verification_passed", action="hotkey_win", reason="start_menu_detected")
                        return True
                    if post_state["active_window"] != pre_state["active_window"]:
                        logger.info("verification_passed", action="hotkey_win", reason="window_changed")
                        return True
                
                # Enter/Return should trigger navigation or action
                elif "enter" in keys or "return" in keys:
                    if post_state["active_window"] != pre_state["active_window"]:
                        logger.info("verification_passed", action="hotkey_enter", reason="window_changed")
                        return True
                    if post_state["visible_text"] != pre_state["visible_text"]:
                        logger.info("verification_passed", action="hotkey_enter", reason="text_changed")
                        return True
                
                # Ctrl+N should open new document dialog
                elif "ctrl" in keys and "n" in keys:
                    if self._detect_new_dialog(post_state["visible_text"]):
                        logger.info("verification_passed", action="hotkey_ctrl_n", reason="new_dialog_detected")
                        return True
                
                # Generic hotkey - check for any state change
                else:
                    if (post_state["active_window"] != pre_state["active_window"] or
                        post_state["visible_text"] != pre_state["visible_text"]):
                        logger.info("verification_passed", action="hotkey", reason="state_changed")
                        return True
            
            elif action_type == "type":
                typed_text = params.get("text", "")
                # Check if typed text appears on screen
                for text in post_state["visible_text"]:
                    if typed_text.lower() in text.lower():
                        logger.info("verification_passed", action="type", reason="text_visible")
                        return True
                # Also accept new text appearing (search results, etc)
                new_texts = set(post_state["visible_text"]) - set(pre_state["visible_text"])
                if new_texts:
                    logger.info("verification_passed", action="type", reason="new_text_appeared")
                    return True
            
            elif action_type == "click":
                # Click should change state in some way
                if (post_state["active_window"] != pre_state["active_window"] or
                    post_state["visible_text"] != pre_state["visible_text"]):
                    logger.info("verification_passed", action="click", reason="state_changed")
                    return True
            
            elif action_type == "scroll":
                # Scroll should change visible text
                if post_state["visible_text"] != pre_state["visible_text"]:
                    logger.info("verification_passed", action="scroll", reason="content_scrolled")
                    return True
            
            # Check for expected change if specified
            if expected_change:
                for text in post_state["visible_text"]:
                    if expected_change.lower() in text.lower():
                        logger.info("verification_passed", reason="expected_change_found")
                        return True
        
        # Timeout reached - verification failed
        logger.warning("verification_timeout", action=action_type, max_wait=max_wait)
        return False
    
    def _detect_start_menu(self, visible_text: list[str]) -> bool:
        """Detect if Start Menu is visible."""
        start_indicators = ["type here to search", "search", "all apps", "pinned", "recommended"]
        text_lower = " ".join(visible_text).lower()
        return any(ind in text_lower for ind in start_indicators)
    
    def _detect_new_dialog(self, visible_text: list[str]) -> bool:
        """Detect if a 'New Document' dialog is visible."""
        dialog_indicators = ["new", "create", "width", "height", "pixels", "document", "untitled"]
        text_lower = " ".join(visible_text).lower()
        return sum(1 for ind in dialog_indicators if ind in text_lower) >= 2
    
    async def _execute_plan_next(self, step: PlanStep) -> bool:
        """Execute dynamic planning step."""
        description = step.params.get("description", step.description)
        if description.startswith("Continue with: "):
            description = description[15:]
            
        self._emit_thought(f"📋 Planning next phase: {description}")
        
        observation = await self._observe()
        context = {
            "active_window": observation.active_window,
            "visible_text": [box.text for box in observation.ocr_results[:20]] if observation.ocr_results else [],
            "screen_size": (observation.screenshot.shape[1], observation.screenshot.shape[0]) if observation.screenshot is not None else (1920, 1080)
        }
        
        new_steps = await self._planner.plan_dynamic(description, context)
        
        if new_steps:
            self._planner.inject_steps(self._context.plan, new_steps, step.id)
            self._emit_thought(f"✅ Added {len(new_steps)} steps to plan")
            return True
        
        return False
    
    async def _execute_vision_decide(self, step: PlanStep) -> bool:
        """Enhanced vision-first mode with better loop prevention and context awareness."""
        goal = step.params.get("goal", self._context.goal)
        max_vision_steps = 25
        
        # Initialize memory
        from app.agent.memory import get_memory, Observation
        memory = get_memory()
        memory.start_session(goal)
        memory_context = memory.get_relevant_context(goal, limit=3)
        
        vision_history = ActionHistory(max_history=15)
        state_tracker = {"last_window": "", "state_changes": 0, "stuck_count": 0}
        
        for vision_step in range(max_vision_steps):
            self._emit_thought(f"👁️ Vision step {vision_step + 1}/{max_vision_steps}")
            
            # Early loop detection
            if vision_history.is_loop_detected(window=4, threshold=2):
                self._emit_thought("⚠️ Loop detected in vision mode, breaking...")
                break
            
            # Capture screen
            observation = await self._observe()
            
            # Broadcast frame
            await self._broadcast_vision_frame(observation)
            
            visible_elements = self._extract_visible_elements(observation)
            
            # Detect state changes
            current_window = observation.active_window or ""
            if current_window != state_tracker["last_window"]:
                state_tracker["state_changes"] += 1
                state_tracker["stuck_count"] = 0
                self._emit_thought(f"📍 State changed: {current_window}")
            else:
                state_tracker["stuck_count"] += 1
            
            state_tracker["last_window"] = current_window
            
            # Check if stuck
            if state_tracker["stuck_count"] > 6:
                self._emit_thought("⚠️ Appears stuck, trying recovery action...")
                if self._actuation:
                    await self._actuation.keyboard.hotkey("esc")
                    await asyncio.sleep(1)
                state_tracker["stuck_count"] = 0
            
            # Generate action
            action_data = await self._generate_vision_action(
                goal, observation, visible_elements, vision_history, memory_context
            )
            
            if not action_data:
                continue
            
            action = action_data.get("action", "")
            self._emit_thought(f"🎯 Vision decided: {action}")
            
            # Execute action
            if action == "done":
                self._emit_thought("✅ Goal achieved!")
                memory.end_session("success")
                return True
            
            success = await self._execute_vision_action(action_data, visible_elements)
            
            # Store in memory
            self._store_vision_observation(memory, goal, action_data, success, observation)
            
            # Track action
            vision_history.add(action_data)
            
            # Adaptive delay based on action type - longer for menu-opening actions
            keys = action_data.get("keys", [])
            if action == "hotkey" and "win" in keys:
                # Win key opens Start Menu - need longer delay to let it fully open
                delay = 1.5
            elif action == "hotkey":
                delay = 0.8
            elif action == "click":
                delay = 0.8
            elif action == "type":
                # After typing, wait a bit for search results
                delay = 0.5
            else:
                delay = 0.3
            await asyncio.sleep(delay)
        
        self._emit_thought("⏱️ Reached maximum vision steps")
        memory.end_session("max_steps_reached")
        return False
    
    async def _generate_vision_action(
        self, 
        goal: str, 
        observation: Observation,
        visible_elements: list[dict],
        history: ActionHistory,
        memory_context: str
    ) -> dict[str, Any] | None:
        """Generate next action using LLM with enhanced context."""
        from app.infrastructure.llm.base import GenerationConfig
        import json
        import re
        
        visible_text = ", ".join([e["text"] for e in visible_elements[:20]])
        recent_actions = history.get_recent_actions(4)
        recent_str = " → ".join(recent_actions) if recent_actions else "None"
        
        # Smarter state detection
        win_title = (observation.active_window or "").lower()
        state_hint, next_hint, warning = self._get_context_hints(
            visible_text, win_title, recent_actions, goal
        )
        
        prompt = f"""You control a Windows PC.

GOAL: {goal}
STATE: {state_hint}
VISIBLE: {visible_text[:200] if visible_text else 'Nothing clear'}
RECENT: {recent_str}
{warning}

{memory_context}

SEQUENCE TO OPEN APP:
1. hotkey ["win"] → Opens Start Menu
2. type "AppName" → Searches for app  
3. hotkey ["enter"] → Launches app
4. wait 2 → Wait for app to load

ACTIONS (JSON only):
{{"action": "hotkey", "keys": ["win"]}}
{{"action": "type", "text": "AppName"}}
{{"action": "hotkey", "keys": ["enter"]}}
{{"action": "wait", "seconds": 2}}
{{"action": "hotkey", "keys": ["ctrl", "n"]}}
{{"action": "done"}}

{next_hint}

Next action JSON:"""

        try:
            result = await self._llm.generate(
                prompt,
                GenerationConfig(max_tokens=100, temperature=0.1),
            )
            
            text = result.text.strip()
            json_match = re.search(r'\{[^{}]+\}', text)
            
            if json_match:
                return json.loads(json_match.group())
            else:
                logger.warning("vision_no_json", response=text[:100])
                return None
                
        except Exception as e:
            logger.error("vision_action_generation_failed", error=str(e))
            return None
    
    def _get_context_hints(
        self, 
        visible_text: str, 
        win_title: str, 
        recent_actions: list[str],
        goal: str
    ) -> tuple[str, str, str]:
        """Get context-aware state hint, next step hint, and warning."""
        visible_lower = visible_text.lower()
        goal_lower = goal.lower()
        warning = ""
        
        # Extract target app name from goal
        app_name = self._extract_app_name(goal_lower)
        
        # Check for repeated actions - give specific guidance
        if len(recent_actions) >= 2:
            last_action = recent_actions[-1]
            if recent_actions[-1] == recent_actions[-2]:
                if "hotkey:win" in last_action:
                    warning = f"\n⚠️ WARNING: Start Menu already open! NOW TYPE '{app_name}'"
                else:
                    warning = "\n⚠️ WARNING: You repeated the same action! DO SOMETHING DIFFERENT!"
            elif all("hotkey" in a for a in recent_actions[-2:]):
                warning = f"\n⚠️ WARNING: Stop pressing hotkeys! TYPE '{app_name}' to search!"
        
        # State detection with specific hints
        if any(kw in visible_lower for kw in ["type here to search", "search", "all apps", "pinned", "recommended"]):
            state = "🔍 START MENU IS OPEN"
            next_hint = f'YOU MUST TYPE NOW: {{"action": "type", "text": "{app_name}"}}'
        
        elif app_name in win_title.lower() or app_name in visible_lower:
            state = f"✅ {app_name.upper()} IS OPEN"
            # Check what to do in the app
            if "calculator" in app_name:
                # Extract numbers from goal
                import re
                numbers = re.findall(r'\d+', goal)
                if numbers:
                    next_hint = f"NEXT: Type the calculation using type action or click buttons"
                else:
                    next_hint = "NEXT: Perform calculation"
            elif "new" in goal_lower or "documento" in goal_lower or "novo" in goal_lower:
                next_hint = "NEXT: Press Ctrl+N for new document"
            else:
                next_hint = f"NEXT: Complete your task in {app_name}"
        
        elif any(kw in visible_lower for kw in ["new", "width", "height", "pixels", "create", "novo"]):
            state = "📄 NEW DOCUMENT DIALOG"
            next_hint = "NEXT: Press Enter to confirm"
        
        elif "desktop" in win_title.lower() or not win_title or "chrome" in win_title.lower():
            state = "🖥️ ON DESKTOP (need to open app)"
            next_hint = 'FIRST STEP: {{"action": "hotkey", "keys": ["win"]}}'
        
        else:
            state = f"📍 Window: {win_title}"
            if "start" in win_title.lower() or "menu" in win_title.lower():
                next_hint = f'TYPE NOW: {{"action": "type", "text": "{app_name}"}}'
            else:
                next_hint = "NEXT: Analyze screen and decide next step"
        
        return state, next_hint, warning
    
    def _extract_app_name(self, goal: str) -> str:
        """Extract the target application name from a goal string."""
        goal = goal.lower()
        
        # Common app name mappings
        app_keywords = {
            "calculator": "calculator",
            "calculadora": "calculator", 
            "calc": "calculator",
            "notepad": "notepad",
            "bloco de notas": "notepad",
            "photoshop": "photoshop",
            "chrome": "chrome",
            "firefox": "firefox",
            "word": "word",
            "excel": "excel",
            "paint": "paint",
            "explorer": "explorer",
            "explorador": "explorer",
            "terminal": "terminal",
            "cmd": "cmd",
            "powershell": "powershell",
            "vscode": "code",
            "visual studio code": "code",
            "spotify": "spotify",
            "discord": "discord",
            "corel": "coreldraw",
            "coreldraw": "coreldraw",
        }
        
        # Check for known apps
        for keyword, app in app_keywords.items():
            if keyword in goal:
                return app
        
        # Try to extract from common patterns like "abra o/a [app]" or "open [app]"
        import re
        patterns = [
            r"abr[ae]\s+(?:o|a)\s+(\w+)",  # Portuguese: abra o/a [app]
            r"open\s+(?:the\s+)?(\w+)",     # English: open [app]
            r"inicie\s+(?:o|a)\s+(\w+)",    # Portuguese: inicie o/a [app]
            r"start\s+(\w+)",                # English: start [app]
        ]
        
        for pattern in patterns:
            match = re.search(pattern, goal)
            if match:
                return match.group(1)
        
        # Fallback: return first noun-like word after common verbs
        words = goal.split()
        if len(words) > 1:
            for i, word in enumerate(words):
                if word in ["abra", "abrir", "open", "inicie", "start", "o", "a", "the"]:
                    if i + 1 < len(words):
                        return words[i + 1]
        
        return "app"
    
    async def _execute_vision_action(
        self, 
        action_data: dict[str, Any],
        visible_elements: list[dict]
    ) -> bool:
        """Execute action from vision mode."""
        action = action_data.get("action", "")
        
        try:
            if action == "hotkey":
                keys = action_data.get("keys", [])
                if keys and self._actuation:
                    await self._actuation.keyboard.hotkey(*keys)
                    await asyncio.sleep(0.5)
                    return True
            
            elif action == "type":
                text = action_data.get("text", "")
                if text and self._actuation:
                    await self._actuation.keyboard.type_text(text)
                    await asyncio.sleep(0.3)
                    return True
            
            elif action == "click":
                target = action_data.get("target", "")
                for element in visible_elements:
                    if target.lower() in element["text"].lower():
                        if self._actuation:
                            await self._actuation.mouse.click(element["x"], element["y"])
                            await asyncio.sleep(0.3)
                            return True
                self._emit_thought(f"❌ Target '{target}' not found")
                return False
            
            elif action == "wait":
                seconds = action_data.get("seconds", 1)
                await asyncio.sleep(seconds)
                return True
                
        except Exception as e:
            logger.error("vision_action_execution_failed", error=str(e))
            return False
        
        return False
    
    def _determine_state(self, visible_text: str, win_title: str) -> str:
        """Determine current state from context."""
        start_indicators = ["type here to search", "search", "all apps", "pinned"]
        
        if any(ind in visible_text.lower() for ind in start_indicators):
            return "START MENU OPEN - Type app name now!"
        elif win_title and "desktop" not in win_title:
            return f"App '{win_title}' is active"
        else:
            return "Desktop visible"
    
    def _extract_visible_elements(self, observation: Observation) -> list[dict]:
        """Extract visible UI elements from observation."""
        elements = []
        if observation.ocr_results:
            for box in observation.ocr_results[:30]:
                elements.append({
                    "text": box.text,
                    "x": box.x + box.width // 2,
                    "y": box.y + box.height // 2,
                })
        return elements
    
    async def _broadcast_vision_frame(self, observation: Observation) -> None:
        """Broadcast vision frame to websocket clients."""
        if observation.screenshot is not None:
            try:
                import cv2
                import base64
                from app.api.websocket import manager
                
                h, w = observation.screenshot.shape[:2]
                scale = min(640 / w, 480 / h)
                small = cv2.resize(observation.screenshot, (int(w * scale), int(h * scale)))
                small_rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
                _, buffer = cv2.imencode('.jpg', small_rgb, [cv2.IMWRITE_JPEG_QUALITY, 70])
                frame_b64 = base64.b64encode(buffer).decode('utf-8')
                await manager.broadcast_vision_frame(frame_b64)
            except Exception as e:
                logger.warning("frame_broadcast_failed", error=str(e))
    
    def _store_vision_observation(
        self,
        memory: Any,
        goal: str,
        action_data: dict,
        success: bool,
        observation: Observation
    ) -> None:
        """Store observation in memory."""
        try:
            from app.agent.memory import Observation as MemObs
            
            visible_text = ", ".join([box.text for box in observation.ocr_results[:20]]) if observation.ocr_results else ""
            
            obs = MemObs(
                timestamp=datetime.now().isoformat(),
                goal=goal,
                action=action_data,
                result="success" if success else "failed",
                screen_context=visible_text[:200],
                active_window=observation.active_window or ""
            )
            memory.store_observation(obs)
        except Exception as e:
            logger.warning("memory_store_failed", error=str(e))
    
    async def _handle_loop_recovery(self) -> None:
        """Handle detected loops with recovery strategies."""
        logger.warning("loop_detected", recent_actions=self._action_history.get_recent_actions())
        
        # Strategy 1: Clear state with ESC
        if self._actuation:
            self._emit_thought("🔄 Recovery: Pressing ESC to clear state")
            await self._actuation.keyboard.hotkey("esc")
            await asyncio.sleep(1)
        
        # Strategy 2: Reset current step
        if self._context.current_step:
            self._context.current_step.status = PlanStatus.PENDING
            self._context.retry_count += 1
        
        # Strategy 3: If stuck too many times, replan
        if self._context.retry_count > 3:
            self._emit_thought("🔄 Too many retries, requesting replan...")
            if self._context.plan and self._context.current_step:
                step_idx = self._context.plan.steps.index(self._context.current_step)
                self._context.plan = await self._planner.replan(
                    self._context.plan,
                    "Loop detected after multiple retries",
                    step_idx
                )
            self._context.retry_count = 0
        
        # Clear action history to break loop
        self._action_history = ActionHistory()
    
    async def _reflect(self, step: PlanStep, success: bool) -> None:
        """Reflect phase - learn from outcome."""
        self._set_state(AgentState.REFLECTING)
        
        if not success:
            # Analyze failure
            try:
                analysis = await self._reasoner.analyze_error(
                    step.error or "Action failed",
                    {"step": step.description, "action": step.action_type},
                )
                self._emit_thought(f"💭 Reflection: {analysis.get('analysis', 'Action failed')}")
            except Exception as e:
                logger.debug("reflection_failed", error=str(e))
        
        # Update episodic memory
        if self._memory and hasattr(self._memory, "episodic"):
            # Would save experience here
            pass
    
    async def _reflect_on_success(self) -> None:
        """Reflect on successful goal completion."""
        self._emit_thought("🎉 Goal completed successfully!")
        
        duration = (datetime.now() - self._context.start_time).total_seconds()
        self._emit_thought(f"⏱️ Completed in {duration:.1f}s with {len(self._context.actions_taken)} actions")
        
        try:
            chain = await self._reasoner.reason(
                f"Successfully completed: {self._context.goal}",
                f"Actions taken: {len(self._context.actions_taken)}, Errors: {len(self._context.errors)}",
                ReasoningType.REFLECTIVE,
            )
            
            for thought in chain.thoughts:
                self._emit_thought(f"💭 {thought.content}")
        except Exception as e:
            logger.debug("reflection_skipped", error=str(e))
    
    # =========================================================================
    # Helpers
    # =========================================================================
    
    def _set_state(self, state: AgentState) -> None:
        """Update agent state and notify."""
        if self._state != state:
            old_state = self._state
            self._state = state
            logger.debug("state_change", old=old_state, new=state)
            
            if self._on_state_change:
                try:
                    self._on_state_change(state)
                except Exception as e:
                    logger.error("state_change_callback_failed", error=str(e))
    
    def _emit_thought(self, thought: str) -> None:
        """Emit a thought for visualization."""
        logger.debug("thought", content=thought[:100])
        
        if self._on_thought:
            try:
                self._on_thought(thought)
            except Exception as e:
                logger.error("thought_callback_failed", error=str(e))
    
    def _is_plan_complete(self) -> bool:
        """Check if the plan is complete."""
        if not self._context or not self._context.plan:
            return False
        
        completed = sum(1 for s in self._context.plan.steps if s.status == PlanStatus.COMPLETED)
        failed = sum(1 for s in self._context.plan.steps if s.status == PlanStatus.FAILED)
        total = len(self._context.plan.steps)
        
        # Complete if all steps are done (completed or failed with no retry)
        all_done = all(
            step.status in (PlanStatus.COMPLETED, PlanStatus.FAILED)
            for step in self._context.plan.steps
        )
        
        # Log progress
        if total > 0:
            progress = (completed / total) * 100
            logger.debug("plan_progress", completed=completed, failed=failed, total=total, progress=f"{progress:.1f}%")
        
        return all_done
    
    def get_status_summary(self) -> dict[str, Any]:
        """Get current agent status summary."""
        if not self._context:
            return {"state": self.state, "running": self._running}
        
        return {
            "state": self.state,
            "running": self._running,
            "paused": self._paused,
            "goal": self._context.goal,
            "progress": self._context.plan.progress if self._context.plan else 0,
            "actions_taken": len(self._context.actions_taken),
            "errors": len(self._context.errors),
            "retry_count": self._context.retry_count,
            "duration_seconds": (datetime.now() - self._context.start_time).total_seconds(),
            "rate_limit_cooldown": self._rate_limit_cooldown,
        }