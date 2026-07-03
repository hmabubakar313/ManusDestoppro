"""
CorrectionEngine — Motor de Autocorrección con Critic (Gemma-3-4B)
==================================================================
Detecta errores, analiza logs, identifica causas raíz y genera correcciones
usando el agente Critic (Gemma-3-4B-IT) del MultiAgentSystem.

Integrado con PersistentStateManager para:
  - Registrar errores en error_logs.
  - Almacenar soluciones exitosas en memoria semántica.
  - Persistir análisis en la memoria dedicada del agente 'critic'.
"""

import json
import traceback
from typing import Dict, Any, Optional

from memory.state_manager import PersistentStateManager
from core.ollama_client import OllamaClient


# Prompt de sistema del Critic para análisis de errores
_CRITIC_SYSTEM_PROMPT = """You are an expert AI Critic and Debugger.
Your task is to analyze a failed execution step, identify the root cause of the error,
and generate a concrete code fix.

Rules:
- Be precise and technical.
- If you can generate a fix, include it as valid Python code.
- Always respond with a valid JSON object in this exact format:
{
  "root_cause": "Brief description of the root cause",
  "fix_available": true|false,
  "suggested_fix": "Complete corrected Python code (or null if no fix)",
  "explanation": "Step-by-step explanation of the fix",
  "confidence": 0.0-1.0
}
Do NOT include any text outside the JSON object."""


