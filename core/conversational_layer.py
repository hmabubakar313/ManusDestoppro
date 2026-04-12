"""
ConversationalLayer — Enhanced Instruction Refinement Layer
=========================================================
Converts raw user messages into structured JSON prompts.
Includes detection of priority, task type, and complexity.
"""

import json
import re
from typing import Dict, Any, Optional
from core.ollama_client import OllamaClient

class ConversationalLayer:
    """
    Refines user instructions into a structured JSON format for dynamic routing and planning.
    """

    def __init__(self, ollama_client: OllamaClient):
        self.ollama_client = ollama_client
        self.agent_name = "conversational"

    def process(self, raw_message: str) -> Dict[str, Any]:
        """
        Processes the user message and returns a structured JSON dictionary.
        """
        system_prompt = (
            "You are an expert AI Prompt Engineer and System Architect.\n"
            "Your task is to analyze a user message and convert it into a structured JSON instruction.\n\n"
            "Analyze the message for:\n"
            "1. goal: A clear, technical objective.\n"
            "2. context: Inferred or provided background information.\n"
            "3. constraints: Limitations, assumptions, or specific requirements.\n"
            "4. priority: 'low', 'medium', or 'high'.\n"
            "5. task_type: 'coding', 'research', 'automation', or 'general'.\n"
            "6. complexity: 'simple', 'moderate', or 'complex'.\n"
            "7. steps_hint: High-level technical hints for execution.\n\n"
            "Return ONLY a valid JSON object with the following keys:\n"
            "{\n"
            "  \"goal\": \"string\",\n"
            "  \"context\": \"string\",\n"
            "  \"constraints\": [\"string\"],\n"
            "  \"priority\": \"string\",\n"
            "  \"task_type\": \"string\",\n"
            "  \"complexity\": \"string\",\n"
            "  \"steps_hint\": [\"string\"]\n"
            "}\n"
            "Ensure the JSON is valid and strictly follows the schema."
        )

        user_prompt = f"User message: {raw_message}\n\nGenerate structured JSON:"

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]

        response = self.ollama_client.chat_for_agent(
            agent_name=self.agent_name,
            messages=messages,
            options={"temperature": 0.1, "format": "json"}
        )

        try:
            # Attempt to parse JSON response
            structured_data = json.loads(self._extract_json(response))
            return structured_data
        except Exception as e:
            # Fallback if JSON parsing fails
            return {
                "goal": raw_message,
                "context": "Failed to parse structured refinement.",
                "constraints": [],
                "priority": "medium",
                "task_type": "general",
                "complexity": "moderate",
                "steps_hint": []
            }

    def _extract_json(self, text: str) -> str:
        """Extracts JSON content from a string that might contain markdown blocks."""
        json_match = re.search(r'\{.*\}', text, re.DOTALL)
        if json_match:
            return json_match.group(0)
        return text
