"""
OllamaClient — Cliente Ollama con modelos específicos por agente
================================================================
Modelos asignados:
  - Planner / Orquestador : qwen3:4b  (Qwen3-4B-Instruct abliterate)
  - Executor              : qwen3:4b  (misma base, prompt diferenciado)
  - Critic / Verifier     : gemma3:4b (Gemma-3-4B-IT Heretic QAT)
  - Router / Pre-procesador: smollm3:3b (SmolLM3-3B-Instruct HuggingFaceTB)

Cada agente tiene su propio namespace de memoria en PersistentStateManager.
"""

import ollama
from typing import Dict, Any, List, Optional


# ---------------------------------------------------------------------------
# Mapa canónico de modelos por agente
# ---------------------------------------------------------------------------

AGENT_MODELS: Dict[str, str] = {
    # Planner: Qwen3-4B-Instruct (variante abliterate / thinking)
    "planner":  "qwen3:4b",
    # Executor: mismo Qwen3-4B-Instruct abliterate
    "executor": "qwen3:4b",
    # Critic / Verifier: Gemma-3-4B-IT Heretic (DavidAU QAT variant)
    "critic":   "gemma3:4b",
    # Router / Pre-procesador: SmolLM3-3B-Instruct (HuggingFaceTB uncensored)
    "router":   "smollm3:3b",
    # Conversational: Qwen2.5-14B-Instruct (Capa de refinamiento de prompt)
    "conversational": "qwen2.5:14b",
}

# Alias alternativos aceptados (nombres que el usuario puede pasar)
_MODEL_ALIASES: Dict[str, str] = {
    # Planner aliases
    "qwen:4b-chat":                     "qwen3:4b",
    "qwen3-4b":                         "qwen3:4b",
    "qwen3:4b-instruct":                "qwen3:4b",
    # Conversational aliases
    "qwen2.5:14b":                      "qwen2.5:14b",
    "qwen2.5-14b":                      "qwen2.5:14b",
    "qwen2.5:14b-instruct":             "qwen2.5:14b",
    # Critic aliases
    "gemma:2b-it":                      "gemma3:4b",
    "gemma3-4b":                        "gemma3:4b",
    "gemma3:4b-it":                     "gemma3:4b",
    # Router aliases
    "smol-lm:3b-chat":                  "smollm3:3b",
    "smollm3-3b":                       "smollm3:3b",
    "huggingfacetb/smollm3-3b-instruct:latest": "smollm3:3b",
}


def resolve_model(model: str) -> str:
    """Resuelve un alias o nombre genérico al nombre canónico del modelo."""
    return _MODEL_ALIASES.get(model, model)


# ---------------------------------------------------------------------------
# OllamaClient
# ---------------------------------------------------------------------------

