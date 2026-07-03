"""
AgentLoop — Bucle Principal del Agente Autónomo
===============================================
Orquesta el flujo LangGraph completo:
  TaskDivider (SmolLM3) → Planner (Qwen3-4B) → Executor (Qwen3-4B)
  → Critic (Gemma-3-4B) → CorrectionEngine → [loop]

Integrado con PersistentStateManager, PermissionManager y MultiAgentSystem.
"""

import asyncio
import traceback
import datetime
from typing import Dict, Any, Optional

from planner.task_planner import TaskPlanner
from executor.codeact_executor import CodeActExecutor
from memory.state_manager import PersistentStateManager
from tasks.task_state import TaskStep, TaskStatus, StepStatus, TaskState
from core.reflection import ReflectionSystem, ReflectionDecision
from core.strategy_engine import StrategyEngine, ExecutionStrategy
from tools.registry import ToolRegistry
from core.permissions import PermissionManager
from core.correction_engine import CorrectionEngine
from core.multi_agent_system import MultiAgentSystem
from core.ollama_client import OllamaClient
from core.langgraph_flow import create_agent_workflow, AgentState
from planner.task_divider import TaskDivider


class AgentLoop:
    """
    Bucle del agente autónomo potenciado por LangGraph.

    Características:
    - División inteligente de tareas (TaskDivider + SmolLM3).
    - 4 agentes especializados con modelos Ollama específicos.
    - Autocorrección robusta con Critic (Gemma-3-4B).
    - Memoria persistente por agente (PersistentStateManager).
    - Sistema anti-loop (máximo de iteraciones configurable).
    - Integración con PermissionManager (CLI / Chainlit / Auto).
    - Soporte nativo para herramientas de escritorio (launch_app, file_operations).
    """

    def __init__(
        self,
        registry: ToolRegistry,
        state_manager: PersistentStateManager,
        planner: TaskPlanner,
        action_engine: CodeActExecutor,
        reflection_system: ReflectionSystem,
        strategy_engine: StrategyEngine,
        permission_manager: PermissionManager,
        ollama_client: OllamaClient,
        max_iterations: int = 20,
    ):
        self.registry = registry
        self.state_manager = state_manager
        self.planner = planner
        self.action_engine = action_engine
        self.reflection_system = reflection_system
        self.strategy_engine = strategy_engine
        self.permission_manager = permission_manager
        self.ollama_client = ollama_client
        self.max_iterations = max_iterations

        # Inicializar componentes del sistema multi-agente
        self.multi_agent_system = MultiAgentSystem(
            ollama_client=self.ollama_client,
            state_manager=self.state_manager,
        )
        self.correction_engine = CorrectionEngine(
            state_manager=self.state_manager,
            ollama_client=self.ollama_client,
        )
        self.task_divider = TaskDivider(
            ollama_client=self.ollama_client,
            state_manager=self.state_manager,
        )

        # Inyectar el PermissionManager en las herramientas que lo necesiten
        self._inject_permission_manager()

        # Inicializar flujo LangGraph con TaskDivider integrado
        self.app = create_agent_workflow(
            multi_agent_system=self.multi_agent_system,
            correction_engine=self.correction_engine,
            state_manager=self.state_manager,
            action_engine=self.action_engine,
            reflection_system=self.reflection_system,
            task_divider=self.task_divider,
        )

        print(self.ollama_client.agent_model_summary())

    def _inject_permission_manager(self):
        """Inyecta el PermissionManager en las herramientas registradas."""
        for tool_name in ["launch_app", "file_operations"]:
            tool = self.registry.get_tool(tool_name)
            if tool and hasattr(tool, "permission_manager"):
                tool.permission_manager = self.permission_manager
                print(f"AgentLoop: PermissionManager inyectado en herramienta '{tool_name}'.")

    async def run(self, goal: str) -> TaskState:
        """
        Ejecuta el bucle autónomo del agente usando LangGraph.

        Args:
            goal: El objetivo completo del usuario.

        Returns:
            TaskState final con el resultado de la ejecución.
        """
        print(f"\nAgentLoop: Iniciando para objetivo: {goal}")
        print("=" * 70)

        # Estado inicial para LangGraph
        initial_task_state = TaskState(
            goal=goal,
            steps=[],
            current_step_index=0,
            status=TaskStatus.PLANNING,
        )
        initial_state = AgentState(
            task_goal=goal,
            task_state=initial_task_state,
            task_division=None,
            current_step_output=None,
            reflection_output=None,
            error_message=None,
            stack_trace=None,
            iteration_count=0,
        )

        # Persistir el inicio de la tarea
        self.state_manager.save_state(f"task_start:{goal[:100]}", {
            "goal": goal,
            "started_at": datetime.datetime.now().isoformat(),
        })

        # Ejecutar el flujo LangGraph
        final_state = None
        try:
            async for state in self.app.astream(initial_state):
                # Extraer el estado actual del nodo ejecutado
                node_name = list(state.keys())[0] if state else "unknown"
                node_state = state.get(node_name, {})
                task_state = node_state.get("task_state", initial_task_state)
                iteration = node_state.get("iteration_count", 0)

                print(f"AgentLoop [{node_name}]: iter={iteration}, "
                      f"status={task_state.status}, "
                      f"step={task_state.current_step_index}/{len(task_state.steps)}")

                final_state = node_state

                # Guardar progreso en estado persistente
                self.state_manager.save_state(f"task_progress:{goal[:100]}", {
                    "node": node_name,
                    "iteration": iteration,
                    "step_index": task_state.current_step_index,
                    "total_steps": len(task_state.steps),
                    "status": task_state.status.value if hasattr(task_state.status, "value") else str(task_state.status),
                })

        except Exception as exc:
            tb = traceback.format_exc()
            print(f"AgentLoop: Error crítico en el flujo LangGraph: {exc}")
            print(tb)
            self.state_manager.log_error(
                error_type="agent_loop_critical_failure",
                message=str(exc),
                stack_trace=tb,
                context={"goal": goal},
            )
            initial_task_state.status = TaskStatus.FAILED
            return initial_task_state

        # Extraer el TaskState final
        if final_state and "task_state" in final_state:
            result = final_state["task_state"]
            # Marcar la división como exitosa si la tarea se completó
            if result.status == TaskStatus.COMPLETED:
                try:
                    self.task_divider.mark_division_successful(goal)
                    # Guardar lecciones del planner
                    self.state_manager.save_agent_memory(
                        agent_name="planner",
                        key="lessons",
                        value={
                            "goal": goal[:200],
                            "steps_count": len(result.steps),
                            "completed": True,
                        },
                    )
                except Exception:
                    pass
            print(f"\nAgentLoop: Tarea finalizada con estado: {result.status}")
            return result
        else:
            print("AgentLoop: LangGraph no devolvió un estado final válido.")
            initial_task_state.status = TaskStatus.FAILED
            return initial_task_state
