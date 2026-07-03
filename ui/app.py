"""
ManusDesktopPro — Interfaz Chainlit
====================================
Características:
  - Chat interactivo con el agente autónomo.
  - Terminal en vivo vía WebSocket (streaming de logs).
  - Visualización de subtareas y progreso.
  - Botones Approve / Deny en tiempo real para PermissionManager.
  - Historial de memoria y audit log.
  - Integración con pyngrok para acceso remoto.

Uso:
    chainlit run ui/app.py --port 8000
"""

import asyncio
import os
import sys
from typing import Optional

import chainlit as cl

# Añadir el directorio raíz al path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.ollama_client import OllamaClient
from core.orchestration.state_engine import GraphState
from core.orchestration.intent_agent import IntentAgent
from core.orchestration.planner_agent import PlannerAgent
from core.orchestration.tool_router_agent import ToolRouterAgent
from core.orchestration.dag_executor import DAGExecutor
from core.orchestration.memory_subsystem import MemorySubsystem
from core.orchestration.refiner_agent import ReflectiveRefinerAgent
from core.model_router import ModelRouter
from core.permissions import PermissionManager, UIMode
from core.correction_engine import CorrectionEngine
from core.multi_agent_system import MultiAgentSystem
from core.reflection import ReflectionSystem
from core.strategy_engine import StrategyEngine
from memory.state_manager import PersistentStateManager
from planner.task_divider import TaskDivider
from tools.registry import ToolRegistry


# ---------------------------------------------------------------------------
# Configuración global
# ---------------------------------------------------------------------------

# Ruta de datos configurable vía env var MANUS_DATA_PATH (sin hardcoding)
DATA_PATH = os.environ.get(
    "MANUS_DATA_PATH",
    os.path.join(os.getcwd(), "data"),
)
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")


# ---------------------------------------------------------------------------
# Inicialización de componentes (una sola vez al arrancar)
# ---------------------------------------------------------------------------

@cl.cache
def get_components():
    """Inicializa y cachea los componentes del sistema."""
    state_manager = PersistentStateManager(base_path=DATA_PATH)
    ollama_client = OllamaClient(host=OLLAMA_HOST, auto_pull=False)
    permission_manager = PermissionManager(base_path=DATA_PATH, ui_mode=UIMode.CHAINLIT)
    registry = ToolRegistry()
    multi_agent = MultiAgentSystem(
        ollama_client=ollama_client,
        state_manager=state_manager,
    )
    task_divider = TaskDivider(
        ollama_client=ollama_client,
        state_manager=state_manager,
    )
    correction_engine = CorrectionEngine(
        state_manager=state_manager,
        ollama_client=ollama_client,
    )
    
    # New Autonomous Orchestration Pipeline (Phase 2)
    intent_agent = IntentAgent(ollama_client=ollama_client)
    planner_agent = PlannerAgent(ollama_client=ollama_client)
    tool_router = ToolRouterAgent(ollama_client=ollama_client, tool_registry=registry)
    dag_executor = DAGExecutor(tool_router=tool_router)
    memory_subsystem = MemorySubsystem()
    refiner_agent = ReflectiveRefinerAgent(ollama_client=ollama_client)
    model_router = ModelRouter()

    return {
        "state_manager": state_manager,
        "ollama_client": ollama_client,
        "permission_manager": permission_manager,
        "registry": registry,
        "multi_agent": multi_agent,
        "task_divider": task_divider,
        "correction_engine": correction_engine,
        "intent_agent": intent_agent,
        "planner_agent": planner_agent,
        "dag_executor": dag_executor,
        "memory_subsystem": memory_subsystem,
        "refiner_agent": refiner_agent,
        "model_router": model_router,
    }


# ---------------------------------------------------------------------------
# Callback de permisos para Chainlit
# ---------------------------------------------------------------------------

async def chainlit_permission_callback(
    action_type: str,
    resource: str,
    description: str,
) -> bool:
    """
    Callback invocado por PermissionManager cuando se requiere aprobación.
    Muestra botones Approve / Deny en el chat de Chainlit.
    """
    res = await cl.AskActionMessage(
        content=(
            f"**Permiso requerido**\n\n"
            f"- **Acción**: `{action_type}`\n"
            f"- **Recurso**: `{resource}`\n"
            f"- **Descripción**: {description}"
        ),
        actions=[
            cl.Action(name="approve", value="approve", label="✅ Aprobar"),
            cl.Action(name="approve_always", value="approve_always", label="🔓 Aprobar siempre"),
            cl.Action(name="deny", value="deny", label="❌ Denegar"),
        ],
        timeout=60,
    ).send()

    if res and res.get("value") == "approve_always":
        components = get_components()
        components["permission_manager"].update_permission(
            action_type, resource,
            __import__("core.permissions", fromlist=["PermissionStatus"]).PermissionStatus.ALLOW_ALWAYS,
        )
        return True
    elif res and res.get("value") == "approve":
        return True
    else:
        return False


