"""
TaskDivider — Sistema Central de División de Tareas
====================================================
Recibe el objetivo del usuario, usa el Router (SmolLM3) para analizar la tarea
y genera una asignación explícita de responsabilidades entre los agentes
(Planner, Executor, Critic, Router).

Persiste divisiones exitosas en PersistentStateManager para aprendizaje continuo.
Pasa el plan dividido al flujo de LangGraph.
"""

import json
import sqlite3
from datetime import datetime
from typing import Dict, Any, List, Optional

from core.ollama_client import OllamaClient
from memory.state_manager import PersistentStateManager


# ---------------------------------------------------------------------------
# Modelos de datos
# ---------------------------------------------------------------------------

class AgentAssignment:
    """Asignación de una sub-tarea a un agente específico."""

    def __init__(
        self,
        agent: str,
        subtask: str,
        rationale: str,
        priority: int = 1,
    ):
        self.agent = agent          # "planner" | "executor" | "critic" | "router"
        self.subtask = subtask      # Descripción de la sub-tarea
        self.rationale = rationale  # Por qué este agente es el más adecuado
        self.priority = priority    # Orden de ejecución (1 = primero)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "agent": self.agent,
            "subtask": self.subtask,
            "rationale": self.rationale,
            "priority": self.priority,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AgentAssignment":
        return cls(
            agent=data["agent"],
            subtask=data["subtask"],
            rationale=data.get("rationale", ""),
            priority=data.get("priority", 1),
        )


class TaskDivision:
    """Resultado completo de la división de una tarea."""

    def __init__(
        self,
        goal: str,
        assignments: List[AgentAssignment],
        routing_summary: str,
        reused_from_cache: bool = False,
    ):
        self.goal = goal
        self.assignments = assignments
        self.routing_summary = routing_summary
        self.reused_from_cache = reused_from_cache
        self.created_at = datetime.now().isoformat()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "goal": self.goal,
            "assignments": [a.to_dict() for a in self.assignments],
            "routing_summary": self.routing_summary,
            "reused_from_cache": self.reused_from_cache,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TaskDivision":
        assignments = [AgentAssignment.from_dict(a) for a in data.get("assignments", [])]
        obj = cls(
            goal=data["goal"],
            assignments=assignments,
            routing_summary=data.get("routing_summary", ""),
            reused_from_cache=data.get("reused_from_cache", False),
        )
        obj.created_at = data.get("created_at", obj.created_at)
        return obj


# ---------------------------------------------------------------------------
# TaskDivider principal
# ---------------------------------------------------------------------------

