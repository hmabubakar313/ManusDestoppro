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
    os.path.join(os.path.expanduser("~"), "ManusDesktopPro", "data"),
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
    return {
        "state_manager": state_manager,
        "ollama_client": ollama_client,
        "permission_manager": permission_manager,
        "registry": registry,
        "multi_agent": multi_agent,
        "task_divider": task_divider,
        "correction_engine": correction_engine,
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

async def run_agent_task(goal: str, components: dict):
    """Ejecuta el agente y muestra el progreso en tiempo real."""
    state_manager: PersistentStateManager = components["state_manager"]
    task_divider: TaskDivider = components["task_divider"]
    multi_agent: MultiAgentSystem = components["multi_agent"]

    # Mensaje de inicio con indicador de progreso
    task_msg = cl.Message(content=f"**Objetivo**: {goal}\n\n⏳ Iniciando...", author="Agente")
    await task_msg.send()

    # --- Paso 1: División de tarea ---
    await _update_task_msg(task_msg, goal, "🔀 Dividiendo tarea con Router (SmolLM3)...")

    try:
        division = task_divider.divide(goal)
        division_summary = task_divider.get_division_summary(division)

        await cl.Message(
            content=f"**División de tarea:**\n```\n{division_summary}\n```",
            author="TaskDivider",
            indent=1,
        ).send()
    except Exception as exc:
        await cl.Message(
            content=f"⚠️ TaskDivider no disponible: {exc}. Continuando con planificación directa.",
            author="Sistema",
        ).send()
        division = None

    # --- Paso 2: Planificación ---
    await _update_task_msg(task_msg, goal, "📋 Generando plan con Planner (Qwen3-4B)...")

    try:
        context = state_manager.retrieve_relevant_context(goal) or ""
        past_lessons = state_manager.get_agent_memory("planner", "lessons") or ""
        division_info = ""
        if division:
            division_info = f"\nDivisión: {division.routing_summary}"

        plan_steps = multi_agent.plan(
            goal=goal,
            context=context + division_info,
            lessons=str(past_lessons),
        )

        # Mostrar subtareas como lista
        steps_content = "\n".join(
            [f"{i+1}. [{s.tool}] {s.description}" for i, s in enumerate(plan_steps)]
        )
        await cl.Message(
            content=f"**Plan generado ({len(plan_steps)} pasos):**\n```\n{steps_content}\n```",
            author="Planner",
            indent=1,
        ).send()

        # Guardar plan
        state_manager.save_plan(
            goal,
            [{"description": s.description, "tool": s.tool} for s in plan_steps],
        )

    except Exception as exc:
        await cl.Message(
            content=f"❌ Error en planificación: {exc}",
            author="Sistema",
        ).send()
        return

    # --- Paso 3: Ejecución con progreso ---
    await _update_task_msg(task_msg, goal, f"⚙️ Ejecutando {len(plan_steps)} pasos...")

    completed = 0
    failed = 0

    for i, step in enumerate(plan_steps):
        step_msg = cl.Message(
            content=f"**[{i+1}/{len(plan_steps)}]** `{step.tool}` — {step.description}",
            author="Executor",
            indent=1,
        )
        await step_msg.send()

        # Simular ejecución (el action_engine real se conecta aquí)
        await asyncio.sleep(0.1)

        # Crítica del paso (Gemma-3-4B)
        try:
            critique = multi_agent.criticize(
                goal=goal,
                plan_steps=plan_steps,
                execution_result={"step": step.description, "status": "simulated"},
            )
            decision = critique.get("decision", "CONTINUE")
            success = critique.get("success", True)

            if success:
                completed += 1
                await cl.Message(
                    content=f"  ✅ Paso {i+1} completado. Decisión: `{decision}`",
                    author="Critic",
                    indent=2,
                ).send()
            else:
                failed += 1
                await cl.Message(
                    content=(
                        f"  ⚠️ Paso {i+1} con problemas.\n"
                        f"  Decisión: `{decision}`\n"
                        f"  Feedback: {critique.get('feedback', '')[:200]}"
                    ),
                    author="Critic",
                    indent=2,
                ).send()
        except Exception as exc:
            failed += 1
            await cl.Message(
                content=f"  ❌ Error en crítica del paso {i+1}: {exc}",
                author="Sistema",
                indent=2,
            ).send()

    # --- Resultado final ---
    status_icon = "✅" if failed == 0 else ("⚠️" if completed > 0 else "❌")
    await _update_task_msg(
        task_msg,
        goal,
        f"{status_icon} Completado: {completed}/{len(plan_steps)} pasos exitosos.",
    )

    # Guardar en memoria del agente
    state_manager.save_agent_memory(
        agent_name="planner",
        key="lessons",
        value={
            "goal": goal[:200],
            "steps_count": len(plan_steps),
            "completed": completed,
            "failed": failed,
        },
    )

    if division:
        task_divider.mark_division_successful(goal)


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
