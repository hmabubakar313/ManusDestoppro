"""
MultiAgentSystem — Sistema Multi-Agente con modelos Ollama específicos
======================================================================
Gestiona la interacción entre agentes especializados:
  - Planner   : Qwen3-4B-Instruct  (qwen3:4b)
  - Executor  : Qwen3-4B-Instruct  (qwen3:4b)
  - Critic    : Gemma-3-4B-IT      (gemma3:4b)
  - Router    : SmolLM3-3B-Instruct (smollm3:3b)

Cada agente tiene su propio namespace de memoria en PersistentStateManager.
"""

import json
from typing import List, Dict, Any, Optional

from core.ollama_client import OllamaClient, AGENT_MODELS
from tasks.task_state import TaskStep, StepStatus
from memory.state_manager import PersistentStateManager


# ---------------------------------------------------------------------------
# Prompts de sistema por agente
# ---------------------------------------------------------------------------

_SYSTEM_PROMPTS: Dict[str, str] = {
    "planner": (
        "You are an expert AI Planner and Orchestrator. "
        "Your role is to break down complex goals into clear, ordered, actionable steps. "
        "Each step must specify the responsible agent (executor/critic/router) and the tool to use. "
        "Always output valid JSON when asked for a plan."
    ),
    "executor": (
        "You are an expert AI Executor. "
        "Your role is to write clean, correct Python code and shell commands to accomplish tasks. "
        "Always prefer minimal, working code. Report execution results clearly."
    ),
    "critic": (
        "You are an expert AI Critic and Verifier. "
        "Your role is to rigorously analyze plans and execution results, "
        "identify errors, inefficiencies, and security issues, "
        "and suggest concrete fixes. Always output valid JSON when asked for a critique."
    ),
    "router": (
        "You are an expert AI Router and Pre-processor. "
        "Your role is to quickly classify tasks, route sub-queries to the correct agent, "
        "and pre-process inputs for efficiency. Be concise and precise."
    ),
}


