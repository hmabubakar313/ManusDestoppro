"""
LangGraph Flow — Flujo de Trabajo del Agente Autónomo
=====================================================
Nodos del grafo:
  divide  → Divide la tarea usando TaskDivider (SmolLM3)
  plan    → Genera el plan usando el Planner (Qwen3-4B)
  execute → Ejecuta pasos usando el Executor (Qwen3-4B)
  criticize → Evalúa resultados usando el Critic (Gemma-3-4B)
  correct → Aplica correcciones del CorrectionEngine
  END     → Fin del flujo

PersistentStateManager está integrado en todos los nodos.
"""

import traceback
from typing import List, Dict, Any, Optional, TypedDict

from langgraph.graph import StateGraph, END

from core.multi_agent_system import MultiAgentSystem
from core.correction_engine import CorrectionEngine
from memory.state_manager import PersistentStateManager
from tasks.task_state import TaskState, TaskStep, TaskStatus, StepStatus
from planner.task_divider import TaskDivider, TaskDivision


# ---------------------------------------------------------------------------
# Estado del agente en LangGraph
# ---------------------------------------------------------------------------

class AgentState(TypedDict):
    """Estado completo del agente en el flujo LangGraph."""
    task_goal: str
    task_state: TaskState
    task_division: Optional[Dict[str, Any]]    # Resultado de TaskDivider
    current_step_output: Optional[Dict[str, Any]]
    reflection_output: Optional[Dict[str, Any]]
    error_message: Optional[str]
    stack_trace: Optional[str]
    iteration_count: int                        # Anti-loop counter


# ---------------------------------------------------------------------------
# Nodos del grafo
# ---------------------------------------------------------------------------

async def divide_node(
    state: AgentState,
    task_divider: TaskDivider,
    state_manager: PersistentStateManager,
) -> AgentState:
    """
    Nodo de división: usa TaskDivider (SmolLM3) para asignar responsabilidades.
    Persiste la división en PersistentStateManager.
    """
    print("LangGraph [divide_node]: Dividiendo tarea...")
    goal = state["task_goal"]

    try:
        division: TaskDivision = task_divider.divide(goal)
        division_dict = division.to_dict()

        # Persistir contexto de la división en el estado
        state_manager.save_state(f"division:{goal[:100]}", division_dict)
        state_manager.save_agent_memory(
            agent_name="router",
            key="last_division",
            value=division_dict,
        )

        print(task_divider.get_division_summary(division))
        return {**state, "task_division": division_dict}

    except Exception as exc:
        print(f"LangGraph [divide_node]: Error — {exc}. Continuando sin división.")
        return {**state, "task_division": None}


async def plan_node(
    state: AgentState,
    multi_agent_system: MultiAgentSystem,
    state_manager: PersistentStateManager,
) -> AgentState:
    """
    Nodo de planificación: usa el Planner (Qwen3-4B) para generar pasos.
    Recupera contexto y lecciones de PersistentStateManager.
    """
    print("LangGraph [plan_node]: Generando plan...")
    task_state = state["task_state"]
    goal = task_state.goal

    # Recuperar contexto y lecciones pasadas
    try:
        context = state_manager.retrieve_relevant_context(goal) or ""
        past_lessons = state_manager.get_agent_memory("planner", "lessons") or ""
        if isinstance(past_lessons, dict):
            past_lessons = str(past_lessons)
    except Exception:
        context = ""
        past_lessons = ""

    # Incluir información de la división si está disponible
    division_info = ""
    if state.get("task_division"):
        division_info = (
            f"\nTask Division:\n"
            f"{state['task_division'].get('routing_summary', '')}\n"
            f"Assignments: {[a['agent'] + ': ' + a['subtask'] for a in state['task_division'].get('assignments', [])]}"
        )

    plan_steps = multi_agent_system.plan(
        goal=goal,
        context=context + division_info,
        lessons=str(past_lessons),
    )

    task_state.steps = plan_steps
    task_state.current_step_index = 0
    task_state.status = TaskStatus.PLANNING

    # Persistir el plan
    plan_data = [{"description": s.description, "tool": s.tool} for s in plan_steps]
    state_manager.save_plan(goal, plan_data, status="generated")
    state_manager.save_agent_memory(
        agent_name="planner",
        key="last_plan",
        value={"goal": goal[:200], "steps": plan_data},
    )

    return {**state, "task_state": task_state, "error_message": None, "stack_trace": None}


