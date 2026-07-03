"""
StrategyEngine — Motor de Decisión Estratégica
===============================================
Decide el enfoque óptimo de ejecución para cada tarea:
  - CODE   : Ejecución de código Python dinámico (codeact)
  - TOOL   : Uso directo de herramientas registradas
  - HYBRID : Combinación de herramientas + código

Mejoras v5 (Iteración 5):
  - Detección explícita de cuándo usar launch_app y file_operations.
  - Heurísticas locales (sin LLM) para casos claros → más rápido y confiable.
  - Integración con el Planner para recomendar herramientas específicas.
  - Análisis de palabras clave extendido para tareas de archivos y apps.
  - Fallback robusto si el LLM no está disponible.
  - Documentación de cada decisión para trazabilidad.
"""

import json
from typing import Dict, Any, List, Optional, Tuple
from enum import Enum
from pydantic import BaseModel, Field

try:
    from core.ollama_client import OllamaClient
except ImportError:
    from core.ollama_client import OllamaClient

try:
    from tools.registry import ToolRegistry
except ImportError:
    from tools.registry import ToolRegistry

try:
    from memory.memory_layer import MemoryLayer
except ImportError:
    from memory.memory_layer import MemoryLayer


# ---------------------------------------------------------------------------
# Modelos de datos
# ---------------------------------------------------------------------------

class ExecutionStrategy(str, Enum):
    CODE = "code"
    TOOL = "tool"
    HYBRID = "hybrid"


class StrategyDecision(BaseModel):
    approach: ExecutionStrategy = Field(
        description="La estrategia de ejecución elegida: code, tool, o hybrid."
    )
    reasoning: str = Field(
        description="Explicación detallada de por qué se eligió esta estrategia."
    )
    confidence: float = Field(
        description="Puntuación de confianza (0.0 a 1.0) en la estrategia elegida."
    )
    suggested_tools: List[str] = Field(
        default_factory=list,
        description="Lista de herramientas a usar si la estrategia es tool o hybrid.",
    )
    primary_tool: Optional[str] = Field(
        default=None,
        description="La herramienta principal recomendada para esta tarea.",
    )
    tool_args_hint: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Argumentos sugeridos para la herramienta principal.",
    )


# ---------------------------------------------------------------------------
# Reglas heurísticas locales (sin LLM)
# ---------------------------------------------------------------------------

# Palabras clave → herramienta específica
_TOOL_KEYWORD_MAP: List[Tuple[List[str], str, str]] = [
    # (palabras_clave, nombre_herramienta, razón)
    (
        ["abrir", "lanzar", "ejecutar aplicación", "open app", "launch app",
         "iniciar app", "start app", "run app", "open browser", "abrir navegador",
         "abrir calculadora", "abrir terminal", "open terminal", "open calculator",
         "open notepad", "abrir bloc de notas"],
        "launch_app",
        "La tarea requiere lanzar o abrir una aplicación en el sistema.",
    ),
    (
        ["crear archivo", "escribir archivo", "guardar archivo", "create file",
         "write file", "save file", "leer archivo", "read file", "abrir archivo",
         "open file", "eliminar archivo", "delete file", "borrar archivo",
         "mover archivo", "move file", "copiar archivo", "copy file",
         "listar directorio", "list directory", "ls ", "mkdir", "crear carpeta",
         "create folder", "file operation", "operación de archivo",
         "archivo de texto", "text file", "csv", "json file"],
        "file_operations",
        "La tarea implica operaciones sobre el sistema de archivos.",
    ),
    (
        ["navegar a", "abrir url", "visitar", "browse to", "navigate to",
         "open url", "web page", "página web", "click en", "click on",
         "hacer clic", "screenshot web", "captura web", "scrape", "raspar web"],
        "browser",
        "La tarea requiere automatización del navegador web.",
    ),
    (
        ["descargar", "download", "http get", "http post", "api request",
         "llamada api", "fetch url", "request url", "curl", "wget"],
        "http_request",
        "La tarea requiere realizar peticiones HTTP.",
    ),
    (
        ["leer pdf", "read pdf", "leer documento", "read document",
         "extraer texto", "extract text", "parse file"],
        "file_reader",
        "La tarea requiere leer el contenido de un archivo.",
    ),
]

# Palabras clave que indican ejecución de código
_CODE_KEYWORDS = [
    "calcular", "calculate", "computar", "compute", "algoritmo", "algorithm",
    "procesar datos", "process data", "análisis", "analysis", "estadística",
    "statistics", "gráfico", "chart", "plot", "visualización", "visualization",
    "ordenar", "sort", "filtrar", "filter", "transformar", "transform",
    "ejecutar código", "run code", "python script", "script python",
    "función", "function", "clase", "class", "loop", "bucle",
    "machine learning", "ml", "deep learning", "neural network",
]


