"""
IntentAgent — Upgraded Intent Parser with Memory Integration
============================================================
Autonomous agent that classifies intent and detects ambiguity.
"""

import json
import re
from typing import Dict, Any, List, Optional
from core.ollama_client import OllamaClient
from core.orchestration.state_engine import GraphState

class IntentAgent:
    """
    Analyzes user intent and context, producing structured JSON for the planner.
    """

    def __init__(self, ollama_client: OllamaClient):
        self.ollama_client = ollama_client
        self.agent_name = "conversational" # Qwen2.5-14B for reasoning

    def run(self, state: GraphState) -> Dict[str, Any]:
        """
        Processes the current state to determine user intent.
        """
        user_input = state.user_input
        memory_context = state.memory_context

        system_prompt = (
            "You are an expert Autonomous Intent Agent.\n"
            "Your goal is to parse user input into a precise JSON intent contract.\n\n"
            "State Context (Memory):\n"
            f"{json.dumps(memory_context, indent=2)}\n\n"
            "Output Schema (STRICT JSON ONLY):\n"
            "{\n"
            "  \"goal\": \"refined_objective\",\n"
            "  \"intent\": \"short_description\",\n"
            "  \"task_type\": \"coding | research | automation | general\",\n"
            "  \"priority\": \"low | medium | high\",\n"
            "  \"estimated_complexity\": \"simple | moderate | complex\",\n"
            "  \"confidence\": 0.0 to 1.0,\n"
            "  \"missing_info\": [\"string\"],\n"
            "  \"requires_clarification\": boolean\n"
            "}\n\n"
            "Rules:\n"
            "1. NO explanation text. ONLY JSON.\n"
            "2. Use provided memory to resolve pronouns or missing context.\n"
            "3. If crucial data is missing, set requires_clarification: true."
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"User Input: {user_input}"}
        ]

        response = self.ollama_client.chat_for_agent(
            agent_name=self.agent_name,
            messages=messages,
            options={"temperature": 0.1, "format": "json"}
        )

        try:
            intent_data = json.loads(self._extract_json(response))
            state.update(intent=intent_data, current_step="intent_parsed")
            return intent_data
        except Exception as e:
            state.add_error(f"IntentAgent parsing error: {str(e)}")
            return {"error": str(e)}

    def _extract_json(self, text: str) -> str:
        json_match = re.search(r'\{.*\}', text, re.DOTALL)
        return json_match.group(0) if json_match else text
