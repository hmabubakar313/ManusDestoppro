"""
ToolRegistry — Registro Central de Herramientas
================================================
Gestiona el registro y acceso a todas las herramientas disponibles.
Mantiene la API original y añade soporte para las nuevas herramientas locales:
  - file_operations (FileOperationsTool)
  - launch_app (LaunchAppTool)
  - system_tools (GPUDetector)
"""

from typing import Dict, List, Optional, Type, Any
from tools.base import BaseTool, ToolSchema


class ToolRegistry:
    """
    Registro central de herramientas del agente.

    Gestiona el registro dinámico y recuperación de herramientas.
    Compatible con la API original y extendido con auto-registro de nuevas tools.
    """

    def __init__(self, auto_register: bool = True):
        self._tools: Dict[str, BaseTool] = {}
        if auto_register:
            self._register_default_tools()

    # ------------------------------------------------------------------
    # API original (sin cambios)
    # ------------------------------------------------------------------

    def register_tool(self, tool_instance: BaseTool):
        """Registra una instancia de herramienta en el registro."""
        if not isinstance(tool_instance, BaseTool):
            raise TypeError("Only instances of BaseTool can be registered.")
        if tool_instance.name in self._tools:
            # Permitir re-registro (override) en lugar de lanzar excepción
            print(f"ToolRegistry: Sobreescribiendo herramienta '{tool_instance.name}'.")
        self._tools[tool_instance.name] = tool_instance

    def get_tool(self, name: str) -> Optional[BaseTool]:
        """Recupera una herramienta por nombre."""
        return self._tools.get(name)

    def get_all_tools(self) -> List[BaseTool]:
        """Recupera todas las herramientas registradas."""
        return list(self._tools.values())

    def get_tool_schemas(self) -> List[ToolSchema]:
        """Recupera los schemas de todas las herramientas registradas."""
        return [tool.get_schema() for tool in self._tools.values()]

    def to_langchain_tools(self) -> List[Dict]:
        """Convierte todas las herramientas al formato LangChain."""
        return [tool.to_langchain_format() for tool in self._tools.values()]

    # ------------------------------------------------------------------
    # Métodos adicionales
    # ------------------------------------------------------------------

    def register(self, tool_instance: BaseTool):
        """Alias de register_tool para compatibilidad con código nuevo."""
        self.register_tool(tool_instance)

    def list_tool_names(self) -> List[str]:
        """Devuelve los nombres de todas las herramientas registradas."""
        return list(self._tools.keys())

    def get_tools_info(self) -> List[Dict[str, str]]:
        """Devuelve información de todas las herramientas (nombre + descripción)."""
        return [
            {"name": t.name, "description": t.description}
            for t in self._tools.values()
        ]

    async def execute_tool(
        self, tool_name: str, action: str = "execute", **kwargs
    ) -> Dict[str, Any]:
        """
        Ejecuta una herramienta por nombre.

        Args:
            tool_name: Nombre de la herramienta.
            action: Acción a ejecutar.
            **kwargs: Argumentos de la acción.

        Returns:
            Resultado de la ejecución.
        """
        tool = self.get_tool(tool_name)
        if not tool:
            return {
                "success": False,
                "result": (
                    f"Herramienta '{tool_name}' no encontrada. "
                    f"Disponibles: {', '.join(self.list_tool_names())}"
                ),
            }
        try:
            return await tool.execute(action=action, **kwargs)
        except Exception as exc:
            return {
                "success": False,
                "result": f"Error ejecutando '{tool_name}.{action}': {exc}",
            }

    def summary(self) -> str:
        """Devuelve un resumen de las herramientas registradas."""
        lines = [f"ToolRegistry — {len(self._tools)} herramientas:"]
        for name, tool in self._tools.items():
            lines.append(f"  - {name}: {tool.description[:70]}")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Auto-registro de herramientas por defecto
    # ------------------------------------------------------------------

    def _register_default_tools(self):
        """Registra las herramientas disponibles por defecto."""
        default_tools = [
            ("tools.file_reader",       "FileReaderTool"),
            ("tools.http_request",      "HttpRequestTool"),
            ("tools.python_interpreter","PythonInterpreterTool"),
            ("tools.browser_tool",      "BrowserTool"),
            ("tools.system_tools",      "FileOperationsTool"),
            ("tools.launch_app",        "LaunchAppTool"),
        ]
        for module_path, class_name in default_tools:
            try:
                import importlib
                module = importlib.import_module(module_path)
                cls = getattr(module, class_name)
                # Intentar instanciar. Si requiere argumentos (como PythonInterpreterTool), 
                # se registrará manualmente más tarde en el AgentLoop.
                try:
                    self.register_tool(cls())
                except TypeError:
                    # Probablemente requiere argumentos, ignorar en auto-registro
                    pass
            except Exception as exc:
                print(f"ToolRegistry: No se pudo registrar {class_name}: {exc}")