# ---------------------------------------------------------------------------
# Hooks de Chainlit
# ---------------------------------------------------------------------------

@cl.on_chat_start
async def on_chat_start():
    """Se ejecuta cuando un usuario inicia una sesión de chat."""
    components = get_components()

    # Registrar callback de permisos
    components["permission_manager"].set_chainlit_callback(chainlit_permission_callback)

    # Guardar componentes en la sesión del usuario
    cl.user_session.set("components", components)
    cl.user_session.set("task_running", False)

    # Mensaje de bienvenida
    await cl.Message(
        content=(
            "# ManusDesktopPro\n\n"
            "Agente autónomo local-first listo.\n\n"
            "**Modelos activos:**\n"
            f"```\n{components['ollama_client'].agent_model_summary()}\n```\n\n"
            "Escribe tu objetivo y el agente comenzará a trabajar."
        ),
        author="Sistema",
    ).send()


@cl.on_message
async def on_message(message: cl.Message):
    """Procesa los mensajes del usuario."""
    components = cl.user_session.get("components")
    task_running = cl.user_session.get("task_running", False)

    if task_running:
        await cl.Message(
            content="⏳ Ya hay una tarea en ejecución. Por favor espera.",
            author="Sistema",
        ).send()
        return

    goal = message.content.strip()
    if not goal:
        return

    # Comandos especiales
    if goal.startswith("/"):
        await handle_command(goal, components)
        return

    # Iniciar tarea
    cl.user_session.set("task_running", True)
    await run_agent_task(goal, components)
    cl.user_session.set("task_running", False)


# ---------------------------------------------------------------------------
# Ejecución del agente con streaming de progreso
# ---------------------------------------------------------------------------

async def run_agent_task(user_input: str, components: dict):
    """Ejecuta la pipeline de orquestación autónoma (Fase 2)."""
    # Initialize state
    state = GraphState(user_input=user_input)
    
    # Components
    intent_agent: IntentAgent = components["intent_agent"]
    planner_agent: PlannerAgent = components["planner_agent"]
    dag_executor: DAGExecutor = components["dag_executor"]
    memory_subsystem: MemorySubsystem = components["memory_subsystem"]
    refiner_agent: ReflectiveRefinerAgent = components["refiner_agent"]
    model_router: ModelRouter = components["model_router"]
    ollama_client: OllamaClient = components["ollama_client"]

    # Session ID display
    task_msg = cl.Message(content=f"**Session**: `{state.session_id}`\n⏳ Booting Autonomous Engine...", author="Agente")
    await task_msg.send()

    # --- STEP 1: Intent & Context Enrichment ---
    await _update_task_msg(task_msg, user_input, "🧠 Analyzing Intent & Context...")
    # Read memory if available
    last_context = memory_subsystem.read_memory(state.session_id, "last_context")
    if last_context:
        state.update(memory_context=last_context)
    
    intent_data = await asyncio.to_thread(intent_agent.run, state)
    
    if intent_data.get("requires_clarification"):
        await cl.Message(
            content=f"❓ **Clarification Needed**: {', '.join(intent_data.get('missing_info', []))}",
            author="IntentAgent",
        ).send()
        return

    # --- STEP 2: DAG Planning ---
    await _update_task_msg(task_msg, user_input, "🧭 Generating Execution DAG...")
    plan_data = await asyncio.to_thread(planner_agent.run, state)
    
    # Display DAG in UI
    nodes = plan_data.get("nodes", [])
    dag_viz = "\n".join([f"- `{n['id']}`: {n['task']} (Agent: {n['agent']})" for n in nodes])
    await cl.Message(
        content=f"**Execution Plan ({len(nodes)} nodes):**\n{dag_viz}",
        author="PlannerAgent",
    ).send()

    # --- STEP 3: Parallel Execution (DAG) ---
    await _update_task_msg(task_msg, user_input, "⚙️ Executing Task Graph...")
    
    # Set model for execution based on complexity
    selected_model = model_router.select_model(
        intent_data.get("task_type", "general"),
        intent_data.get("estimated_complexity", "moderate")
    )
    ollama_client.set_model_for_agent("executor", selected_model)
    
    execution_results = await dag_executor.run(state)
    
    # Update memory after execution
    memory_subsystem.update_memory_context(state)

    # --- STEP 4: Reflective Refinement ---
    await _update_task_msg(task_msg, user_input, "✨ Finalizing & Reflecting...")
    final_data = await asyncio.to_thread(refiner_agent.run, state)
    
    # Output streaming style
    await cl.Message(
        content=final_data.get("final_response", "Execution complete."),
        author="Agente"
    ).send()

    if final_data.get("needs_replanning"):
        await cl.Message(content="🔄 *Agent suggests re-planning due to incomplete results.*", author="Sistema").send()

    # --- Resultado final ---
    await _update_task_msg(
        task_msg,
        user_input,
        "✅ Tarea completada por el motor autónomo.",
    )


