"""
MemorySubsystem — Autonomous Memory Engine
==========================================
Short-term session context and long-term history persistence.
"""

import json
from typing import Dict, Any, List, Optional
from core.orchestration.state_engine import GraphState

class MemorySubsystem:
    """
    Manages session and persistent memory for the autonomous agents.
    """

    def __init__(self, persistence_path: str = "data/memory/"):
        self.persistence_path = persistence_path
        self.session_memory: Dict[str, Dict[str, Any]] = {}

    def write_memory(self, session_id: str, key: str, value: Any):
        """Writes data to short-term session memory."""
        if session_id not in self.session_memory:
            self.session_memory[session_id] = {}
        self.session_memory[session_id][key] = value

    def read_memory(self, session_id: str, key: str = None) -> Optional[Any]:
        """Reads data from short-term session memory."""
        if session_id not in self.session_memory:
            return None
        if key:
            return self.session_memory[session_id].get(key)
        return self.session_memory[session_id]

    def update_memory_context(self, state: GraphState):
        """
        Syncs short-term memory from the current state.
        Useful for providing context to agents in subsequent turns.
        """
        # Populate memory_context with recent intent, plan, or results
        # To avoid bloat, we can limit the depth or scope
        context = {
            "last_intent": state.intent,
            "last_plan_size": len(state.plan),
            "tool_summary": [res.get("node_id") for res in state.tool_results if res.get("success")],
            "has_errors": len(state.errors) > 0
        }
        state.update(memory_context=context)
        # Store in session memory for persistence across messages
        self.write_memory(state.session_id, "last_context", context)

    def persist_memory(self, session_id: str):
        """Saves session memory to disk for long-term persistence."""
        # Implementation for disk/db storage
        pass
