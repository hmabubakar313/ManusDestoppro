"""
IntentParser — Primera etapa de la pipeline de orquestación
===========================================================
Convierte la entrada cruda del usuario en un contrato JSON estricto.
"""

import json
import re
from typing import Dict, Any, List
from core.ollama_client import OllamaClient

class IntentParser:
    """
    Analiza la intención del usuario y extrae metadatos estructurados.
    """

    def __init__(self, ollama_client: OllamaClient):
        self.ollama_client = ollama_client
        self.agent_name = "conversational" # Reutilizamos el modelo de 14B para alta precisión

    def parse(self, raw_input: str) -> Dict[str, Any]:
        """
        Analiza el input y devuelve el contrato JSON definido.
        """
        system_prompt = (
            "Eres un Analista de Intenciones experto. Tu objetivo es convertir el mensaje del usuario en un JSON estricto.\n\n"
            "Esquema de salida requerido:\n"
            "{\n"
            "  \"goal\": \"objetivo final refinado\",\n"
            "  \"intent\": \"descripción breve de la intención\",\n"
            "  \"task_type\": \"coding | research | automation | general\",\n"
            "  \"priority\": \"low | medium | high\",\n"
            "  \"estimated_complexity\": \"simple | moderate | complex\",\n"
            "  \"confidence\": 0.0 a 1.0,\n"
            "  \"missing_info\": [\"lista de información faltante si existe\"],\n"
            "  \"requires_clarification\": true | false\n"
            "}\n\n"
            "Reglas críticas:\n"
            "1. NO incluyas texto explicativo, solo el objeto JSON.\n"
            "2. Infiere la intención de forma inteligente.\n"
            "3. Clasifica el task_type correctamente.\n"
            "4. Estima la complejidad de forma realista.\n"
            "5. Si faltan datos críticos para ejecutar, agrégalos a missing_info y marca requires_clarification como true."
        )

        user_prompt = f"Mensaje del usuario: {raw_input}\n\nGenerar JSON de intención:"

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
            return json.loads(self._extract_json(response))
        except Exception:
            # Fallback seguro en caso de error de parseo
            return {
                "goal": raw_input,
                "intent": "unknown",
                "task_type": "general",
                "priority": "medium",
                "estimated_complexity": "moderate",
                "confidence": 0.5,
                "missing_info": [],
                "requires_clarification": False
            }

    def _extract_json(self, text: str) -> str:
        json_match = re.search(r'\{.*\}', text, re.DOTALL)
        return json_match.group(0) if json_match else text
