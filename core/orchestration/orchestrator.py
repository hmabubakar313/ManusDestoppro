"""
Orchestrator — Controlador central de la pipeline
=================================================
Toma el JSON de intención y decide la ruta de ejecución dinámica.
"""

import json
from typing import Dict, Any, List

class Orchestrator:
    """
    Cerebro del sistema que decide el camino de ejecución basado en la intención.
    """

    def __init__(self):
        self.threshold_confidence = 0.7

    def orchestrate(self, intent_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Analiza el JSON de intención y genera el plan de ejecución.
        """
        # Reglas de orquestación lógica
        missing_info = intent_data.get("missing_info", [])
        confidence = intent_data.get("confidence", 1.0)
        complexity = intent_data.get("estimated_complexity", "moderate")
        requires_clarification = intent_data.get("requires_clarification", False)

        # Decidir ruta dinámica
        route = "planner"  # Ruta por defecto
        
        if requires_clarification or len(missing_info) > 0 or confidence < self.threshold_confidence:
            route = "clarifier"
        elif complexity == "simple" and intent_data.get("task_type") == "general":
            route = "direct_response"

        # Construir el plan de ejecución dinámico
        plan = self._build_plan(route, intent_data)

        return {
            "route": route,
            "plan": plan
        }

    def _build_plan(self, route: str, intent_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Construye los pasos del plan según la ruta seleccionada.
        """
        if route == "clarifier":
            return [{
                "step": 1,
                "module": "clarifier",
                "action": "ask_user",
                "input": {"missing_info": intent_data.get("missing_info", [])}
            }]
        
        if route == "direct_response":
            return [{
                "step": 1,
                "module": "llm",
                "action": "generate_answer",
                "input": {"goal": intent_data.get("goal")}
            }]

        # Ruta estándar de Planner
        return [
            {
                "step": 1,
                "module": "planner",
                "action": "create_steps",
                "input": {
                    "goal": intent_data.get("goal"),
                    "task_type": intent_data.get("task_type"),
                    "complexity": intent_data.get("estimated_complexity")
                }
            },
            {
                "step": 2,
                "module": "executor",
                "action": "run_steps",
                "input": {}
            },
            {
                "step": 3,
                "module": "refiner",
                "action": "polish_response",
                "input": {}
            }
        ]
