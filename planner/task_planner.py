"""
TaskPlanner — Planificador de Tareas con Integración Estratégica
================================================================
Descompone objetivos complejos en pasos accionables usando LLM local (Qwen3-4B).

Mejoras v5 (Iteración 5):
  - Integración directa con StrategyEngine para enriquecer pasos del plan.
  - El Planner ahora recomienda launch_app y file_operations cuando corresponde.
  - Sistema de prompts mejorado con instrucciones explícitas sobre herramientas locales.
  - Validación post-planificación: verifica que los pasos usen herramientas existentes.
  - Corrección automática de pasos con herramientas no registradas.
  - Soporte para StrategyEngine opcional (funciona sin él si no está disponible).
"""

import json
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

try:
    from core.ollama_client import OllamaClient
except ImportError:
    from core.ollama_client import OllamaClient

try:
    from tasks.task_state import TaskStep, TaskState, TaskStatus
except ImportError:
    from tasks.task_state import TaskStep, TaskState, TaskStatus

try:
    from tools.registry import ToolRegistry
except ImportError:
    from tools.registry import ToolRegistry


# ---------------------------------------------------------------------------
# Modelos de datos del plan
# ---------------------------------------------------------------------------

class PlannedStep(BaseModel):
    description: str = Field(
        description="Descripción clara de lo que este paso logrará."
    )
    tool: str = Field(
        description=(
            "Nombre de la herramienta a usar. "
            "Usa 'launch_app' para abrir aplicaciones, "
            "'file_operations' para operaciones de archivos, "
            "'browser' para automatización web, "
            "'http_request' para peticiones HTTP, "
            "'codeact' para ejecución de código Python dinámico."
        )
    )
    tool_args: Dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Argumentos para la herramienta. "
            "Para 'codeact': {'code': '...código python...'}, "
            "para 'file_operations': {'operation': 'write|read|delete|list|mkdir|exists', 'path': '...', 'content': '...'}, "
            "para 'launch_app': {'app_name': '...', 'args': []}."
        ),
    )
    expected_result: str = Field(
        description="Cómo debería verse el resultado exitoso de este paso."
    )


class Plan(BaseModel):
    steps: List[PlannedStep] = Field(
        description="Lista de pasos para lograr el objetivo."
    )
    strategy_reasoning: str = Field(
        description="Explicación de la estrategia elegida para el plan."
    )


# ---------------------------------------------------------------------------
# TaskPlanner
# ---------------------------------------------------------------------------