class OllamaClient:
    """
    Cliente para interactuar con el servidor Ollama.

    Características:
    - Mapa explícito de agentes → modelos específicos.
    - Pull lazy (solo cuando se necesita, no en el constructor).
    - Métodos generate() y chat() con resolución de alias.
    - Soporte para memoria dedicada por agente (namespace en PersistentStateManager).
    """

    def __init__(self, host: str = "http://localhost:11434", auto_pull: bool = False):
        self.host = host
        self.models = dict(AGENT_MODELS)  # copia mutable
        self._pulled: set = set()

        if auto_pull:
            self._pull_all_models()

    # ------------------------------------------------------------------
    # Gestión de modelos
    # ------------------------------------------------------------------

    def _pull_model(self, model: str):
        """Descarga un modelo si aún no ha sido descargado en esta sesión."""
        canonical = resolve_model(model)
        if canonical not in self._pulled:
            print(f"OllamaClient: Intentando descargar modelo '{canonical}'...")
            try:
                # Comprobar primero si Ollama está accesible
                import httpx
                try:
                    httpx.get(self.host, timeout=2.0)
                except Exception:
                    print(f"OllamaClient: Error de conexión con Ollama en {self.host}. Asegúrate de que Ollama esté ejecutándose.")
                    return

                ollama.pull(canonical)
                self._pulled.add(canonical)
                print(f"OllamaClient: Modelo '{canonical}' listo.")
            except Exception as exc:
                print(f"OllamaClient: Advertencia — no se pudo descargar '{canonical}': {exc}")

    def _pull_all_models(self):
        """Descarga todos los modelos de agentes registrados."""
        for model in set(self.models.values()):
            self._pull_model(model)

    def get_model_for_agent(self, agent_name: str) -> str:
        """Devuelve el modelo canónico asignado a un agente."""
        return self.models.get(agent_name, self.models["executor"])

    def set_model_for_agent(self, agent_name: str, model: str):
        """Permite sobreescribir el modelo de un agente en tiempo de ejecución."""
        self.models[agent_name] = resolve_model(model)
        print(f"OllamaClient: Agent '{agent_name}' → model '{self.models[agent_name]}'")

    # ------------------------------------------------------------------
    # Generación de texto
    # ------------------------------------------------------------------

    def generate(
        self,
        model: str,
        prompt: str,
        options: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> str:
        """
        Genera una respuesta de texto del modelo especificado.
        """
        canonical = resolve_model(model)
        self._pull_model(canonical)
        try:
            params: Dict[str, Any] = {"model": canonical, "prompt": prompt}
            if options:
                params["options"] = options
            params.update(kwargs)
            response = ollama.generate(**params)
            return response["response"]
        except Exception as exc:
            # Error de conexión más limpio
            if "Connection" in str(exc) or "failed to connect" in str(exc).lower():
                msg = f"No se pudo conectar con Ollama ({self.host}). Por favor verifica que esté iniciado."
            else:
                msg = f"Error generando desde '{canonical}': {exc}"
            print(f"OllamaClient: {msg}")
            return f"Error: {msg}"

    def chat(
        self,
        model: str,
        messages: List[Dict[str, str]],
        options: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> str:
        """
        Genera una respuesta de chat del modelo especificado.
        """
        canonical = resolve_model(model)
        self._pull_model(canonical)
        try:
            params: Dict[str, Any] = {"model": canonical, "messages": messages}
            if options:
                params["options"] = options
            params.update(kwargs)
            response = ollama.chat(**params)
            return response["message"]["content"]
        except Exception as exc:
            # Error de conexión más limpio
            if "Connection" in str(exc) or "failed to connect" in str(exc).lower():
                msg = f"No se pudo conectar con Ollama ({self.host}). Por favor verifica que esté iniciado."
            else:
                msg = f"Error en chat con '{canonical}': {exc}"
            print(f"OllamaClient: {msg}")
            return f"Error: {msg}"

    def generate_for_agent(
        self,
        agent_name: str,
        prompt: str,
        options: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> str:
        """
        Genera texto usando el modelo asignado a un agente específico.
        Método de conveniencia para MultiAgentSystem y TaskDivider.
        """
        model = self.get_model_for_agent(agent_name)
        return self.generate(model, prompt, options=options, **kwargs)

    def chat_for_agent(
        self,
        agent_name: str,
        messages: List[Dict[str, str]],
        options: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> str:
        """
        Genera una respuesta de chat usando el modelo asignado a un agente específico.
        """
        model = self.get_model_for_agent(agent_name)
        return self.chat(model, messages, options=options, **kwargs)

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------

    def list_models(self) -> List[str]:
        """Lista los modelos disponibles en el servidor Ollama."""
        try:
            result = ollama.list()
            return [m["name"] for m in result.get("models", [])]
        except Exception as exc:
            print(f"OllamaClient: Error listing models: {exc}")
            return []

    def is_model_available(self, model: str) -> bool:
        """Comprueba si un modelo está disponible localmente."""
        canonical = resolve_model(model)
        return canonical in self.list_models()

    def agent_model_summary(self) -> str:
        """Devuelve un resumen legible de los modelos asignados por agente."""
        lines = ["OllamaClient — Modelos por agente:"]
        for agent, model in self.models.items():
            lines.append(f"  {agent:10s} → {model}")
        return "\n".join(lines)
