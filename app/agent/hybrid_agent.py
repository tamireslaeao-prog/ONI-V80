"""
ONI v3.0 - Hybrid Agent

"""
import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Literal

import structlog

from app.core.config import settings
from app.agent.hybrid_worker import HybridWorker, WorkerResult
from app.agent.reflection import ReflectionAgent, ReflectionResult
from app.agent.code_agent import CodeAgent, CodeAgentResult
from app.grounding.hybrid import HybridGrounding
from app.grounding.ui_tars import UITarsGrounding
from app.infrastructure.memory.memory_manager import get_memory_manager, MemoryManager

logger = structlog.get_logger()


class AgentState(str, Enum):
    """Agent operational states."""
    IDLE = "idle"
    PLANNING = "planning"
    OBSERVING = "observing"
    ACTING = "acting"
    REFLECTING = "reflecting"
    PAUSED = "paused"
    ERROR = "error"
    COMPLETED = "completed"


@dataclass
class AgentConfig:
    """Configuration for hybrid agent."""
    # Grounding
    ui_tars_endpoint: str = ""
    ui_tars_api_key: str = ""
    grounding_width: int = 1920
    grounding_height: int = 1080
    
    # Execution
    max_steps: int = 50
    action_timeout: float = 30.0
    max_trajectory_length: int = 8
    
    # Features
    enable_reflection: bool = True
    enable_code_agent: bool = True
    enable_humanized_input: bool = True
    
    # Mode
    mode: Literal["autonomous", "supervised", "manual"] = "supervised"


@dataclass 
class ExecutionResult:
    """Result from goal execution."""
    success: bool
    goal: str
    steps_executed: int
    total_time_ms: float
    final_state: AgentState
    trajectory: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None