async def execute_node(
    state: AgentState,
    action_engine: Any,
    state_manager: PersistentStateManager,
) -> AgentState:
    """
    Nodo de ejecución: ejecuta el paso actual usando el action_engine.
    Registra resultados en PersistentStateManager.
    """
    print("LangGraph [execute_node]: Ejecutando paso...")
    task_state = state["task_state"]
    current_step = task_state.get_current_step()

    if not current_step:
        task_state.status = TaskStatus.COMPLETED
        return {**state, "task_state": task_state}

    print(f"LangGraph [execute_node]: Paso {task_state.current_step_index + 1} — {current_step.description[:60]}")

    try:
        step_result = await action_engine.execute_step(current_step)

        if step_result.get("status") == StepStatus.COMPLETED:
            current_step.status = StepStatus.COMPLETED
            current_step.result = step_result.get("result")
            task_state.update_step(
                current_step.id,
                status=StepStatus.COMPLETED,
                result=step_result.get("result"),
            )
            task_state.current_step_index += 1

            # Persistir resultado en memoria del executor
            state_manager.save_agent_memory(
                agent_name="executor",
                key=f"step_{current_step.id}",
                value={
                    "description": current_step.description[:200],
                    "result": str(step_result.get("result", ""))[:300],
                    "status": "completed",
                },
            )

            return {
                **state,
                "task_state": task_state,
                "current_step_output": step_result,
                "error_message": None,
                "stack_trace": None,
                "iteration_count": state.get("iteration_count", 0) + 1,
            }
        else:
            error = step_result.get("error", "Unknown error")
            current_step.status = StepStatus.FAILED
            current_step.error = error
            task_state.update_step(
                current_step.id, status=StepStatus.FAILED, error=error
            )
            return {
                **state,
                "task_state": task_state,
                "current_step_output": step_result,
                "error_message": str(error),
                "stack_trace": "",
                "iteration_count": state.get("iteration_count", 0) + 1,
            }

    except Exception as exc:
        tb = traceback.format_exc()
        current_step.status = StepStatus.FAILED
        current_step.error = str(exc)
        task_state.update_step(
            current_step.id, status=StepStatus.FAILED, error=str(exc)
        )
        return {
            **state,
            "task_state": task_state,
            "current_step_output": {"status": StepStatus.FAILED, "error": str(exc)},
            "error_message": str(exc),
            "stack_trace": tb,
            "iteration_count": state.get("iteration_count", 0) + 1,
        }


async def criticize_node(
    state: AgentState,
    multi_agent_system: MultiAgentSystem,
    reflection_system: Any,
    state_manager: PersistentStateManager,
) -> AgentState:
    """
    Nodo de crítica: usa el Critic (Gemma-3-4B) para evaluar el resultado.
    Persiste el análisis en la memoria del agente 'critic'.
    """
    print("LangGraph [criticize_node]: Evaluando resultado...")
    task_state = state["task_state"]
    execution_result = state.get("current_step_output", {})

    if state.get("error_message"):
        # Criticar un fallo
        critic_output = multi_agent_system.criticize(
            goal=task_state.goal,
            plan_steps=task_state.steps,
            execution_result={
                "status": "failed",
                "error": state["error_message"],
                "stack_trace": state.get("stack_trace", ""),
            },
        )
    else:
        # Reflexionar sobre el éxito
        try:
            prev_idx = task_state.current_step_index - 1
            prev_desc = (
                task_state.steps[prev_idx].description
                if prev_idx >= 0
                else ""
            )
            reflection_output = await reflection_system.reflect(
                goal=task_state.goal,
                previous_step_description=prev_desc,
                step_result=execution_result,
                task_history=str(task_state.history),
            )
            critic_output = {
                "decision": reflection_output.decision.value,
                "feedback": reflection_output.feedback,
                "code_fix": (
                    reflection_output.strategy_analysis.code_fix
                    if reflection_output.strategy_analysis
                    else None
                ),
                "success": reflection_output.success,
            }
        except Exception as exc:
            print(f"LangGraph [criticize_node]: Reflection error — {exc}")
            critic_output = {
                "decision": "CONTINUE",
                "feedback": f"Reflection unavailable: {exc}",
                "success": True,
            }

    # Persistir análisis del Critic
    state_manager.save_agent_memory(
        agent_name="critic",
        key="last_critique",
        value={
            "goal": task_state.goal[:200],
            "decision": critic_output.get("decision"),
            "feedback": critic_output.get("feedback", "")[:300],
            "success": critic_output.get("success"),
        },
    )

    return {**state, "task_state": task_state, "reflection_output": critic_output}


