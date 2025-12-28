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
    
    def is_loop_detected(self, window: int = 5, threshold: int = 3) -> bool:
        """Detect if agent is in a loop."""
        if len(self.history) < window:
            return False
        
        recent = list(self.history)[-window:]
        signatures = [sig for sig, _ in recent]
        
        # Check for repetitive patterns
        for sig in set(signatures):
            if signatures.count(sig) >= threshold:
                return True
        
        # Check for alternating patterns (A->B->A->B)
        if len(signatures) >= 4:
            if signatures[-1] == signatures[-3] and signatures[-2] == signatures[-4]:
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
            await self._run_loop()
        except asyncio.CancelledError:
            logger.info("agent_cancelled")
        except Exception as e:
            logger.error("agent_error", error=str(e))
            self._set_state(AgentState.ERROR)
            self._context.errors.append(str(e))
        finally:
            self._running = False
    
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
        """Execute a single action with improved logic."""
        if not self._actuation:
            logger.warning("no_actuation_system")
            await asyncio.sleep(0.5)
            return True
        
        action_type = step.action_type
        params = step.params
        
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
                
        elif action_type == "type":
            text = params.get("text", "")
            await self._actuation.keyboard.type_text(text)
            return True
            
        elif action_type == "hotkey":
            keys = params.get("keys", [])
            await self._actuation.keyboard.hotkey(*keys)
            return True
            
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
            
        elif action_type == "plan_next":
            return await self._execute_plan_next(step)
        
        elif action_type == "vision_decide":
            return await self._execute_vision_decide(step)
        
        return False
    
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
            
            # Adaptive delay based on action type
            delay = 1.0 if action in ["hotkey", "click"] else 0.5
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
        recent_actions = " → ".join(history.get_recent_actions(4))
        
        # Smarter state detection
        win_title = (observation.active_window or "").lower()
        state_hint = self._determine_state(visible_text, win_title)
        
        prompt = f"""You are an AI agent controlling a Windows PC. Be smart and adaptive.

GOAL: {goal}
STATE: {state_hint}
VISIBLE: {visible_text[:250] if visible_text else 'Nothing clear'}
RECENT: {recent_actions if recent_actions else 'No history'}

{memory_context}

WORKFLOW FOR OPENING APPS:
1. hotkey ["win"] → Opens Start
2. type "AppName" → Searches
3. hotkey ["enter"] → Launches
4. wait 2 → App loads

ACTIONS (respond with ONLY valid JSON):
{{"action": "hotkey", "keys": ["win"]}}
{{"action": "type", "text": "text"}}
{{"action": "hotkey", "keys": ["enter"]}}
{{"action": "click", "target": "button text"}}
{{"action": "wait", "seconds": 2}}
{{"action": "done"}}

RULES:
- NEVER repeat same action twice
- After type → MUST do enter
- After enter → MUST wait
- If stuck → try ESC or different approach

Next action JSON:"""

        try:
            result = await self._llm.generate(
                prompt,
                GenerationConfig(max_tokens=150, temperature=0.2),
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
            if "429" in str(e):
                self._rate_limit_cooldown = 10
                await asyncio.sleep(10)
            return None
    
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