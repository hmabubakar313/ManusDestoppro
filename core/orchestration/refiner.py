"""
ResponseRefiner — Etapa final de la pipeline de orquestación
============================================================
Pule el output de ejecución para ofrecer una respuesta de calidad humana.
"""

import json
from typing import Dict, Any
from core.ollama_client import OllamaClient

class ResponseRefiner:
    """
    Mejora la legibilidad y el tono de la respuesta final del agente.
    """

    def __init__(self, ollama_client: OllamaClient):
        self.ollama_client = ollama_client
        self.agent_name = "conversational" # Qwen2.5-14B para refinamiento de alta calidad

    def refine(self, raw_response: str, tone: str = "professional") -> Dict[str, Any]:
        """
        Toma el output de ejecución y lo convierte en una respuesta de calidad final.
        """
        system_prompt = (
            "Eres un Refinador de Respuestas de IA experto.\n"
            "Tu objetivo es convertir el output técnico o intermedio en una respuesta limpia y pulida para el usuario final.\n\n"
            "Esquema de salida requerido:\n"
            "{\n"
            "  \"final_response\": \"respuesta pulida y legible\",\n"
            "  \"tone\": \"professional | friendly | technical\",\n"
            "  \"confidence\": 0.0 a 1.0\n"
            "}\n"
            "Reglas críticas:\n"
            "1. NO cambies el significado de la respuesta.\n"
            "2. Elimina el ruido del sistema y logs técnicos.\n"
            "3. Mejora la legibilidad (formato, tono, gramática).\n"
            "4. Produce una respuesta de calidad humana final.\n"
            "5. NO incluyas texto fuera del objeto JSON."
        )

        user_prompt = f"Output de ejecución: {raw_response}\nTono deseado: {tone}\n\nGenerar JSON de respuesta final:"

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
                "final_response": raw_response,
                "tone": tone,
                "confidence": 1.0
            }

    def _extract_json(self, text: str) -> str:
        import re
        json_match = re.search(r'\{.*\}', text, re.DOTALL)
        return json_match.group(0) if json_match else text
