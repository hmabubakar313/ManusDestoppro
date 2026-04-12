"""
PlannerAgent — DAG-based Execution Planning
==========================================
Breaks goals into multi-step execution graphs with dependency resolution.
"""

import json
import re
from typing import Dict, Any, List, Optional
from core.ollama_client import OllamaClient
from core.orchestration.state_engine import GraphState

class PlannerAgent:
    """
    Generates a Directed Acyclic Graph (DAG) for the autonomous execution engine.
    """

    def __init__(self, ollama_client: OllamaClient):
        self.ollama_client = ollama_client
        self.agent_name = "planner" # Qwen3-4B or selected model

    def run(self, state: GraphState) -> Dict[str, Any]:
        """
        Processes the intent to create an execution plan (DAG).
        """
        intent = state.intent
        goal = intent.get("goal", state.user_input)
        task_type = intent.get("task_type", "general")
        complexity = intent.get("estimated_complexity", "moderate")

        system_prompt = (
            "You are an expert Autonomous Execution Planner.\n"
            "Your goal is to break down a complex objective into a Directed Acyclic Graph (DAG) of steps.\n\n"
            "Objective:\n"
            f"Goal: {goal}\n"
            f"Task Type: {task_type}\n"
            f"Complexity: {complexity}\n\n"
            "Output Schema (STRICT JSON ONLY):\n"
            "{\n"
            "  \"nodes\": [\n"
            "    {\n"
            "      \"id\": \"step_1\",\n"
            "      \"task\": \"short task description\",\n"
            "      \"agent\": \"tool | llm | memory\",\n"
            "      \"depends_on\": [],\n"
            "      \"tool_name\": \"optional_name\",\n"
            "      \"input_data\": {}\n"
            "    }\n"
            "  ]\n"
            "}\n\n"
            "Rules:\n"
            "1. NO explanation text. ONLY JSON.\n"
            "2. Steps must be clear and actionable.\n"
            "3. Nodes can run in parallel if they have no dependencies.\n"
            "4. Assign the correct 'agent' type (tool, llm, or memory)."
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Create a DAG for the goal: {goal}"}
        ]

        response = self.ollama_client.chat_for_agent(
            agent_name=self.agent_name,
            messages=messages,
            options={"temperature": 0.2, "format": "json"}
        )

        try:
            plan_data = json.loads(self._extract_json(response))
            state.update(plan=plan_data.get("nodes", []), current_step="planned")
            return plan_data
        except Exception as e:
            state.add_error(f"PlannerAgent error: {str(e)}")
            return {"error": str(e)}

    def _extract_json(self, text: str) -> str:
        json_match = re.search(r'\{.*\}', text, re.DOTALL)
        return json_match.group(0) if json_match else text