async def _update_task_msg(msg: cl.Message, goal: str, status: str):
    """Actualiza el mensaje de tarea con el estado actual."""
    msg.content = f"**Objetivo**: {goal[:80]}\n\n{status}"
    await msg.update()


# ---------------------------------------------------------------------------
# Comandos especiales
# ---------------------------------------------------------------------------

async def handle_command(command: str, components: dict):
    """Procesa comandos especiales del chat."""
    state_manager: PersistentStateManager = components["state_manager"]
    cmd = command.lower().strip()

    if cmd == "/help":
        await cl.Message(
            content=(
                "**Comandos disponibles:**\n\n"
                "- `/help` — Muestra esta ayuda\n"
                "- `/memory` — Muestra el historial de memoria\n"
                "- `/audit` — Muestra el audit log de permisos\n"
                "- `/errors` — Muestra los errores recientes\n"
                "- `/models` — Muestra los modelos activos\n"
                "- `/clear` — Limpia la memoria de todos los agentes\n"
                "- `/status` — Muestra el estado actual del sistema\n"
            ),
            author="Sistema",
        ).send()

    elif cmd == "/memory":
        lines = ["**Historial de memoria por agente:**\n"]
        for agent in ["planner", "executor", "critic", "router"]:
            history = state_manager.get_agent_history(agent, limit=5)
            if history:
                lines.append(f"\n**{agent.upper()}** ({len(history)} registros):")
                for h in history[:3]:
                    lines.append(f"  - `{h['key']}`: {str(h['value'])[:100]}")
        await cl.Message(content="\n".join(lines), author="Memoria").send()

    elif cmd == "/audit":
        history = components["permission_manager"].get_permission_history(limit=20)
        if history:
            lines = ["**Audit Log de Permisos:**\n"]
            for h in history:
                icon = "✅" if h["granted"] else "❌"
                lines.append(
                    f"{icon} `{h['action_type']}` on `{h['resource']}` — {h['timestamp'][:19]}"
                )
            await cl.Message(content="\n".join(lines), author="Audit").send()
        else:
            await cl.Message(content="No hay registros de permisos.", author="Audit").send()

    elif cmd == "/errors":
        errors = state_manager.get_recent_errors(limit=10)
        if errors:
            lines = ["**Errores recientes:**\n"]
            for e in errors:
                lines.append(
                    f"- `{e['error_type']}`: {e['message'][:100]} ({e['timestamp'][:19]})"
                )
            await cl.Message(content="\n".join(lines), author="Errores").send()
        else:
            await cl.Message(content="No hay errores registrados.", author="Errores").send()

    elif cmd == "/models":
        summary = components["ollama_client"].agent_model_summary()
        await cl.Message(content=f"```\n{summary}\n```", author="Modelos").send()

    elif cmd == "/clear":
        for agent in ["planner", "executor", "critic", "router"]:
            state_manager.clear_agent_memory(agent)
        await cl.Message(
            content="✅ Memoria de todos los agentes limpiada.", author="Sistema"
        ).send()

    elif cmd == "/status":
        available = components["ollama_client"].list_models()
        lines = [
            "**Estado del sistema:**\n",
            f"- Modelos disponibles en Ollama: {len(available)}",
            f"- Modelos: {', '.join(available[:5]) if available else 'ninguno'}",
            f"- Modo de permisos: `{components['permission_manager'].ui_mode.value}`",
            f"- Ruta de datos: `{DATA_PATH}`",
        ]
        await cl.Message(content="\n".join(lines), author="Sistema").send()

    else:
        await cl.Message(
            content=f"Comando desconocido: `{command}`. Usa `/help` para ver los comandos disponibles.",
            author="Sistema",
        ).send()


# ---------------------------------------------------------------------------
# Acciones de botones
# ---------------------------------------------------------------------------

@cl.action_callback("approve")
async def on_approve(action: cl.Action):
    await action.respond()


@cl.action_callback("approve_always")
async def on_approve_always(action: cl.Action):
    await action.respond()


@cl.action_callback("deny")
async def on_deny(action: cl.Action):
    await action.respond()