class TaskDivider:
    """
    Sistema Central de División de Tareas.

    Flujo:
    1. Consulta caché de divisiones exitosas anteriores (PersistentStateManager).
    2. Si no hay caché útil, invoca al Router (SmolLM3) para analizar la tarea.
    3. Genera una TaskDivision con asignaciones explícitas por agente.
    4. Persiste la división para aprendizaje continuo.
    5. Devuelve la división lista para ser consumida por LangGraph.
    """

    # Prompt del sistema para el Router (SmolLM3)
    _ROUTER_SYSTEM_PROMPT = """You are a Task Division Router for a multi-agent autonomous system.
Your job is to analyze a user goal and divide it into subtasks, assigning each subtask to the most appropriate agent.

Available agents:
- planner: Responsible for high-level planning, breaking goals into ordered steps, and strategy.
- executor: Responsible for writing and running code, executing shell commands, and producing outputs.
- critic: Responsible for verifying results, detecting errors, and suggesting improvements.
- router: Responsible for quick classification, routing sub-queries, and pre-processing inputs.

Rules:
- Every goal MUST have at least one planner subtask and one executor subtask.
- The critic MUST review any subtask that produces code or modifies files.
- Subtasks must be ordered by priority (1 = first).
- Respond ONLY with a valid JSON object in this exact format:
{
  "routing_summary": "One-sentence summary of how the task was divided.",
  "assignments": [
    {"agent": "planner", "subtask": "...", "rationale": "...", "priority": 1},
    {"agent": "executor", "subtask": "...", "rationale": "...", "priority": 2},
    {"agent": "critic",   "subtask": "...", "rationale": "...", "priority": 3}
  ]
}
Do NOT include any text outside the JSON object."""

    def __init__(
        self,
        ollama_client: OllamaClient,
        state_manager: PersistentStateManager,
        router_model: str = "huggingfacetb/smollm3-3b-instruct:latest",
    ):
        self.ollama_client = ollama_client
        self.state_manager = state_manager
        self.router_model = router_model
        self._ensure_table()

    # ------------------------------------------------------------------
    # Persistencia dedicada para divisiones
    # ------------------------------------------------------------------

    def _ensure_table(self):
        """Crea la tabla task_divisions si no existe."""
        with sqlite3.connect(self.state_manager.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS task_divisions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    goal TEXT NOT NULL,
                    division_json TEXT NOT NULL,
                    success INTEGER DEFAULT 0,
                    created_at DATETIME
                )
            """)

    def _save_division(self, division: TaskDivision, success: bool = False):
        """Persiste una división en la base de datos."""
        with sqlite3.connect(self.state_manager.db_path) as conn:
            conn.execute(
                "INSERT INTO task_divisions (goal, division_json, success, created_at) VALUES (?, ?, ?, ?)",
                (
                    division.goal,
                    json.dumps(division.to_dict()),
                    1 if success else 0,
                    division.created_at,
                ),
            )

    def mark_division_successful(self, goal: str):
        """Marca la última división de un objetivo como exitosa."""
        with sqlite3.connect(self.state_manager.db_path) as conn:
            conn.execute(
                """UPDATE task_divisions SET success = 1
                   WHERE goal = ? AND id = (
                       SELECT id FROM task_divisions WHERE goal = ? ORDER BY created_at DESC LIMIT 1
                   )""",
                (goal, goal),
            )
        print(f"TaskDivider: División marcada como exitosa para: {goal[:60]}")

    def _get_cached_division(self, goal: str) -> Optional[TaskDivision]:
        """Recupera la última división exitosa para un objetivo similar."""
        with sqlite3.connect(self.state_manager.db_path) as conn:
            cursor = conn.execute(
                """SELECT division_json FROM task_divisions
                   WHERE goal = ? AND success = 1
                   ORDER BY created_at DESC LIMIT 1""",
                (goal,),
            )
            row = cursor.fetchone()
        if row:
            data = json.loads(row[0])
            division = TaskDivision.from_dict(data)
            division.reused_from_cache = True
            return division
        return None

    # ------------------------------------------------------------------
    # Lógica principal
    # ------------------------------------------------------------------

    def divide(self, goal: str, force_refresh: bool = False) -> TaskDivision:
        """
        Divide un objetivo en sub-tareas asignadas a agentes específicos.

        Args:
            goal: El objetivo completo del usuario.
            force_refresh: Si True, ignora el caché y genera una nueva división.

        Returns:
            TaskDivision con las asignaciones de agentes.
        """
        print(f"TaskDivider: Analizando objetivo → {goal[:80]}...")

        # 1. Intentar recuperar del caché
        if not force_refresh:
            cached = self._get_cached_division(goal)
            if cached:
                print("TaskDivider: Reutilizando división exitosa del caché.")
                return cached

        # 2. Invocar al Router (SmolLM3) para analizar la tarea
        division = self._invoke_router(goal)

        # 3. Persistir la nueva división (pendiente de confirmación de éxito)
        self._save_division(division, success=False)

        # 4. Almacenar en memoria semántica para búsqueda futura
        self.state_manager.store_semantic_context(
            content=f"TaskDivision for goal: {goal}\n{division.routing_summary}",
            metadata={"type": "task_division", "goal": goal[:200]},
        )

        return division

    def _invoke_router(self, goal: str) -> TaskDivision:
        """Llama al modelo Router (SmolLM3) y parsea la respuesta JSON."""
        prompt = f"{self._ROUTER_SYSTEM_PROMPT}\n\nUser Goal: {goal}"

        print(f"TaskDivider: Invocando Router ({self.router_model})...")
        raw_response = self.ollama_client.generate(
            model=self.router_model,
            prompt=prompt,
            options={"temperature": 0.1, "num_predict": 1024},
        )

        return self._parse_router_response(goal, raw_response)

    def _parse_router_response(self, goal: str, raw: str) -> TaskDivision:
        """Parsea la respuesta JSON del Router y construye una TaskDivision."""
        # Intentar extraer JSON de la respuesta (el modelo puede incluir texto extra)
        json_start = raw.find("{")
        json_end = raw.rfind("}") + 1
        if json_start != -1 and json_end > json_start:
            json_str = raw[json_start:json_end]
        else:
            json_str = raw

        try:
            data = json.loads(json_str)
            assignments = [
                AgentAssignment.from_dict(a) for a in data.get("assignments", [])
            ]
            routing_summary = data.get("routing_summary", "División generada por el Router.")
        except (json.JSONDecodeError, KeyError) as exc:
            print(f"TaskDivider: Error parseando respuesta del Router: {exc}. Usando fallback.")
            assignments, routing_summary = self._fallback_division(goal)

        # Validar que existan al menos planner y executor
        agents_present = {a.agent for a in assignments}
        if "planner" not in agents_present:
            assignments.insert(
                0,
                AgentAssignment(
                    agent="planner",
                    subtask=f"Planificar la ejecución del objetivo: {goal}",
                    rationale="Fallback: el planner siempre debe estar presente.",
                    priority=0,
                ),
            )
        if "executor" not in agents_present:
            assignments.append(
                AgentAssignment(
                    agent="executor",
                    subtask=f"Ejecutar las acciones necesarias para: {goal}",
                    rationale="Fallback: el executor siempre debe estar presente.",
                    priority=len(assignments) + 1,
                ),
            )

        # Ordenar por prioridad
        assignments.sort(key=lambda a: a.priority)

        return TaskDivision(
            goal=goal,
            assignments=assignments,
            routing_summary=routing_summary,
        )

    @staticmethod
    def _fallback_division(goal: str):
        """División mínima de fallback cuando el Router falla."""
        assignments = [
            AgentAssignment(
                agent="planner",
                subtask=f"Crear un plan detallado para: {goal}",
                rationale="Fallback: planificación inicial obligatoria.",
                priority=1,
            ),
            AgentAssignment(
                agent="executor",
                subtask=f"Ejecutar el plan generado para: {goal}",
                rationale="Fallback: ejecución del plan.",
                priority=2,
            ),
            AgentAssignment(
                agent="critic",
                subtask="Verificar que los resultados cumplen el objetivo.",
                rationale="Fallback: verificación de calidad.",
                priority=3,
            ),
        ]
        routing_summary = "División de fallback (Router no disponible)."
        return assignments, routing_summary

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------

    def get_division_summary(self, division: TaskDivision) -> str:
        """Devuelve un resumen legible de la división para mostrar en la UI."""
        lines = [
            f"📋 División de tarea: {division.goal[:80]}",
            f"   Resumen: {division.routing_summary}",
            f"   {'[CACHÉ]' if division.reused_from_cache else '[NUEVO]'}",
            "",
        ]
        for a in division.assignments:
            lines.append(
                f"   [{a.priority}] {a.agent.upper():10s} → {a.subtask[:70]}"
            )
        return "\n".join(lines)

    def to_langgraph_context(self, division: TaskDivision) -> Dict[str, Any]:
        """
        Convierte la TaskDivision en un dict compatible con AgentState de LangGraph.
        Se añade como metadata en el estado inicial del flujo.
        """
        return {
            "task_division": division.to_dict(),
            "agent_order": [a.agent for a in division.assignments],
            "routing_summary": division.routing_summary,
        }