class TaskPlanner:
    """
    Planificador de tareas avanzado con integración estratégica.

    Características v5:
    - Integración con StrategyEngine para enriquecer pasos del plan.
    - Recomendación explícita de launch_app y file_operations.
    - Validación y corrección automática de herramientas en el plan.
    - Prompts mejorados con instrucciones sobre herramientas locales.
    - Soporte para replanificación completa con cambio de estrategia.
    """

    def __init__(
        self,
        registry: ToolRegistry,
        ollama_client: Optional[OllamaClient] = None,
        strategy_engine: Optional[Any] = None,
    ):
        self.registry = registry
        self.ollama_client = ollama_client or OllamaClient()
        self.strategy_engine = strategy_engine  # Opcional: StrategyEngine
        self.model = "qwen3:4b"

    def set_strategy_engine(self, strategy_engine: Any):
        """Inyecta el StrategyEngine después de la construcción."""
        self.strategy_engine = strategy_engine

    async def plan_task(
        self,
        goal: str,
        context: str = "",
        lessons: str = "",
        current_plan: Optional[List[TaskStep]] = None,
        reflection_feedback: Optional[str] = None,
        task_history: Optional[str] = None,
    ) -> TaskState:
        """
        Genera un plan estructurado para el objetivo dado.

        Proceso:
        1. Consultar StrategyEngine para obtener recomendación de herramienta.
        2. Generar plan con LLM, incluyendo la recomendación estratégica.
        3. Enriquecer pasos del plan con heurísticas del StrategyEngine.
        4. Validar que todas las herramientas del plan estén registradas.
        """
        print(
            f"Planner: Descomponiendo objetivo con {self.model}: "
            f"'{goal[:60]}...' (con conciencia de experiencia)"
        )

        available_tools = self.registry.get_all_tools()
        available_tool_names = {t.name for t in available_tools}

        # --- Paso 1: Consultar StrategyEngine ---
        strategy_hint = ""
        if self.strategy_engine:
            try:
                primary_tool, _ = self.strategy_engine.get_tool_recommendation(goal)
                if primary_tool:
                    strategy_hint = (
                        f"\n⚡ RECOMENDACIÓN ESTRATÉGICA: Para este objetivo, "
                        f"considera usar '{primary_tool}' como herramienta principal."
                    )
                    print(
                        f"Planner: StrategyEngine recomienda '{primary_tool}' "
                        "para este objetivo."
                    )
            except Exception as exc:
                print(f"Planner: Error consultando StrategyEngine: {exc}")

        # --- Paso 2: Construir prompts ---
        tools_info = self._build_tools_info(available_tools)
        system_prompt = self._build_system_prompt(tools_info, context, lessons, strategy_hint)
        user_message = self._build_user_message(
            goal, task_history, current_plan, reflection_feedback
        )

        # --- Paso 3: Generar plan con LLM ---
        try:
            response = self.ollama_client.generate(
                model=self.model,
                system_prompt=system_prompt,
                prompt=user_message,
                format="json",
            )
            data = json.loads(response)
            plan_output = Plan(**data)

            # --- Paso 4: Construir TaskSteps ---
            task_steps = []
            for i, step in enumerate(plan_output.steps):
                task_steps.append(
                    TaskStep(
                        id=i + 1,
                        description=step.description,
                        tool=step.tool,
                        tool_args=step.tool_args,
                        expected_result=step.expected_result,
                    )
                )

            # --- Paso 5: Enriquecer con StrategyEngine ---
            if self.strategy_engine:
                task_steps = self._enrich_steps_with_strategy(task_steps)

            # --- Paso 6: Validar herramientas ---
            task_steps = self._validate_and_fix_tools(task_steps, available_tool_names)

            print(
                f"Planner: Plan generado con {len(task_steps)} pasos. "
                f"Estrategia: {plan_output.strategy_reasoning[:80]}..."
            )

            return TaskState(
                goal=goal,
                steps=task_steps,
                status=TaskStatus.PLANNING,
                metadata={
                    "planner_model": self.model,
                    "strategy": "experience_aware_with_strategy_engine",
                    "reasoning": plan_output.strategy_reasoning,
                    "strategy_hint": strategy_hint.strip(),
                },
            )

        except Exception as exc:
            print(f"Planner: Error durante la planificación: {exc}")
            return TaskState(
                goal=goal,
                steps=[],
                status=TaskStatus.FAILED,
                metadata={"error": str(exc)},
            )

    async def replan(
        self,
        task_state: TaskState,
        reflection_feedback: str,
        lessons: str = "",
    ) -> TaskState:
        """
        Ajusta el plan basándose en el feedback del sistema de reflexión.
        Realiza una REGENERACIÓN COMPLETA del plan si es necesario.
        """
        print(
            f"Planner: Replanificando basado en feedback: "
            f"'{reflection_feedback[:80]}...'"
        )
        return await self.plan_task(
            goal=task_state.goal,
            context="",
            lessons=lessons,
            current_plan=task_state.steps,
            reflection_feedback=reflection_feedback,
            task_history=str(task_state.history),
        )

    # ------------------------------------------------------------------
    # Métodos auxiliares privados
    # ------------------------------------------------------------------

    def _build_tools_info(self, available_tools: List[Any]) -> str:
        """Construye la descripción de herramientas disponibles para el prompt."""
        lines = []
        for t in available_tools:
            lines.append(f"- {t.name}: {t.description}")
        # Siempre incluir codeact aunque no esté registrado
        if not any(t.name == "codeact" for t in available_tools):
            lines.append("- codeact: Herramienta principal para ejecución dinámica de código Python.")
        return "\n".join(lines)

    def _build_system_prompt(
        self,
        tools_info: str,
        context: str,
        lessons: str,
        strategy_hint: str,
    ) -> str:
        """Construye el system prompt del Planner con instrucciones mejoradas."""
        return (
            "Eres el Planificador Principal de un agente autónomo. "
            "Tu trabajo es descomponer un objetivo complejo en una secuencia de pasos accionables.\n\n"
            "HERRAMIENTAS DISPONIBLES:\n"
            f"{tools_info}\n\n"
            "REGLAS CRÍTICAS PARA SELECCIÓN DE HERRAMIENTAS:\n"
            "1. Para ABRIR/LANZAR/EJECUTAR una aplicación → usa 'launch_app' con "
            "{'app_name': 'nombre_app', 'args': []}.\n"
            "2. Para CREAR/LEER/ESCRIBIR/ELIMINAR/MOVER/LISTAR archivos → usa "
            "'file_operations' con {'operation': 'write|read|delete|list|mkdir|move|copy|exists', "
            "'path': 'ruta', 'content': 'contenido (solo para write/append)'}.\n"
            "3. Para NAVEGAR WEB/HACER CLIC/CAPTURA WEB → usa 'browser'.\n"
            "4. Para PETICIONES HTTP/DESCARGAR/API → usa 'http_request'.\n"
            "5. Para LÓGICA/CÁLCULOS/ALGORITMOS/PROCESAMIENTO → usa 'codeact' con "
            "{'code': '...código python...'}.\n"
            "6. NO uses 'codeact' para tareas que tienen una herramienta específica disponible.\n\n"
            "REGLAS DE PLANIFICACIÓN:\n"
            "- Integra las lecciones pasadas para evitar errores previos.\n"
            "- Si es un REPLAN, realiza una REGENERACIÓN COMPLETA del plan.\n"
            "- Cada paso debe ser atómico y verificable.\n"
            f"{strategy_hint}\n\n"
            f"Contexto de memoria:\n{context}\n\n"
            f"Lecciones de experiencias pasadas:\n{lessons}\n\n"
            "IMPORTANTE: Responde ÚNICAMENTE con un objeto JSON válido."
        )

    def _build_user_message(
        self,
        goal: str,
        task_history: Optional[str],
        current_plan: Optional[List[TaskStep]],
        reflection_feedback: Optional[str],
    ) -> str:
        """Construye el mensaje del usuario para el LLM."""
        msg = f"Objetivo: {goal}"

        if task_history:
            msg += f"\n\nHistorial de la tarea:\n{task_history}"

        if current_plan:
            msg += "\n\nPlan anterior:\n"
            for i, step in enumerate(current_plan):
                msg += (
                    f"- Paso {i+1}: {step.description} "
                    f"(Herramienta: {step.tool}, Estado: {step.status.value})\n"
                )

        if reflection_feedback:
            msg += (
                f"\n\nFeedback de reflexión: {reflection_feedback}\n"
                "Por favor, genera un PLAN REVISADO COMPLETO considerando el feedback. "
                "Si la estrategia anterior falló, CAMBIA DE ESTRATEGIA "
                "(usa una herramienta diferente o un enfoque de código diferente).\n"
            )
        else:
            msg += (
                "\n\nGenera un plan detallado. "
                "Usa la herramienta más específica disponible para cada paso.\n"
            )

        return msg

    def _enrich_steps_with_strategy(
        self, steps: List[TaskStep]
    ) -> List[TaskStep]:
        """
        Enriquece los pasos del plan con recomendaciones del StrategyEngine.
        Reemplaza 'codeact' genérico por herramientas más específicas cuando corresponde.
        """
        if not self.strategy_engine:
            return steps

        try:
            steps_as_dicts = [
                {
                    "description": s.description,
                    "tool": s.tool,
                    "tool_args": s.tool_args,
                }
                for s in steps
            ]
            enriched_dicts = self.strategy_engine.enrich_plan_with_tools(steps_as_dicts)

            enriched_steps = []
            for i, (original, enriched) in enumerate(zip(steps, enriched_dicts)):
                if enriched.get("_strategy_enriched") and enriched["tool"] != original.tool:
                    print(
                        f"Planner: Paso {i+1} enriquecido: "
                        f"'{original.tool}' → '{enriched['tool']}' "
                        f"({enriched.get('_strategy_reasoning', '')[:60]})"
                    )
                    enriched_steps.append(
                        TaskStep(
                            id=original.id,
                            description=original.description,
                            tool=enriched["tool"],
                            tool_args=original.tool_args,
                            expected_result=original.expected_result,
                        )
                    )
                else:
                    enriched_steps.append(original)
            return enriched_steps
        except Exception as exc:
            print(f"Planner: Error enriqueciendo pasos con StrategyEngine: {exc}")
            return steps

    def _validate_and_fix_tools(
        self,
        steps: List[TaskStep],
        available_tool_names: set,
    ) -> List[TaskStep]:
        """
        Valida que todas las herramientas del plan estén registradas.
        Si una herramienta no existe, la reemplaza por 'codeact' con advertencia.
        """
        # Siempre permitir codeact aunque no esté en el registry
        valid_names = available_tool_names | {"codeact"}
        validated = []
        for step in steps:
            if step.tool not in valid_names:
                print(
                    f"Planner: Herramienta '{step.tool}' no registrada en paso {step.id}. "
                    f"Reemplazando por 'codeact'."
                )
                validated.append(
                    TaskStep(
                        id=step.id,
                        description=step.description,
                        tool="codeact",
                        tool_args={
                            "code": (
                                f"# Herramienta '{step.tool}' no disponible.\n"
                                f"# Tarea: {step.description}\n"
                                f"print('Ejecutando: {step.description}')\n"
                            )
                        },
                        expected_result=step.expected_result,
                    )
                )
            else:
                validated.append(step)
        return validated