class CorrectionEngine:
    """
    Motor de autocorrección que usa el agente Critic (Gemma-3-4B) para:
    1. Detectar y registrar errores.
    2. Recuperar lecciones pasadas de memoria semántica.
    3. Invocar al Critic para análisis de causa raíz y generación de fix.
    4. Almacenar soluciones exitosas para aprendizaje continuo.
    """

    def __init__(
        self,
        state_manager: PersistentStateManager,
        ollama_client: Optional[OllamaClient] = None,
    ):
        self.state_manager = state_manager
        self.ollama_client = ollama_client

    # ------------------------------------------------------------------
    # Método principal
    # ------------------------------------------------------------------

    async def analyze_and_correct(
        self,
        goal: str,
        failed_step: Dict[str, Any],
        error_message: str,
        stack_trace: str,
    ) -> Optional[str]:
        """
        Analiza un paso fallido e intenta generar una corrección usando el Critic.

        Args:
            goal: El objetivo general de la tarea.
            failed_step: Diccionario con la descripción y args del paso fallido.
            error_message: Mensaje de error capturado.
            stack_trace: Stack trace completo del error.

        Returns:
            Código Python corregido como string, o None si no se puede generar.
        """
        print(f"CorrectionEngine: Analizando fallo en objetivo: {goal[:60]}...")

        # 1. Registrar el error en la base de datos
        context = {
            "goal": goal,
            "failed_step": failed_step,
            "error_message": error_message,
        }
        self.state_manager.log_error(
            error_type="step_execution_failure",
            message=error_message,
            stack_trace=stack_trace,
            context=context,
        )

        # 2. Recuperar lecciones pasadas de memoria semántica
        query = (
            f"Error in step: {failed_step.get('description', '')}. "
            f"Error: {error_message}"
        )
        try:
            relevant_lessons = self.state_manager.retrieve_relevant_context(query)
        except Exception:
            relevant_lessons = ""

        # 3. Análisis rápido de causa raíz (heurístico)
        heuristic_cause = self._heuristic_root_cause(error_message)
        print(f"CorrectionEngine: Causa raíz heurística: {heuristic_cause}")

        # 4. Invocar al Critic (Gemma-3-4B) si está disponible
        suggested_fix = None
        critic_analysis = None

        if self.ollama_client:
            critic_analysis = self._invoke_critic(
                goal=goal,
                failed_step=failed_step,
                error_message=error_message,
                stack_trace=stack_trace,
                heuristic_cause=heuristic_cause,
                relevant_lessons=relevant_lessons,
            )
            if critic_analysis and critic_analysis.get("fix_available"):
                suggested_fix = critic_analysis.get("suggested_fix")
                print(
                    f"CorrectionEngine: Fix generado por Critic "
                    f"(confianza: {critic_analysis.get('confidence', 0):.2f})"
                )
        else:
            # Fallback heurístico cuando el Critic no está disponible
            suggested_fix = self._heuristic_fix(error_message, failed_step)
            if suggested_fix:
                print("CorrectionEngine: Fix heurístico aplicado (Critic no disponible).")

        # 5. Persistir análisis en memoria del agente 'critic'
        self.state_manager.save_agent_memory(
            agent_name="critic",
            key=f"correction_{hash(error_message) % 100000}",
            value={
                "goal": goal[:200],
                "error": error_message[:300],
                "heuristic_cause": heuristic_cause,
                "critic_analysis": critic_analysis,
                "fix_generated": suggested_fix is not None,
            },
        )

        # 6. Almacenar en memoria semántica para aprendizaje futuro
        try:
            self.state_manager.semantic_memory.store_experience(
                goal=f"Correct error in: {goal}",
                strategy="CorrectionEngine + Critic (Gemma-3-4B)",
                outcome=(
                    f"Root cause: {heuristic_cause}. "
                    f"Fix: {'generated' if suggested_fix else 'not available'}"
                ),
                success=suggested_fix is not None,
                code=suggested_fix,
            )
        except Exception as exc:
            print(f"CorrectionEngine: Warning — could not store in semantic memory: {exc}")

        return suggested_fix

    # ------------------------------------------------------------------
    # Invocación del Critic (Gemma-3-4B)
    # ------------------------------------------------------------------

    def _invoke_critic(
        self,
        goal: str,
        failed_step: Dict[str, Any],
        error_message: str,
        stack_trace: str,
        heuristic_cause: str,
        relevant_lessons: str,
    ) -> Optional[Dict[str, Any]]:
        """Invoca al Critic para análisis profundo y generación de fix."""
        step_code = failed_step.get("tool_args", {}).get("code", "N/A")
        step_desc = failed_step.get("description", "N/A")

        user_content = (
            f"Goal: {goal}\n\n"
            f"Failed Step: {step_desc}\n\n"
            f"Code:\n```python\n{step_code}\n```\n\n"
            f"Error Message: {error_message}\n\n"
            f"Stack Trace:\n{stack_trace[:1000]}\n\n"
            f"Heuristic Root Cause: {heuristic_cause}\n\n"
            f"Relevant Past Lessons:\n{relevant_lessons[:500] if relevant_lessons else 'None'}\n\n"
            "Analyze this error and provide a fix."
        )

        messages = [
            {"role": "system", "content": _CRITIC_SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ]

        try:
            raw_response = self.ollama_client.chat_for_agent(
                agent_name="critic",
                messages=messages,
                options={"temperature": 0.05, "num_predict": 2048},
            )

            # Extraer JSON de la respuesta
            json_start = raw_response.find("{")
            json_end = raw_response.rfind("}") + 1
            if json_start != -1 and json_end > json_start:
                analysis = json.loads(raw_response[json_start:json_end])
                return analysis
            else:
                print(f"CorrectionEngine: Critic no devolvió JSON válido.")
                return None

        except Exception as exc:
            print(f"CorrectionEngine: Error invocando al Critic: {exc}")
            return None

    # ------------------------------------------------------------------
    # Heurísticas de fallback
    # ------------------------------------------------------------------

    @staticmethod
    def _heuristic_root_cause(error_message: str) -> str:
        """Identifica la causa raíz mediante heurísticas simples."""
        checks = [
            ("Permission denied",       "Problema de permisos. Verificar acceso al recurso."),
            ("ModuleNotFoundError",      "Dependencia faltante. Instalar el paquete requerido."),
            ("SyntaxError",             "Error de sintaxis en el código generado."),
            ("NameError",               "Variable o función no definida."),
            ("TypeError",               "Tipo de dato incorrecto en la operación."),
            ("AttributeError",          "Atributo no encontrado en el objeto."),
            ("FileNotFoundError",       "Archivo o directorio no encontrado."),
            ("ConnectionError",         "Error de conexión de red."),
            ("TimeoutError",            "Tiempo de espera agotado."),
            ("JSONDecodeError",         "Error al parsear JSON."),
            ("KeyError",                "Clave no encontrada en el diccionario."),
            ("IndexError",              "Índice fuera de rango."),
            ("ValueError",              "Valor inválido para la operación."),
            ("RecursionError",          "Recursión infinita detectada."),
            ("MemoryError",             "Memoria insuficiente."),
        ]
        for keyword, cause in checks:
            if keyword in error_message:
                return cause
        return "Causa raíz desconocida. Se requiere análisis del Critic."

    @staticmethod
    def _heuristic_fix(error_message: str, failed_step: Dict[str, Any]) -> Optional[str]:
        """Genera un fix heurístico básico para errores comunes."""
        code = failed_step.get("tool_args", {}).get("code", "")
        if not code:
            return None

        if "ModuleNotFoundError" in error_message:
            # Extraer nombre del módulo
            try:
                module = error_message.split("'")[1]
                return f"import subprocess\nsubprocess.run(['pip', 'install', '{module}'], check=True)\n\n{code}"
            except IndexError:
                return None

        if "SyntaxError" in error_message and "import json" not in code and "json" in error_message:
            return f"import json\n{code}"

        if "import" not in code and ("json" in error_message or "os" in error_message):
            imports = []
            if "json" in error_message:
                imports.append("import json")
            if "os" in error_message:
                imports.append("import os")
            return "\n".join(imports) + "\n\n" + code

        return None
