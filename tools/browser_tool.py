import asyncio
from typing import Dict, Any, Optional
from tools.base import BaseTool, ToolSchema
from browser.browser_automation import BrowserAutomation


class BrowserTool(BaseTool):
    """
    Herramienta para automatización de navegador integrada con el AgentLoop.
    Proporciona acceso a funcionalidades de navegación, captura y login.
    """
    
    name: str = "browser_tool"
    description: str = "Automatiza interacciones del navegador: navegación, clics, escritura, capturas y login."
    tool_type: str = "workflow"

    def __init__(self, **data):
        """Inicializa la herramienta del navegador."""
        super().__init__(**data)
        # Usar object.__setattr__ para evitar conflictos con Pydantic
        object.__setattr__(self, '_browser', BrowserAutomation(headless=True))
        self._setup_schemas()
    
    def _setup_schemas(self):
        """Configura los esquemas de entrada y salida."""
        self.input_schema = {
            "name": "browser_action",
            "description": "Acción a realizar en el navegador",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "description": "Tipo de acción: navigate, click, type, screenshot, get_text, login, etc."
                    },
                    "url": {
                        "type": "string",
                        "description": "URL para navegación (requerido para 'navigate')"
                    },
                    "selector": {
                        "type": "string",
                        "description": "Selector CSS del elemento (requerido para click, type, etc.)"
                    },
                    "text": {
                        "type": "string",
                        "description": "Texto a escribir (requerido para 'type')"
                    },
                    "username": {
                        "type": "string",
                        "description": "Usuario para login"
                    },
                    "password": {
                        "type": "string",
                        "description": "Contraseña para login"
                    },
                    "username_selector": {
                        "type": "string",
                        "description": "Selector del campo de usuario para login"
                    },
                    "password_selector": {
                        "type": "string",
                        "description": "Selector del campo de contraseña para login"
                    },
                    "submit_selector": {
                        "type": "string",
                        "description": "Selector del botón de envío para login"
                    }
                },
                "required": ["action"]
            }
        }
        self.output_schema = {
            "type": "object",
            "properties": {
                "success": {"type": "boolean"},
                "result": {"type": "string"},
                "data": {"type": "object"}
            }
        }
    
    async def execute(self, **kwargs) -> Dict[str, Any]:
        """
        Ejecuta una acción del navegador.
        
        Args:
            **kwargs: Parámetros de la acción (action, url, selector, etc.)
            
        Returns:
            Diccionario con el resultado de la acción
        """
        action = kwargs.get("action")
        
        if not action:
            return {
                "success": False,
                "result": "Acción no especificada",
                "error": "El parámetro 'action' es requerido"
            }
        
        try:
            if action == "navigate":
                url = kwargs.get("url")
                if not url:
                    return {"success": False, "result": "URL requerida para navegación"}
                return await self._browser.navigate(url)
            
            elif action == "click":
                selector = kwargs.get("selector")
                if not selector:
                    return {"success": False, "result": "Selector requerido para clic"}
                return await self._browser.click(selector)
            
            elif action == "type":
                selector = kwargs.get("selector")
                text = kwargs.get("text")
                if not selector or text is None:
                    return {"success": False, "result": "Selector y texto requeridos para escribir"}
                return await self._browser.type(selector, text)
            
            elif action == "screenshot":
                path = kwargs.get("path", "screenshot.png")
                return await self._browser.screenshot(path)
            
            elif action == "get_text":
                selector = kwargs.get("selector")
                if not selector:
                    return {"success": False, "result": "Selector requerido para obtener texto"}
                return await self._browser.get_text(selector)
            
            elif action == "login":
                return await self._browser.login(
                    kwargs.get("url"),
                    kwargs.get("username"),
                    kwargs.get("password"),
                    kwargs.get("username_selector"),
                    kwargs.get("password_selector"),
                    kwargs.get("submit_selector")
                )
            
            elif action == "close":
                await self._browser.close()
                return {"success": True, "result": "Navegador cerrado"}
            
            else:
                return {"success": False, "result": f"Acción desconocida: {action}"}
        
        except Exception as e:
            return {
                "success": False,
                "result": f"Error ejecutando acción {action}",
                "error": str(e)
            }