def _heuristic_strategy(
    task_description: str,
    available_tool_names: List[str],
) -> Optional[StrategyDecision]:
    """
    Aplica heurísticas locales para decidir la estrategia sin LLM.
    Devuelve None si no hay una heurística clara (el LLM debe decidir).
    """
    desc = task_description.lower()

    # 1. Verificar si hay una herramienta específica que coincida
    for keywords, tool_name, reason in _TOOL_KEYWORD_MAP:
        if tool_name not in available_tool_names:
            continue
        if any(kw in desc for kw in keywords):
            # Verificar si también necesita código (hybrid)
            needs_code = any(kw in desc for kw in _CODE_KEYWORDS)
            approach = ExecutionStrategy.HYBRID if needs_code else ExecutionStrategy.TOOL
            return StrategyDecision(
                approach=approach,
                reasoning=reason + (
                    " Además, se necesita procesamiento de código." if needs_code else ""
                ),
                confidence=0.90,
                suggested_tools=[tool_name] + (["codeact"] if needs_code else []),
                primary_tool=tool_name,
            )

    # 2. Verificar si es claramente una tarea de código puro
    code_matches = sum(1 for kw in _CODE_KEYWORDS if kw in desc)
    if code_matches >= 2:
        return StrategyDecision(
            approach=ExecutionStrategy.CODE,
            reasoning=(
                f"La tarea contiene {code_matches} indicadores de procesamiento "
                "computacional. Se recomienda ejecución de código."
            ),
            confidence=0.85,
            suggested_tools=["codeact"],
            primary_tool="codeact",
        )

    # 3. Sin heurística clara → delegar al LLM
    return None


# ---------------------------------------------------------------------------
# StrategyEngine
# ---------------------------------------------------------------------------

