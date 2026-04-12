"""
ReflectiveRefinerAgent — Upgraded Response Polisher
===================================================
Autonomous agent that evaluates execution quality and triggers re-planning.
"""

import json
import re
from typing import Dict, Any, List, Optional
from core.ollama_client import OllamaClient
from core.orchestration.state_engine import GraphState

class ReflectiveRefinerAgent:
    """
    Analyzes execution results and produces a high-quality, reflective response.
    """

    def __init__(self, ollama_client: OllamaClient):
        self.ollama_client = ollama_client
        self.agent_name = "critic" # Gemma-3-4B or selected model

    def run(self, state: GraphState) -> Dict[str, Any]:
        """
        Processes execution results and context into a final user-grade response.
        """
        user_input = state.user_input
        intent = state.intent
        plan = state.plan
        tool_results = state.tool_results
        errors = state.errors

        system_prompt = (
            "You are an expert Reflective Response Agent.\n"
            "Your goal is to evaluate execution results and produce a clean, human-quality response.\n\n"
            "Input Summary:\n"
            f"User Input: {user_input}\n"
            f"Goal: {intent.get('goal')}\n"
            f"Plan steps: {len(plan)}\n"
            f"Tool Results: {json.dumps(tool_results, indent=2)}\n"
            f"Errors Encountered: {json.dumps(errors, indent=2)}\n\n"
            "Output Schema (STRICT JSON ONLY):\n"
            "{\n"
            "  \"final_response\": \"human readable final answer\",\n"
            "  \"confidence\": 0.0 to 1.0,\n"
            "  \"needs_replanning\": boolean,\n"
            "  \"tone\": \"professional | friendly | technical\"\n"
            "}\n\n"
            "Rules:\n"
            "1. NO explanation text. ONLY JSON.\n"
            "2. If results are incomplete or crucial errors occur, set needs_replanning: true.\n"
            "3. Clean technical noise or system logs from the final response."
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Finalize this request: {user_input}"}
        ]

        response = self.ollama_client.chat_for_agent(
            agent_name=self.agent_name,
            messages=messages,
            options={"temperature": 0.3, "format": "json"}
        )

        try:
            refined_data = json.loads(self._extract_json(response))
            state.update(final_output=refined_data, current_step="refined")
            return refined_data
        except Exception as e:
            state.add_error(f"RefinerAgent error: {str(e)}")
            return {"error": str(e)}

    def _extract_json(self, text: str) -> str:
        json_match = re.search(r'\{.*\}', text, re.DOTALL)
        return json_match.group(0) if json_match else text
