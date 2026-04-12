"""
StateEngine — Central GraphState Management
===========================================
Defines the state structure and provides methods for state transitions.
"""

import uuid
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field

class GraphState(BaseModel):
    """
    State object for the autonomous agent system.
    Maintains the lifecycle and intermediate results of a request.
    """
    session_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_input: str
    intent: Dict[str, Any] = Field(default_factory=dict)
    plan: List[Dict[str, Any]] = Field(default_factory=list)
    tool_results: List[Dict[str, Any]] = Field(default_factory=list)
    memory_context: Dict[str, Any] = Field(default_factory=dict)
    current_step: str = "init"
    errors: List[str] = Field(default_factory=list)
    final_output: Optional[Dict[str, Any]] = None

    def update(self, **kwargs):
        """Updates the state with new values."""
        for key, value in kwargs.items():
            if hasattr(self, key):
                setattr(self, key, value)
        return self

    def add_error(self, error: str):
        """Adds an error message to the state."""
        self.errors.append(error)
        return self

    def to_dict(self) -> Dict[str, Any]:
        """Converts the state to a dictionary."""
        return self.model_dump()
