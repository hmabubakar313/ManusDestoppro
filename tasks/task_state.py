from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from enum import Enum

class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"

class TaskStatus(str, Enum):
    CREATED = "created"
    PLANNING = "planning"
    EXECUTING = "executing"
    REFLECTING = "reflecting"
    COMPLETED = "completed"
    FAILED = "failed"

class TaskStep(BaseModel):
    id: int
    description: str
    tool: str
    tool_args: Dict[str, Any] = Field(default_factory=dict)
    expected_result: str
    status: StepStatus = StepStatus.PENDING
    result: Optional[Any] = None
    error: Optional[str] = None

class TaskState(BaseModel):
    goal: str
    steps: List[TaskStep] = Field(default_factory=list)
    current_step_index: int = 0
    status: TaskStatus = TaskStatus.CREATED
    history: List[Dict[str, Any]] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    def get_current_step(self) -> Optional[TaskStep]:
        if 0 <= self.current_step_index < len(self.steps):
            return self.steps[self.current_step_index]
        return None

    def update_step(self, step_id: int, **kwargs):
        for step in self.steps:
            if step.id == step_id:
                for key, value in kwargs.items():
                    setattr(step, key, value)
                break

    def add_history(self, action: str, details: Any):
        self.history.append({
            "action": action,
            "details": details,
            "step_index": self.current_step_index
        })