class StrategyEngine:
    """
    Motor de decisión estratégica del agente autónomo.

    Características v5:
    - Heurísticas locales para detección rápida de launch_app y file_operations.
    - LLM (Qwen3-4B vía Ollama) para casos ambiguos.
    - Integración directa con el Planner para recomendar herramientas.
    - Trazabilidad completa de cada decisión.
    - Fallback robusto si Ollama no está disponible.
    """

    def __init__(
        self,
        registry: ToolRegistry,
        memory: MemoryLayer,
        ollama_client: Optional[OllamaClient] = None,
    ):
        self.registry = registry
        self.memory = memory
        self.ollama_client = ollama_client or OllamaClient()
        # Modelo para estrategia: qwen3:4b (Planner/Executor)
        self.model = "qwen3:4b"

    async def decide_strategy(
        self,
        task_description: str,
        context: str = "",
        past_lessons: str = "",
    ) -> StrategyDecision:
        """
        Analiza la tarea y decide la estrategia óptima de ejecución.

        Proceso:
        1. Aplicar heurísticas locales (rápido, sin LLM).
        2. Si no hay heurística clara, consultar al LLM.
        3. Fallback a HYBRID si el LLM falla.
        """
        print(
            f"StrategyEngine: Analizando tarea — '{task_description[:60]}...'"
        )

        available_tools = self.registry.get_all_tools()
        available_tool_names = [t.name for t in available_tools]

        # --- Paso 1: Heurísticas locales ---
        heuristic_decision = _heuristic_strategy(task_description, available_tool_names)
        if heuristic_decision:
            print(
                f"StrategyEngine: Heurística → {heuristic_decision.approach.value} "
                f"(herramienta: {heuristic_decision.primary_tool}, "
                f"confianza: {heuristic_decision.confidence:.0%})"
            )
            # Guardar decisión en memoria para trazabilidad
            self._log_decision(task_description, heuristic_decision, source="heuristic")
            return heuristic_decision

        # --- Paso 2: Consultar LLM ---
        print(f"StrategyEngine: Sin heurística clara. Consultando {self.model}...")
        llm_decision = await self._decide_with_llm(
            task_description, context, past_lessons, available_tools
        )
        self._log_decision(task_description, llm_decision, source="llm")
        return llm_decision

    async def _decide_with_llm(
        self,
        task_description: str,
        context: str,
        past_lessons: str,
        available_tools: List[Any],
    ) -> StrategyDecision:
        """Consulta al LLM para decidir la estrategia."""
        tools_info = "\n".join(
            [f"- {t.name}: {t.description}" for t in available_tools]
        )

        system_prompt = (
            "Eres el Motor de Estrategia Principal de un agente autónomo.\n"
            "Tu misión es decidir la ESTRATEGIA ÓPTIMA de ejecución para una tarea.\n\n"
            "Estrategias disponibles:\n"
            "- 'code': Para lógica, cálculos, procesamiento de datos o razonamiento complejo.\n"
            "- 'tool': Para acciones directas como leer archivos, hacer peticiones, "
            "lanzar apps o llamadas API simples.\n"
            "- 'hybrid': Para tareas que necesitan obtener datos (tool) y procesarlos (code).\n\n"
            "REGLAS CRÍTICAS:\n"
            "1. Si la tarea menciona abrir/lanzar/ejecutar una aplicación → usa 'launch_app'.\n"
            "2. Si la tarea menciona crear/leer/escribir/eliminar/mover archivos → "
            "usa 'file_operations'.\n"
            "3. Si la tarea menciona navegar web/hacer clic/captura de pantalla web → "
            "usa 'browser'.\n"
            "4. Si la tarea menciona descargar/HTTP/API → usa 'http_request'.\n"
            "5. Para cálculos puros o algoritmos complejos → usa 'code' con 'codeact'.\n\n"
            "Considera las lecciones pasadas para evitar enfoques fallidos.\n\n"
            f"Herramientas disponibles:\n{tools_info}\n\n"
            "IMPORTANTE: Responde ÚNICAMENTE con un objeto JSON válido."
        )

        user_prompt = (
            f"Contexto:\n{context}\n\n"
            f"Lecciones pasadas:\n{past_lessons}\n\n"
            f"Tarea: {task_description}\n\n"
            "¿Cuál es la mejor estrategia? Proporciona la decisión en formato JSON."
        )

        try:
            response = self.ollama_client.generate(
                model=self.model,
                system_prompt=system_prompt,
                prompt=user_prompt,
                format="json",
            )
            data = json.loads(response)
            decision = StrategyDecision(**data)
            print(
                f"StrategyEngine: LLM → {decision.approach.value} "
                f"(confianza: {decision.confidence:.0%})"
            )
            return decision

        except Exception as exc:
            print(f"StrategyEngine: Error consultando LLM: {exc}. Usando HYBRID.")
            return StrategyDecision(
                approach=ExecutionStrategy.HYBRID,
                reasoning=f"Fallback a HYBRID por error en LLM: {exc}",
                confidence=0.5,
                suggested_tools=["codeact"],
                primary_tool="codeact",
            )

    def _log_decision(
        self,
        task: str,
        decision: StrategyDecision,
        source: str = "unknown",
    ):
        """Registra la decisión estratégica en memoria para trazabilidad."""
        try:
            self.memory.store_tool_usage(
                tool_name="strategy_engine",
                tool_args={"task": task[:100], "source": source},
                result={
                    "approach": decision.approach.value,
                    "primary_tool": decision.primary_tool,
                    "confidence": decision.confidence,
                    "reasoning": decision.reasoning[:200],
                },
            )
        except Exception:
            pass  # No fallar por errores de logging

    def get_tool_recommendation(
        self, task_description: str
    ) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
        """
        Devuelve la herramienta recomendada y sus argumentos sugeridos
        para una tarea, usando solo heurísticas locales (sin LLM).

        Útil para que el Planner consulte rápidamente sin esperar al LLM.
        """
        available_tool_names = [t.name for t in self.registry.get_all_tools()]
        decision = _heuristic_strategy(task_description, available_tool_names)
        if decision:
            return decision.primary_tool, decision.tool_args_hint
        return None, None

    def enrich_plan_with_tools(
        self, steps: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Enriquece los pasos de un plan con recomendaciones de herramientas.
        Útil para que el Planner mejore los pasos generados por el LLM.

        Para cada paso sin herramienta asignada, aplica heurísticas locales.
        """
        available_tool_names = [t.name for t in self.registry.get_all_tools()]
        enriched = []
        for step in steps:
            step_copy = dict(step)
            # Solo enriquecer si no tiene herramienta o tiene 'codeact' genérico
            if not step_copy.get("tool") or step_copy.get("tool") == "codeact":
                desc = step_copy.get("description", "")
                decision = _heuristic_strategy(desc, available_tool_names)
                if decision and decision.primary_tool:
                    step_copy["tool"] = decision.primary_tool
                    step_copy["_strategy_enriched"] = True
                    step_copy["_strategy_reasoning"] = decision.reasoning
            enriched.append(step_copy)
        return enriched
