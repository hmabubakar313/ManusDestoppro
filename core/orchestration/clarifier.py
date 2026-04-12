"""
ConditionalClarifier — Etapa de clarificación interactiva
==========================================================
Se activa solo cuando faltan datos críticos o la confianza es baja.
"""

import json
from typing import Dict, Any
from core.ollama_client import OllamaClient

class ConditionalClarifier:
    """
    Genera preguntas inteligentes para aclarar la intención del usuario.
    """

    def __init__(self, ollama_client: OllamaClient):
        self.ollama_client = ollama_client
        self.agent_name = "conversational" # Qwen2.5-14B para mejores preguntas

    def clarify(self, intent_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Genera una pregunta de clarificación basada en la información faltante.
        """
        missing_info = intent_data.get("missing_info", [])
        goal = intent_data.get("goal", "")

        system_prompt = (
            "Eres un Clarificador de Intenciones de IA.\n"
            "Tu objetivo es pedir aclaraciones breves y útiles al usuario.\n\n"
            "Esquema de salida requerido:\n"
            "{\n"
            "  \"need_clarification\": true,\n"
            "  \"question\": \"pregunta clara para el usuario\",\n"
            "  \"context\": \"por qué se necesita esta información\"\n"
            "}\n"
            "Reglas críticas:\n"
            "1. NO incluyas texto explicativo, solo el objeto JSON.\n"
            "2. Sé profesional y directo.\n"
            "3. Explica brevemente el contexto de la pregunta."
        )

        user_prompt = (
            f"El usuario quiere: {goal}\n"
            f"Información faltante detectada: {', '.join(missing_info)}\n\n"
            "Generar JSON de clarificación:"
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]

        response = self.ollama_client.chat_for_agent(
            agent_name=self.agent_name,
            messages=messages,
            options={"temperature": 0.3, "format": "json"}
        )

        try:
            return json.loads(self._extract_json(response))
        except Exception:
            return {
                "need_clarification": True,
                "question": f"¿Podrías darme más detalles sobre {', '.join(missing_info)}?",
                "context": "Faltan detalles necesarios para proceder."
            }

    def _extract_json(self, text: str) -> str:
        import re
        json_match = re.search(r'\{.*\}', text, re.DOTALL)
        return json_match.group(0) if json_match else text