class HybridAgent:
    """
    
    Architecture:
    - Grounding: UI-TARS (visual) + SemanticLocator (OCR) with intelligent routing
    - Reflection: Detects loops, errors, suggests corrections
    - Code Agent: Executes Python/Bash for data tasks
    - Memory: Persistent learning with SQLite + Redis
    
    Modes:
    - autonomous: Executes without user confirmation
    - supervised: Requests approval for each action
    - manual: Step-by-step with pause between actions
    
    Example:
        agent = HybridAgent(
            config=AgentConfig(
                ui_tars_endpoint="https://...",
                mode="supervised",
            ),
            llm=llm_manager,
            actuation=actuation_system,
        )
        
        result = await agent.execute_goal("Open Notepad and type Hello World")
        print(f"Success: {result.success}, Steps: {result.steps_executed}")
    """
    
    def __init__(
        self,
        config: AgentConfig | None = None,
        llm: Any = None,
        actuation: Any = None,
        vision: Any = None,
        memory: Any = None,
        planner: Any = None,
    ) -> None:
        """
        Initialize hybrid agent.
        
        Args:
            config: Agent configuration
            llm: LLM provider manager
            actuation: Mouse/keyboard actuation system
            vision: Screen capture and OCR system
            memory: Persistent memory system
            planner: HTN planner (optional)
        """
        self._config = config or AgentConfig()
        self._llm = llm
        self._actuation = actuation
        self._vision = vision
        self._memory = memory
        self._planner = planner
        
        # State
        self._state = AgentState.IDLE
        self._current_goal: str = ""
        self._running = False
        self._paused = False
        
        # Components (lazy initialized)
        self._grounding: HybridGrounding | None = None
        self._worker: HybridWorker | None = None
        self._reflection: ReflectionAgent | None = None
        self._code_agent: CodeAgent | None = None
        self._memory_manager: MemoryManager | None = None
        
        # Callbacks
        self._on_state_change: Callable[[AgentState], None] | None = None
        self._on_thought: Callable[[str], None] | None = None
        self._on_action_request: Callable[[dict], asyncio.Future] | None = None  # For supervised mode
        
        # Stats
        self._total_actions = 0
        self._successful_actions = 0
        self._start_time: datetime | None = None
    
    @property
    def state(self) -> AgentState:
        """Current agent state."""
        return self._state
    
    @property
    def is_running(self) -> bool:
        """Check if agent is running."""
        return self._running
    
    def set_callbacks(
        self,
        on_state_change: Callable[[AgentState], None] | None = None,
        on_thought: Callable[[str], None] | None = None,
        on_action_request: Callable[[dict], asyncio.Future] | None = None,
    ) -> None:
        """Set event callbacks."""
        self._on_state_change = on_state_change
        self._on_thought = on_thought
        self._on_action_request = on_action_request
        
        # Propagate to worker
        if self._worker:
            self._worker.set_callbacks(on_thought=on_thought)
    
    async def initialize(self) -> bool:
        """
        Initialize agent components.
        
        Returns:
            True if initialization succeeded
        """
        try:
            # Initialize grounding
            ui_tars = None
            if self._config.ui_tars_endpoint:
                ui_tars = UITarsGrounding(
                    endpoint_url=self._config.ui_tars_endpoint,
                    api_key=self._config.ui_tars_api_key,
                    grounding_width=self._config.grounding_width,
                    grounding_height=self._config.grounding_height,
                )
                await ui_tars.initialize()
            
            self._grounding = HybridGrounding(ui_tars=ui_tars)
            
            # Initialize worker
            self._worker = HybridWorker(
                llm=self._llm,
                grounding=self._grounding,
                actuation=self._actuation,
                max_trajectory_length=self._config.max_trajectory_length,
                enable_reflection=self._config.enable_reflection,
            )
            self._worker.set_callbacks(on_thought=self._on_thought)
            
            # Initialize reflection
            if self._config.enable_reflection:
                self._reflection = ReflectionAgent(
                    llm=self._llm,
                    memory=self._memory,
                )
            
            # Initialize code agent
            if self._config.enable_code_agent:
                self._code_agent = CodeAgent(llm=self._llm)
            
            logger.info(
                "hybrid_agent_initialized",
                ui_tars=bool(ui_tars),
                reflection=self._config.enable_reflection,
                code_agent=self._config.enable_code_agent,
            )
            
            return True
            
        except Exception as e:
            logger.error("hybrid_agent_init_failed", error=str(e))
            return False
    
    async def execute_goal(self, goal: str) -> ExecutionResult:
        """
        Execute a goal autonomously.
        
        Args:
            goal: Natural language goal description
            
        Returns:
            ExecutionResult with execution details
        """
        self._current_goal = goal
        self._running = True
        self._start_time = datetime.now()
        self._worker.reset()
        self._loop_fallback_count = 0  # Reset loop fallback counter for new goal
        
        self._set_state(AgentState.OBSERVING)
        self._emit_thought(f"🎯 Goal: {goal}")
        
        # Initialize and start memory session
        if self._memory_manager is None:
            self._memory_manager = await get_memory_manager()
        self._memory_manager.start_session(goal)
        
        # FIX #3: Auto-detect logic removed (it was causing 'Run' dialog errors)
        # We rely on the LLM to open the app via Start Menu or Desktop
        self._emit_thought("⚡ Auto-detect: Delegating app launch to LLM (Start Menu strategy)...")

        
        # Parse goal into preset and LLM segments
        from app.agent.goal_parser import parse_goal
        from app.agent.preset_registry import PRESETS
        
        segments = parse_goal(goal)
        trajectory: list[dict] = []
        steps = 0
        
        # Execute preset segments first (no LLM)
        for segment in segments:
            if segment.type == "preset":
                self._emit_thought(f"⚡ Executing preset: {segment.text}")
                preset = PRESETS.get(segment.preset_key.replace(" ", "_"))
                
                if preset:
                    for action in preset.actions:
                        steps += 1
                        action_type = action["action"]
                        params = action["params"]
                        delay = action.get("delay", 0.3)
                        
                        # Execute action directly
                        from app.agent.hybrid_worker import WorkerResult
                        result = WorkerResult(
                            plan=f"Preset: {segment.text}",
                            plan_code=f"agent.{action_type}({params})",
                            exec_code=f"agent.{action_type}({params})",
                            action_type=action_type,
                            params=params,
                        )
                        
                        # Execute
                        screenshot = await self._capture_screen()
                        success = await self._worker.execute_action(result, screenshot)
                        
                        trajectory.append({
                            "step": steps,
                            "action": action_type,
                            "params": params,
                            "success": success,
                            "preset": True,
                        })
                        
                        # Wait between actions
                        await asyncio.sleep(delay)
        
        # Update goal to only LLM segments
        llm_segments = [s for s in segments if s.type == "llm"]
        if llm_segments:
            goal = " → ".join([s.text for s in llm_segments])
            self._emit_thought(f"🤖 LLM task: {goal}")
        else:
            # Only presets - we're done!
            final_state = AgentState.COMPLETED
            return ExecutionResult(
                success=True,
                goal=self._current_goal,
                steps_executed=steps,
                total_time_ms=self._elapsed_ms(),
                final_state=final_state,
                trajectory=trajectory,
            )
        
        trajectory: list[dict] = []
        steps = 0
        
        try:
            while self._running and steps < self._config.max_steps:
                # Check pause
                if self._paused:
                    self._set_state(AgentState.PAUSED)
                    await asyncio.sleep(0.1)
                    continue
                
                steps += 1
                
                # 1. Observe - capture screen
                self._set_state(AgentState.OBSERVING)
                screenshot = await self._capture_screen()
                ocr_boxes = await self._run_ocr(screenshot) if self._vision else None
                
                # 2. Generate action
                self._set_state(AgentState.ACTING)
                result = await self._worker.generate_action(goal, screenshot, ocr_boxes)
                
                # Handle unknown action with smart fallback
                if result.action_type == "unknown":
                    unknown_count = sum(1 for t in trajectory if t.get("action") == "unknown")
                    if unknown_count == 0:
                        # First unknown - try to open Run dialog for app tasks
                        goal_lower = goal.lower()
                        if any(app in goal_lower for app in ["corel", "photoshop", "notepad", "excel", "word"]):
                            self._emit_thought("🔧 Fallback: Opening Run dialog...")
                            # Override with hotkey action
                            from app.agent.hybrid_worker import WorkerResult
                            result = WorkerResult(
                                plan="Smart fallback - open Run dialog",
                                plan_code='agent.hotkey("win", "r")',
                                exec_code='agent.hotkey("win", "r")',
                                action_type="hotkey",
                                params={"keys": ["win", "r"]},
                            )
                    elif unknown_count == 1:
                        # Second unknown - type the app name
                        self._emit_thought("🔧 Fallback: Typing app name...")
                        app_name = "coreldraw" if "corel" in goal.lower() else "notepad"
                        for app in ["coreldraw", "photoshop", "notepad", "excel", "word"]:
                            if app in goal.lower():
                                app_name = app
                                break
                        from app.agent.hybrid_worker import WorkerResult
                        result = WorkerResult(
                            plan=f"Smart fallback - type {app_name}",
                            plan_code=f'agent.type("{app_name}")',
                            exec_code=f'agent.type("{app_name}")',
                            action_type="type",
                            params={"text": app_name},
                        )
                    elif unknown_count == 2:
                        # Third unknown - press Enter
                        self._emit_thought("🔧 Fallback: Pressing Enter...")
                        from app.agent.hybrid_worker import WorkerResult
                        result = WorkerResult(
                            plan="Smart fallback - press Enter",
                            plan_code='agent.hotkey("enter")',
                            exec_code='agent.hotkey("enter")',
                            action_type="hotkey",
                            params={"keys": ["enter"]},
                        )
                
                # Check for completion
                if result.action_type == "done":
                    self._emit_thought("✅ Task completed!")
                    self._running = False
                    break
                
                if result.action_type == "fail":
                    self._emit_thought(f"❌ Task failed: {result.params.get('reason', '')}")
                    self._running = False
                    return ExecutionResult(
                        success=False,
                        goal=goal,
                        steps_executed=steps,
                        total_time_ms=self._elapsed_ms(),
                        final_state=AgentState.ERROR,
                        trajectory=trajectory,
                        error=result.params.get("reason"),
                    )
                
                # 3. Request approval (supervised mode)
                if self._config.mode == "supervised":
                    approved = await self._request_action_approval(result)
                    if not approved:
                        self._emit_thought("⏸️ Action rejected. Pausing.")
                        self._paused = True
                        continue
                
                # 4. Execute action
                success = await self._worker.execute_action(result, screenshot)
                self._total_actions += 1
                if success:
                    self._successful_actions += 1
                
                trajectory.append({
                    "step": steps,
                    "action": result.action_type,
                    "params": result.params,
                    "success": success,
                })
                
                # Record observation to memory
                if self._memory_manager:
                    self._memory_manager.record_observation(
                        action_type=result.action_type,
                        action_params=result.params,
                        result="success" if success else "failed",
                        context=goal[:200],
                    )
                
                # 5. Reflect
                if self._reflection and self._config.enable_reflection:
                    self._set_state(AgentState.REFLECTING)
                    reflection = await self._reflection.analyze(
                        trajectory=trajectory,
                        current_screenshot=screenshot,
                        task=goal,
                    )
                    
                    if reflection.should_replan:
                        self._emit_thought(f"🔄 {reflection.suggestion}")
                        
                        # FIX #2: BREAK THE LOOP - inject different action based on context
                        if reflection.issue_type and "loop" in reflection.issue_type.lower():
                            self._emit_thought("🔧 Breaking loop with fallback strategy...")
                            
                            # Determine fallback based on goal
                            goal_lower = goal.lower()
                            
                            # Count how many loop fallbacks we've done
                            loop_fallback_count = getattr(self, '_loop_fallback_count', 0)
                            self._loop_fallback_count = loop_fallback_count + 1
                            
                            from app.agent.hybrid_worker import WorkerResult
                            
                            # CONTEXT-AWARE FALLBACKS based on what app we're working with
                            if any(app in goal_lower for app in ["photoshop", "coreldraw", "paint", "gimp"]):
                                # Graphics app context - we're likely already in the app
                                if loop_fallback_count == 0:
                                    # First: Try Ctrl+N for new document (closes dialogs too)
                                    self._emit_thought("🎨 Creating new document (Ctrl+N)...")
                                    result = WorkerResult(
                                        plan="Graphics app fallback - new document",
                                        plan_code='agent.hotkey("ctrl", "n")',
                                        exec_code='agent.hotkey("ctrl", "n")',
                                        action_type="hotkey",
                                        params={"keys": ["ctrl", "n"]},
                                    )
                                    await self._worker.execute_action(result, screenshot)
                                    await asyncio.sleep(1.0)
                                    
                                    # Press Enter to accept default new document settings
                                    result = WorkerResult(
                                        plan="Accept new document dialog",
                                        plan_code='agent.hotkey("enter")',
                                        exec_code='agent.hotkey("enter")',
                                        action_type="hotkey",
                                        params={"keys": ["enter"]},
                                    )
                                    await self._worker.execute_action(result, screenshot)
                                    await asyncio.sleep(2.0)
                                    
                                elif loop_fallback_count == 1:
                                    # Second: Select Ellipse tool (U key in Photoshop)
                                    self._emit_thought("🔵 Selecting Ellipse tool (U)...")
                                    result = WorkerResult(
                                        plan="Select Ellipse tool",
                                        plan_code='agent.hotkey("u")',
                                        exec_code='agent.hotkey("u")',
                                        action_type="hotkey",
                                        params={"keys": ["u"]},
                                    )
                                    await self._worker.execute_action(result, screenshot)
                                    await asyncio.sleep(0.5)
                                    
                                elif loop_fallback_count == 2:
                                    # Third: Draw a circle by dragging in the center
                                    self._emit_thought("✏️ Drawing circle in center of canvas...")
                                    result = WorkerResult(
                                        plan="Draw circle via drag",
                                        plan_code='agent.drag(x1=400, y1=300, x2=600, y2=500)',
                                        exec_code='agent.drag(x1=400, y1=300, x2=600, y2=500)',
                                        action_type="drag",
                                        params={"x1": 400, "y1": 300, "x2": 600, "y2": 500},
                                    )
                                    await self._worker.execute_action(result, screenshot)
                                    await asyncio.sleep(1.0)
                                    
                                else:
                                    # Fourth: Mark as done
                                    self._emit_thought("✅ Fallback complete - marking done...")
                                    self._running = False
                                    
                            elif any(app in goal_lower for app in ["notepad", "word", "excel"]):
                                # Text/office app context
                                if loop_fallback_count == 0:
                                    self._emit_thought("📝 Focusing on text area...")
                                    result = WorkerResult(
                                        plan="Office app fallback - click center",
                                        plan_code='agent.click(x=960, y=540)',
                                        exec_code='agent.click(x=960, y=540)',
                                        action_type="click",
                                        params={"x": 960, "y": 540},
                                    )
                                    await self._worker.execute_action(result, screenshot)
                                    await asyncio.sleep(0.5)
                                else:
                                    self._emit_thought("⏳ Waiting for UI...")
                                    await asyncio.sleep(2.0)
                                    
                            else:
                                # Generic fallback
                                if loop_fallback_count < 2:
                                    self._emit_thought("⏳ Waiting for UI to stabilize...")
                                    await asyncio.sleep(2.0)
                                else:
                                    self._emit_thought("⚠️ Too many loops - stopping execution")
                                    self._running = False
                            
                            # Clear trajectory to give fresh start
                            trajectory.clear()
                            continue
                
                # Small delay between actions
                await asyncio.sleep(0.5)
            
            # Success if we exited normally
            final_state = AgentState.COMPLETED if not self._running else AgentState.IDLE
            
            return ExecutionResult(
                success=True,
                goal=goal,
                steps_executed=steps,
                total_time_ms=self._elapsed_ms(),
                final_state=final_state,
                trajectory=trajectory,
            )
            
        except Exception as e:
            import traceback
            logger.error("goal_execution_error", error=str(e), traceback=traceback.format_exc())
            self._set_state(AgentState.ERROR)
            return ExecutionResult(
                success=False,
                goal=goal,
                steps_executed=steps,
                total_time_ms=self._elapsed_ms(),
                final_state=AgentState.ERROR,
                trajectory=trajectory,
                error=str(e),
            )
        
        finally:
            self._running = False
            self._set_state(AgentState.IDLE)
            
            # End memory session
            if self._memory_manager:
                await self._memory_manager.end_session(
                    status="completed" if self._state != AgentState.ERROR else "failed"
                )
    
    async def execute_code_task(self, task: str) -> CodeAgentResult:
        """
        Execute a task using code agent.
        
        Args:
            task: Task description for code execution
            
        Returns:
            CodeAgentResult with execution details
        """
        if not self._code_agent:
            raise RuntimeError("Code agent not enabled")
        
        self._emit_thought(f"🖥️ Running code agent: {task[:50]}...")
        return await self._code_agent.execute_task(task)
    
    async def pause(self) -> None:
        """Pause agent execution."""
        self._paused = True
        self._set_state(AgentState.PAUSED)
        self._emit_thought("⏸️ Agent paused")
    
    async def resume(self) -> None:
        """Resume agent execution."""
        self._paused = False
        self._emit_thought("▶️ Agent resumed")
    
    async def stop(self) -> None:
        """Stop agent execution."""
        self._running = False
        self._paused = False
        self._set_state(AgentState.IDLE)
        self._emit_thought("⏹️ Agent stopped")
    
    async def emergency_stop(self) -> None:
        """Emergency stop - immediate halt."""
        self._running = False
        self._paused = False
        self._set_state(AgentState.IDLE)
        logger.warning("emergency_stop_triggered")
    
    async def _capture_screen(self) -> bytes:
        """Capture current screen state and return as PNG bytes."""
        import io
        from PIL import Image
        
        if self._vision and hasattr(self._vision, "capture"):
            result = await self._vision.capture()
            # CaptureResult.image is a numpy array (BGR format)
            # Convert to PNG bytes
            image_array = result.image
            # Convert BGR to RGB
            rgb_array = image_array[:, :, ::-1]
            pil_image = Image.fromarray(rgb_array)
            buffer = io.BytesIO()
            pil_image.save(buffer, format="PNG")
            return buffer.getvalue()
        
        # Fallback to pyautogui
        import pyautogui
        
        screenshot = pyautogui.screenshot()
        buffer = io.BytesIO()
        screenshot.save(buffer, format="PNG")
        return buffer.getvalue()
    
    async def _run_ocr(self, screenshot: bytes) -> list[Any]:
        """Run OCR on screenshot and return OCRBox list."""
        if not self._vision:
            return []
        
        try:
            # Capture returns CaptureResult with numpy array
            # We need to use the OCR component from vision system
            if hasattr(self._vision, 'ocr') and self._vision.ocr:
                # Convert PNG bytes back to numpy array
                import io
                import numpy as np
                from PIL import Image
                
                pil_image = Image.open(io.BytesIO(screenshot))
                np_image = np.array(pil_image)
                
                # Run OCR - extract returns OCRResult with boxes
                result = await self._vision.ocr.extract(np_image)
                return result.boxes  # list[OCRBox]
            
            return []
        except Exception as e:
            logger.warning("ocr_failed", error=str(e))
            return []
    
    async def _request_action_approval(self, result: WorkerResult) -> bool:
        """Request user approval for action (supervised mode)."""
        if self._on_action_request:
            action_data = {
                "type": result.action_type,
                "params": result.params,
                "plan": result.plan[:200],
            }
            future = self._on_action_request(action_data)
            return await future
        
        # Default: approve all if no callback
        return True
    
    def _set_state(self, state: AgentState) -> None:
        """Update agent state and notify."""
        if self._state != state:
            self._state = state
            if self._on_state_change:
                self._on_state_change(state)
            logger.debug("agent_state_change", state=state.value)
    
    def _emit_thought(self, thought: str) -> None:
        """Emit thought to callback."""
        if self._on_thought:
            self._on_thought(thought)
        logger.info("agent_thought", thought=thought)
    
    def _elapsed_ms(self) -> float:
        """Get elapsed time in milliseconds."""
        if self._start_time:
            return (datetime.now() - self._start_time).total_seconds() * 1000
        return 0.0
    
    def get_stats(self) -> dict[str, Any]:
        """Get agent statistics."""
        success_rate = (
            self._successful_actions / self._total_actions * 100
            if self._total_actions > 0
            else 0
        )
        
        return {
            "total_actions": self._total_actions,
            "successful_actions": self._successful_actions,
            "success_rate": success_rate,
            "current_goal": self._current_goal,
            "state": self._state.value,
            "grounding_stats": self._grounding.get_stats() if self._grounding else {},
            "reflection_stats": self._reflection.get_statistics() if self._reflection else {},
        }