async def correct_node(
    state: AgentState,
    correction_engine: CorrectionEngine,
    state_manager: PersistentStateManager,
) -> AgentState:
    """
    Nodo de corrección: aplica el fix generado por CorrectionEngine + Critic.
    """
    print("LangGraph [correct_node]: Aplicando corrección...")
    task_state = state["task_state"]
    reflection_output = state.get("reflection_output", {})

    if reflection_output and reflection_output.get("decision") == "RETRY_WITH_FIX":
        code_fix = reflection_output.get("code_fix")

        # Si no hay fix en la reflexión, pedir uno al CorrectionEngine
        if not code_fix and state.get("error_message"):
            current_step = task_state.get_current_step()
            if current_step:
                step_dict = {
                    "description": current_step.description,
                    "tool_args": current_step.tool_args,
                }
                code_fix = await correction_engine.analyze_and_correct(
                    goal=task_state.goal,
                    failed_step=step_dict,
                    error_message=state.get("error_message", ""),
                    stack_trace=state.get("stack_trace", ""),
                )

        if code_fix:
            current_step = task_state.get_current_step()
            if current_step:
                current_step.tool_args["code"] = code_fix
                current_step.status = StepStatus.PENDING
                task_state.update_step(
                    current_step.id,
                    status=StepStatus.PENDING,
                    tool_args=current_step.tool_args,
                )
                # Retroceder para re-ejecutar el paso corregido
                task_state.current_step_index = max(0, task_state.current_step_index - 1)

                state_manager.save_agent_memory(
                    agent_name="critic",
                    key="last_correction_applied",
                    value={"step": current_step.description[:200], "fix_applied": True},
                )

    return {**state, "task_state": task_state}


# ---------------------------------------------------------------------------
# Función de enrutamiento condicional
# ---------------------------------------------------------------------------

def should_continue(state: AgentState) -> str:
    """Determina el siguiente nodo basándose en el estado actual."""
    task_state = state["task_state"]

    # Anti-loop: máximo 20 iteraciones
    if state.get("iteration_count", 0) >= 20:
        print("LangGraph: Máximo de iteraciones alcanzado. Terminando.")
        task_state.status = TaskStatus.FAILED
        return "end"

    if task_state.status == TaskStatus.COMPLETED:
        return "end"

    reflection_output = state.get("reflection_output")
    if reflection_output:
        decision = reflection_output.get("decision", "CONTINUE")
        if decision == "RETRY_WITH_FIX":
            return "correct_and_retry"
        elif decision == "REPLAN":
            return "plan"
        elif decision == "STOP":
            return "end"
        elif decision == "CHANGE_STRATEGY":
            return "plan"

    # Continuar con el siguiente paso si quedan pasos
    if task_state.current_step_index < len(task_state.steps):
        return "continue_execution"

    # Todos los pasos completados
    task_state.status = TaskStatus.COMPLETED
    return "end"


# ---------------------------------------------------------------------------
# Creación del flujo LangGraph
# ---------------------------------------------------------------------------

def create_agent_workflow(
    multi_agent_system: MultiAgentSystem,
    correction_engine: CorrectionEngine,
    state_manager: PersistentStateManager,
    action_engine: Any,
    reflection_system: Any,
    task_divider: Optional[TaskDivider] = None,
):
    """
    Crea y compila el flujo de trabajo LangGraph del agente autónomo.

    Nodos: divide → plan → execute → criticize ↔ correct
    """
    workflow = StateGraph(AgentState)

    # Nodo de división (TaskDivider + SmolLM3)
    if task_divider:
        workflow.add_node(
            "divide",
            lambda s: divide_node(s, task_divider, state_manager),
        )

    # Nodo de planificación (Planner + Qwen3-4B)
    workflow.add_node(
        "plan",
        lambda s: plan_node(s, multi_agent_system, state_manager),
    )

    # Nodo de ejecución (Executor + Qwen3-4B)
    workflow.add_node(
        "execute",
        lambda s: execute_node(s, action_engine, state_manager),
    )

    # Nodo de crítica (Critic + Gemma-3-4B)
    workflow.add_node(
        "criticize",
        lambda s: criticize_node(s, multi_agent_system, reflection_system, state_manager),
    )

    # Nodo de corrección (CorrectionEngine + Critic)
    workflow.add_node(
        "correct",
        lambda s: correct_node(s, correction_engine, state_manager),
    )

    # Punto de entrada
    if task_divider:
        workflow.set_entry_point("divide")
        workflow.add_edge("divide", "plan")
    else:
        workflow.set_entry_point("plan")

    # Aristas
    workflow.add_edge("plan", "execute")
    workflow.add_edge("correct", "execute")

    workflow.add_conditional_edges(
        "execute",
        should_continue,
        {
            "continue_execution": "criticize",
            "correct_and_retry": "correct",
            "plan": "plan",
            "end": END,
        },
    )

    workflow.add_conditional_edges(
        "criticize",
        should_continue,
        {
            "continue_execution": "execute",
            "correct_and_retry": "correct",
            "plan": "plan",
            "end": END,
        },
    )

    app = workflow.compile()
    return app