class MultiAgentSystem:
    """
    Gestiona la interacción entre agentes especializados usando Ollama.

    Cada agente:
    - Usa su modelo Ollama específico (ver AGENT_MODELS en ollama_client.py).
    - Tiene un namespace de memoria dedicado en PersistentStateManager.
    - Recibe un prompt de sistema diferenciado.
    """

    def __init__(
        self,
        ollama_client: OllamaClient,
        state_manager: Optional[PersistentStateManager] = None,
    ):
        self.ollama_client = ollama_client
        self.state_manager = state_manager
        # Exponer el mapa de modelos para inspección externa
        self.agents = dict(AGENT_MODELS)

    # ------------------------------------------------------------------
    # Invocación de agentes
    # ------------------------------------------------------------------

    def _build_messages(self, agent_name: str, user_content: str) -> List[Dict[str, str]]:
        """Construye la lista de mensajes con el prompt de sistema del agente."""
        system_prompt = _SYSTEM_PROMPTS.get(agent_name, "You are a helpful AI assistant.")
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]

    def _invoke_agent(self, agent_name: str, user_content: str, **kwargs) -> str:
        """Invoca un agente por nombre usando su modelo y prompt de sistema."""
        messages = self._build_messages(agent_name, user_content)
        response = self.ollama_client.chat_for_agent(
            agent_name=agent_name,
            messages=messages,
            options={"temperature": 0.1, "num_predict": 2048},
            **kwargs,
        )
        # Persistir en memoria dedicada del agente
        if self.state_manager:
            self.state_manager.save_agent_memory(
                agent_name=agent_name,
                key=f"last_invocation",
                value={"input": user_content[:500], "output": response[:500]},
            )
        return response

    # ------------------------------------------------------------------
    # Métodos públicos
    # ------------------------------------------------------------------

    def plan(self, goal: str, context: str, lessons: str) -> List[TaskStep]:
        """
        Invoca al Planner (Qwen3-4B) para generar un plan de pasos.

        Returns:
            Lista de TaskStep listos para ser ejecutados.
        """
        user_content = (
            f"Goal: {goal}\n\n"
            f"Context:\n{context}\n\n"
            f"Past lessons:\n{lessons}\n\n"
            "Generate a detailed plan as a JSON list of steps. "
            "Each step must have: 'description' (string) and 'tool' "
            "('codeact' | 'file_reader' | 'http_request' | 'browser' | 'launch_app').\n"
            "Example:\n"
            '[{"description": "Analyze project structure", "tool": "codeact"},'
            ' {"description": "Read main config file", "tool": "file_reader"}]'
        )
        response_str = self._invoke_agent("planner", user_content)

        try:
            # Extraer JSON de la respuesta
            json_start = response_str.find("[")
            json_end = response_str.rfind("]") + 1
            if json_start != -1 and json_end > json_start:
                plan_data = json.loads(response_str[json_start:json_end])
            else:
                plan_data = json.loads(response_str)

            if not isinstance(plan_data, list):
                raise ValueError("Plan response is not a list.")

            return [
                TaskStep(
                    description=step["description"],
                    tool=step.get("tool", "codeact"),
                    tool_args={},
                )
                for step in plan_data
            ]
        except (json.JSONDecodeError, ValueError, KeyError) as exc:
            print(f"MultiAgentSystem[planner]: Parse error — {exc}. Using fallback step.")
            return [
                TaskStep(
                    description=f"Execute goal directly: {goal}",
                    tool="codeact",
                    tool_args={},
                )
            ]

    def execute(self, step_description: str, code: str, context: str) -> str:
        """
        Invoca al Executor (Qwen3-4B) para ejecutar o revisar código.

        Returns:
            Resultado de la ejecución como texto.
        """
        user_content = (
            f"Step: {step_description}\n\n"
            f"Code to execute:\n```python\n{code}\n```\n\n"
            f"Context: {context}\n\n"
            "Report the execution result including stdout, stderr, and any errors."
        )
        return self._invoke_agent("executor", user_content)

    def criticize(
        self,
        goal: str,
        plan_steps: List[TaskStep],
        execution_result: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Invoca al Critic (Gemma-3-4B) para evaluar el plan y el resultado.

        Returns:
            Dict con keys: decision, feedback, code_fix (opcional), success.
        """
        plan_str = "\n".join(
            [f"  [{i+1}] {s.description} (tool: {s.tool})" for i, s in enumerate(plan_steps)]
        )
        user_content = (
            f"Goal: {goal}\n\n"
            f"Plan:\n{plan_str}\n\n"
            f"Execution Result:\n{json.dumps(execution_result, indent=2)}\n\n"
            "Analyze the execution result against the plan and goal. "
            "Identify failures, inefficiencies, or security issues. "
            "Respond ONLY with a JSON object:\n"
            '{"decision": "CONTINUE|RETRY_WITH_FIX|CHANGE_STRATEGY|REPLAN|STOP", '
            '"feedback": "...", "code_fix": "..." (optional), "success": true|false}'
        )
        response_str = self._invoke_agent("critic", user_content)

        try:
            json_start = response_str.find("{")
            json_end = response_str.rfind("}") + 1
            if json_start != -1 and json_end > json_start:
                critic_output = json.loads(response_str[json_start:json_end])
            else:
                critic_output = json.loads(response_str)

            required_keys = {"decision", "feedback", "success"}
            if not required_keys.issubset(critic_output.keys()):
                raise ValueError(f"Missing keys: {required_keys - set(critic_output.keys())}")

            return critic_output
        except (json.JSONDecodeError, ValueError) as exc:
            print(f"MultiAgentSystem[critic]: Parse error — {exc}.")
            return {
                "decision": "REPLAN",
                "feedback": f"Critic returned invalid response: {response_str[:300]}",
                "success": False,
            }

    def route_task(self, task_description: str, available_agents: List[str]) -> str:
        """
        Invoca al Router (SmolLM3) para determinar el agente más adecuado.

        Returns:
            Nombre del agente seleccionado.
        """
        user_content = (
            f"Task: {task_description}\n\n"
            f"Available agents: {', '.join(available_agents)}\n\n"
            "Select the single best agent for this task. "
            "Respond ONLY with the agent name (e.g., 'planner', 'executor', 'critic')."
        )
        response = self._invoke_agent("router", user_content)
        # Limpiar la respuesta para obtener solo el nombre del agente
        agent_name = response.strip().lower().split()[0] if response.strip() else "executor"
        if agent_name not in available_agents:
            agent_name = "executor"
        return agent_name

    def reflect_on_goal(self, goal: str, history: str) -> str:
        """
        Usa el Critic para reflexionar sobre el progreso global hacia el objetivo.

        Returns:
            Texto con la reflexión del Critic.
        """
        user_content = (
            f"Goal: {goal}\n\n"
            f"Execution History:\n{history}\n\n"
            "Reflect on the overall progress. Is the goal being achieved? "
            "What adjustments are needed? Be concise."
        )
        return self._invoke_agent("critic", user_content)

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------

    def get_agent_model(self, agent_name: str) -> str:
        """Devuelve el modelo asignado a un agente."""
        return self.ollama_client.get_model_for_agent(agent_name)

    def agent_summary(self) -> str:
        """Devuelve un resumen de los agentes y sus modelos."""
        return self.ollama_client.agent_model_summary()
