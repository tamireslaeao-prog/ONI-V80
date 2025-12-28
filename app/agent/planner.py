"""
ONI v2.0 - Enhanced Hierarchical Planner
Multi-level planning with HTN decomposition, hybrid mode, and intelligent replanning
"""
import asyncio
import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional

import structlog

from app.core.config import settings

logger = structlog.get_logger()


class PlanStatus(str, Enum):
    """Plan execution status."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"


class StepType(str, Enum):
    """Type of plan step."""
    ACTION = "action"
    SUBTASK = "subtask"
    CONDITIONAL = "conditional"
    LOOP = "loop"
    PARALLEL = "parallel"


class PlanningMode(str, Enum):
    """Planning mode for goal execution."""
    TEMPLATE = "template"      # Use predefined templates
    HYBRID = "hybrid"          # Templates + LLM fallback
    VISION_FIRST = "vision"    # Pure visual understanding


class ErrorType(str, Enum):
    """Classification of errors for smart replanning."""
    ELEMENT_NOT_FOUND = "element_not_found"
    TIMEOUT = "timeout"
    PERMISSION_DENIED = "permission_denied"
    RATE_LIMIT = "rate_limit"
    UNKNOWN = "unknown"


@dataclass
class PlanStep:
    """A step in the execution plan."""
    id: str
    type: StepType
    description: str
    action_type: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    preconditions: list[str] = field(default_factory=list)
    postconditions: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    children: list["PlanStep"] = field(default_factory=list)
    status: PlanStatus = PlanStatus.PENDING
    result: Any = None
    error: str | None = None
    estimated_duration: float = 5.0


@dataclass
class Plan:
    """Complete execution plan."""
    id: str
    goal: str
    steps: list[PlanStep]
    created_at: datetime = field(default_factory=datetime.now)
    status: PlanStatus = PlanStatus.PENDING
    current_step_index: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)
    
    @property
    def total_steps(self) -> int:
        return len(self.steps)
    
    @property
    def completed_steps(self) -> int:
        return sum(1 for s in self.steps if s.status == PlanStatus.COMPLETED)
    
    @property
    def progress(self) -> float:
        if self.total_steps == 0:
            return 0.0
        return self.completed_steps / self.total_steps


class ActionValidator:
    """Validates actions before execution."""
    
    # Valid action types and their required params
    VALID_ACTIONS = {
        "hotkey": {"required": ["keys"], "optional": []},
        "type": {"required": ["text"], "optional": ["delay"]},
        "click": {"required": [], "optional": ["x", "y", "target", "button"]},
        "scroll": {"required": [], "optional": ["amount", "direction"]},
        "wait": {"required": [], "optional": ["seconds"]},
        "observe": {"required": [], "optional": []},
        "vision_decide": {"required": [], "optional": ["goal"]},
        "plan_next": {"required": [], "optional": ["description"]},
        "done": {"required": [], "optional": []},
    }
    
    @classmethod
    def validate(cls, action: dict[str, Any]) -> tuple[bool, str]:
        """
        Validate an action dict.
        
        Returns:
            Tuple of (is_valid, error_message)
        """
        action_type = action.get("action", action.get("action_type"))
        
        if not action_type:
            return False, "Missing action type"
        
        if action_type not in cls.VALID_ACTIONS:
            return False, f"Unknown action type: {action_type}"
        
        spec = cls.VALID_ACTIONS[action_type]
        params = action.get("params", action)
        
        # Check required params
        for req in spec["required"]:
            if req not in params or params[req] is None:
                return False, f"Missing required param '{req}' for action '{action_type}'"
        
        # Validate specific params
        if action_type == "hotkey":
            keys = params.get("keys", [])
            if not isinstance(keys, list) or len(keys) == 0:
                return False, "hotkey requires non-empty 'keys' list"
        
        if action_type == "type":
            text = params.get("text", "")
            if not isinstance(text, str):
                return False, "type requires 'text' to be a string"
        
        if action_type == "click":
            if "target" not in params and ("x" not in params or "y" not in params):
                return False, "click requires either 'target' or both 'x' and 'y'"
        
        return True, ""
    
    @classmethod
    def sanitize(cls, action: dict[str, Any]) -> dict[str, Any]:
        """Sanitize and normalize an action dict."""
        action_type = action.get("action", action.get("action_type", "unknown"))
        
        sanitized = {"action": action_type}
        
        # Copy relevant params
        if action_type == "hotkey":
            sanitized["keys"] = action.get("keys", action.get("params", {}).get("keys", []))
        elif action_type == "type":
            sanitized["text"] = str(action.get("text", action.get("params", {}).get("text", "")))
        elif action_type == "click":
            if "target" in action or "target" in action.get("params", {}):
                sanitized["target"] = action.get("target", action.get("params", {}).get("target"))
            if "x" in action or "x" in action.get("params", {}):
                sanitized["x"] = action.get("x", action.get("params", {}).get("x"))
                sanitized["y"] = action.get("y", action.get("params", {}).get("y"))
        elif action_type == "wait":
            sanitized["seconds"] = action.get("seconds", action.get("params", {}).get("seconds", 1))
        elif action_type == "scroll":
            sanitized["amount"] = action.get("amount", action.get("params", {}).get("amount", 3))
        
        return sanitized


class HierarchicalPlanner:
    """
    Enhanced Hierarchical Task Network (HTN) style planner.
    
    Features:
    - Goal decomposition into sub-goals
    - Hybrid mode: templates + LLM fallback
    - Action validation before execution
    - Retry with exponential backoff
    - Smart replanning with error classification
    """
    
    # Simple action keywords that may benefit from templates
    SIMPLE_ACTIONS = ["open", "close", "save", "new", "copy", "paste", "undo"]
    
    def __init__(
        self, 
        llm: Any = None, 
        mode: PlanningMode = PlanningMode.VISION_FIRST
    ) -> None:
        """Initialize planner."""
        self._llm = llm
        self._plan_counter = 0
        self._step_counter = 0
        self._mode = mode
        self._task_templates = self._load_task_templates() if mode != PlanningMode.VISION_FIRST else {}
    
    def _load_task_templates(self) -> dict[str, list[dict[str, Any]]]:
        """Load predefined templates for common tasks."""
        return {
            "open_app": [
                {"action": "hotkey", "keys": ["win"], "description": "Open Start Menu"},
                {"action": "wait", "seconds": 0.5, "description": "Wait for menu"},
                {"action": "type", "text": "{app_name}", "description": "Type app name"},
                {"action": "wait", "seconds": 0.5, "description": "Wait for search"},
                {"action": "hotkey", "keys": ["enter"], "description": "Launch app"},
                {"action": "wait", "seconds": 2, "description": "Wait for app to load"},
            ],
            "new_document": [
                {"action": "hotkey", "keys": ["ctrl", "n"], "description": "Create new document"},
                {"action": "wait", "seconds": 1, "description": "Wait for new document"},
            ],
            "save_document": [
                {"action": "hotkey", "keys": ["ctrl", "s"], "description": "Save document"},
                {"action": "wait", "seconds": 0.5, "description": "Wait for save"},
            ],
        }
    
    def _should_use_template(self, goal: str) -> bool:
        """Check if goal is simple enough for template-based planning."""
        goal_lower = goal.lower()
        return any(action in goal_lower for action in self.SIMPLE_ACTIONS)
    
    def _classify_error(self, error: str) -> ErrorType:
        """Classify error for smart replanning."""
        error_lower = error.lower()
        
        if any(kw in error_lower for kw in ["not found", "cannot find", "missing", "no element"]):
            return ErrorType.ELEMENT_NOT_FOUND
        elif any(kw in error_lower for kw in ["timeout", "timed out", "too slow"]):
            return ErrorType.TIMEOUT
        elif any(kw in error_lower for kw in ["permission", "denied", "access", "admin"]):
            return ErrorType.PERMISSION_DENIED
        elif any(kw in error_lower for kw in ["rate limit", "429", "too many"]):
            return ErrorType.RATE_LIMIT
        else:
            return ErrorType.UNKNOWN

    async def create_plan(
        self,
        goal: str,
        context: dict[str, Any] | None = None,
    ) -> Plan:
        """Create an execution plan for a goal."""
        self._plan_counter += 1
        plan_id = f"plan_{self._plan_counter}"
        
        logger.info("creating_plan", goal=goal[:50], plan_id=plan_id, mode=self._mode)
        
        # Vision-first mode: Create single vision_decide step
        if self._mode == PlanningMode.VISION_FIRST:
            logger.info("using_vision_first_mode")
            return Plan(
                id=plan_id,
                goal=goal,
                steps=[
                    PlanStep(
                        id=self._next_step_id(),
                        type=StepType.ACTION,
                        description="Observe screen and decide next action",
                        action_type="vision_decide",
                        params={"goal": goal},
                    )
                ]
            )
        
        # Hybrid mode: Try template first, then LLM
        if self._mode == PlanningMode.HYBRID and self._should_use_template(goal):
            template_match = self._match_template(goal)
            if template_match:
                logger.info("using_template", template=template_match["template"])
                steps = self._expand_template(template_match["template"], template_match["params"])
                return Plan(id=plan_id, goal=goal, steps=steps)
        
        # LLM-based planning with retry
        steps = await self._llm_plan_with_retry(goal, context)
        
        # Validate all steps
        validated_steps = []
        for step in steps:
            is_valid, error = ActionValidator.validate({"action_type": step.action_type, "params": step.params})
            if is_valid:
                validated_steps.append(step)
            else:
                logger.warning("invalid_step_removed", step=step.description, error=error)
        
        logger.info("plan_created", plan_id=plan_id, steps=len(validated_steps))
        return Plan(id=plan_id, goal=goal, steps=validated_steps or steps)
    
    def _next_step_id(self) -> str:
        """Generate next step ID."""
        self._step_counter += 1
        return f"step_{self._step_counter}"
    
    def _match_template(self, goal: str) -> Optional[dict[str, Any]]:
        """Match goal to a template."""
        goal_lower = goal.lower()
        
        # Open app template
        open_patterns = [
            r"(?:open|launch|start|run)\s+(?:the\s+)?(.+?)(?:\s+app(?:lication)?)?$",
            r"abr[aei]r?\s+(?:o\s+)?(.+)",  # Portuguese
        ]
        
        for pattern in open_patterns:
            match = re.search(pattern, goal_lower)
            if match:
                return {
                    "template": "open_app",
                    "params": {"app_name": match.group(1).strip()}
                }
        
        # New document template
        if any(kw in goal_lower for kw in ["new document", "novo documento", "create new"]):
            return {"template": "new_document", "params": {}}
        
        # Save template
        if any(kw in goal_lower for kw in ["save", "salvar"]):
            return {"template": "save_document", "params": {}}
        
        return None
    
    def _expand_template(
        self,
        template_name: str,
        params: dict[str, str],
    ) -> list[PlanStep]:
        """Expand a template into plan steps."""
        template = self._task_templates.get(template_name, [])
        steps = []
        
        for action in template:
            step_params = {}
            for key, value in action.items():
                if key in ["action", "description"]:
                    continue
                if isinstance(value, str) and "{" in value:
                    step_params[key] = value.format(**params)
                else:
                    step_params[key] = value
            
            steps.append(PlanStep(
                id=self._next_step_id(),
                type=StepType.ACTION,
                description=action.get("description", action["action"]),
                action_type=action["action"],
                params=step_params,
            ))
        
        return steps
    
    async def _llm_plan_with_retry(
        self,
        goal: str,
        context: dict[str, Any] | None,
        max_retries: int = 3
    ) -> list[PlanStep]:
        """LLM planning with exponential backoff retry."""
        last_error = None
        
        for attempt in range(max_retries):
            timeout = 30 * (2 ** attempt)  # 30s, 60s, 120s
            
            try:
                return await asyncio.wait_for(
                    self._llm_plan(goal, context),
                    timeout=timeout
                )
            except asyncio.TimeoutError:
                last_error = f"Timeout after {timeout}s"
                logger.warning("llm_plan_timeout", attempt=attempt + 1, timeout=timeout)
            except Exception as e:
                last_error = str(e)
                logger.warning("llm_plan_error", attempt=attempt + 1, error=last_error[:100])
            
            if attempt < max_retries - 1:
                await asyncio.sleep(2 ** attempt)  # 1s, 2s, 4s
        
        # Fallback to vision_decide on failure
        logger.warning("llm_plan_failed_fallback_vision", error=last_error)
        return [PlanStep(
            id=self._next_step_id(),
            type=StepType.ACTION,
            description="Observe and decide (fallback)",
            action_type="vision_decide",
            params={"goal": goal},
        )]
    
    async def _llm_plan(
        self,
        goal: str,
        context: dict[str, Any] | None,
    ) -> list[PlanStep]:
        """Generate plan using LLM."""
        if not self._llm:
            return [PlanStep(
                id=self._next_step_id(),
                type=StepType.ACTION,
                description="Vision decide mode",
                action_type="vision_decide",
                params={"goal": goal},
            )]
        
        from app.infrastructure.llm.base import GenerationConfig
        
        # Build context string
        context_str = ""
        if context:
            if context.get("active_window"):
                context_str += f"Active Window: {context['active_window']}\n"
            if context.get("visible_text"):
                context_str += f"Visible: {', '.join(context['visible_text'][:10])}\n"
        
        prompt = f"""Create a step-by-step plan to achieve this goal on Windows:
GOAL: {goal}
{context_str}

Available actions:
- hotkey: Press keys (e.g., "ctrl+s", "win", "enter")
- type: Type text
- click: Click on element
- wait: Wait seconds
- scroll: Scroll up/down

Respond with JSON array of steps:
[
  {{"action": "hotkey", "keys": ["win"], "description": "Open Start"}},
  {{"action": "type", "text": "app name", "description": "Search app"}},
  {{"action": "hotkey", "keys": ["enter"], "description": "Launch"}}
]

JSON only:"""

        try:
            result = await self._llm.generate(
                prompt,
                GenerationConfig(max_tokens=500, temperature=0.3),
            )
            
            return self._parse_llm_plan(result.text, goal)
            
        except Exception as e:
            logger.error("llm_plan_generation_failed", error=str(e))
            raise
    
    def _parse_llm_plan(self, response: str, goal: str) -> list[PlanStep]:
        """Parse LLM response into plan steps with robust parsing."""
        import json
        
        # Try multiple JSON extraction patterns
        patterns = [
            r'\[[\s\S]*\]',  # Array
            r'\{[\s\S]*\}',  # Single object
        ]
        
        for pattern in patterns:
            match = re.search(pattern, response)
            if match:
                try:
                    data = json.loads(match.group())
                    
                    # Handle single object
                    if isinstance(data, dict):
                        data = [data]
                    
                    steps = []
                    for item in data:
                        # Validate before adding
                        is_valid, _ = ActionValidator.validate(item)
                        if is_valid:
                            action = ActionValidator.sanitize(item)
                            steps.append(PlanStep(
                                id=self._next_step_id(),
                                type=StepType.ACTION,
                                description=item.get("description", action["action"]),
                                action_type=action["action"],
                                params={k: v for k, v in action.items() if k != "action"},
                            ))
                    
                    if steps:
                        return steps
                        
                except json.JSONDecodeError:
                    continue
        
        # Fallback
        logger.warning("llm_parse_failed_using_vision", response=response[:100])
        return [PlanStep(
            id=self._next_step_id(),
            type=StepType.ACTION,
            description="Vision decide (parse failed)",
            action_type="vision_decide",
            params={"goal": goal},
        )]

    async def replan(
        self,
        plan: Plan,
        error: str,
        step_index: int,
    ) -> Plan:
        """Smart replanning with error classification."""
        error_type = self._classify_error(error)
        
        # Build context from successful steps
        successful_steps = [
            s.description for s in plan.steps[:step_index] 
            if s.status == PlanStatus.COMPLETED
        ]
        failed_step = plan.steps[step_index] if step_index < len(plan.steps) else None
        
        # Create modified goal based on error type
        if error_type == ErrorType.ELEMENT_NOT_FOUND:
            new_goal = f"Find alternative approach to: {plan.goal}"
            strategy = "Use visual search or different UI path"
        elif error_type == ErrorType.TIMEOUT:
            new_goal = f"Slower, more careful approach to: {plan.goal}"
            strategy = "Add more wait steps between actions"
        elif error_type == ErrorType.PERMISSION_DENIED:
            new_goal = f"Try alternative method for: {plan.goal}"
            strategy = "Avoid restricted operations"
        elif error_type == ErrorType.RATE_LIMIT:
            new_goal = plan.goal  # Same goal, just slower
            strategy = "Add delays between API calls"
        else:
            new_goal = f"Retry with different approach: {plan.goal}"
            strategy = "Try alternative sequence"
        
        logger.info("smart_replanning", 
                   error_type=error_type, 
                   successful_steps=len(successful_steps),
                   strategy=strategy)
        
        context = {
            "previous_attempt": {
                "successful_steps": successful_steps,
                "failed_at": failed_step.description if failed_step else "unknown",
                "error": error,
                "error_type": error_type,
            },
            "strategy": strategy,
        }
        
        return await self.create_plan(new_goal, context)

    def get_next_step(self, plan: Plan) -> PlanStep | None:
        """Get the next executable step."""
        for step in plan.steps:
            if step.status == PlanStatus.PENDING:
                # Check dependencies
                deps_met = all(
                    self._get_step_by_id(plan, dep_id).status == PlanStatus.COMPLETED
                    for dep_id in step.dependencies
                    if self._get_step_by_id(plan, dep_id)
                )
                if deps_met:
                    return step
        return None
    
    def _get_step_by_id(self, plan: Plan, step_id: str) -> PlanStep | None:
        """Find step by ID."""
        for step in plan.steps:
            if step.id == step_id:
                return step
        return None
    
    def mark_step_complete(self, step: PlanStep, result: Any = None) -> None:
        """Mark a step as completed."""
        step.status = PlanStatus.COMPLETED
        step.result = result
    
    def mark_step_failed(self, step: PlanStep, error: str) -> None:
        """Mark a step as failed."""
        step.status = PlanStatus.FAILED
        step.error = error
        logger.warning("step_failed", step_id=step.id, error=error[:100])
    
    def inject_steps(self, plan: Plan, new_steps: list[PlanStep], after_step_id: str) -> None:
        """Inject new steps into an existing plan."""
        insert_index = 0
        for i, step in enumerate(plan.steps):
            if step.id == after_step_id:
                insert_index = i + 1
                break
        
        for j, new_step in enumerate(new_steps):
            plan.steps.insert(insert_index + j, new_step)
        
        logger.info("steps_injected", count=len(new_steps), after=after_step_id)
    
    async def plan_dynamic(self, remaining_goal: str, context: dict | None = None) -> list[PlanStep]:
        """Generate steps dynamically for a part of the goal."""
        return await self._llm_plan_with_retry(remaining_goal, context)
