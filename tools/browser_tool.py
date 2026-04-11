import asyncio
from typing import Dict, Any, Optional
from .base import BaseTool, ToolSchema
from ..browser.browser_automation import BrowserAutomation


class BrowserTool(BaseTool):
    """
    Herramienta para automatización de navegador integrada con el AgentLoop.
    Proporciona acceso a funcionalidades de navegación, captura y login.
    """
    
    def __init__(self):
        """Inicializa la herramienta del navegador."""
        super().__init__(
            name="browser_tool",
            description="Automatiza interacciones del navegador: navegación, clics, escritura, capturas y login.",
            tool_type="browser"
        )
        self.browser = BrowserAutomation(headless=True)
        self._setup_schemas()
    
    def _setup_schemas(self):
        """Configura los esquemas de entrada y salida."""
        self.input_schema = ToolSchema(
            name="browser_action",
            description="Acción a realizar en el navegador",
            parameters={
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
            },
            output_schema={
                "type": "object",
                "properties": {
                    "success": {"type": "boolean"},
                    "result": {"type": "string"},
                    "data": {"type": "object"}
                }
            }
        )
    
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
                    return {"success": False, "result": "URL no especificada"}
                
                success = await self.browser.navigate_to(url)
                return {
                    "success": success,
                    "result": f"Navegación a {url}: {'exitosa' if success else 'fallida'}",
                    "data": {"url": self.browser.state.current_url, "title": self.browser.state.title}
                }
            
            elif action == "click":
                selector = kwargs.get("selector")
                if not selector:
                    return {"success": False, "result": "Selector no especificado"}
                
                success = await self.browser.click(selector)
                return {
                    "success": success,
                    "result": f"Clic en {selector}: {'exitoso' if success else 'fallido'}"
                }
            
            elif action == "type":
                selector = kwargs.get("selector")
                text = kwargs.get("text")
                if not selector or not text:
                    return {"success": False, "result": "Selector o texto no especificado"}
                
                success = await self.browser.type_text(selector, text)
                return {
                    "success": success,
                    "result": f"Texto escrito en {selector}: {'exitoso' if success else 'fallido'}"
                }
            
            elif action == "screenshot":
                filename = kwargs.get("filename")
                filepath = await self.browser.take_screenshot(filename)
                return {
                    "success": filepath is not None,
                    "result": f"Captura guardada en {filepath}" if filepath else "Error al capturar",
                    "data": {"path": filepath}
                }
            
            elif action == "get_text":
                text = await self.browser.get_page_text()
                return {
                    "success": text is not None,
                    "result": "Texto obtenido exitosamente",
                    "data": {"text": text[:500] if text else ""}
                }
            
            elif action == "get_content":
                content = await self.browser.get_page_content()
                return {
                    "success": content is not None,
                    "result": "Contenido obtenido exitosamente",
                    "data": {"content_length": len(content) if content else 0}
                }
            
            elif action == "login":
                username = kwargs.get("username")
                password = kwargs.get("password")
                username_selector = kwargs.get("username_selector")
                password_selector = kwargs.get("password_selector")
                submit_selector = kwargs.get("submit_selector")
                
                if not all([username, password, username_selector, password_selector, submit_selector]):
                    return {"success": False, "result": "Parámetros de login incompletos"}
                
                success = await self.browser.login(
                    username_selector, password_selector, username, password, submit_selector
                )
                return {
                    "success": success,
                    "result": f"Login para {username}: {'exitoso' if success else 'fallido'}"
                }
            
            elif action == "wait_for_selector":
                selector = kwargs.get("selector")
                timeout = kwargs.get("timeout", 5000)
                if not selector:
                    return {"success": False, "result": "Selector no especificado"}
                
                success = await self.browser.wait_for_selector(selector, timeout)
                return {
                    "success": success,
                    "result": f"Elemento {selector}: {'encontrado' if success else 'no encontrado'}"
                }
            
            elif action == "find_elements":
                selector = kwargs.get("selector")
                if not selector:
                    return {"success": False, "result": "Selector no especificado"}
                
                elements = await self.browser.find_elements(selector)
                return {
                    "success": elements is not None,
                    "result": f"Elementos encontrados: {len(elements) if elements else 0}",
                    "data": {"elements": elements or []}
                }
            
            elif action == "close":
                success = await self.browser.close_browser()
                return {
                    "success": success,
                    "result": "Navegador cerrado exitosamente" if success else "Error al cerrar navegador"
                }
            
            else:
                return {
                    "success": False,
                    "result": f"Acción desconocida: {action}"
                }
        
        except Exception as e:
            return {
                "success": False,
                "result": f"Error ejecutando acción {action}",
                "error": str(e)
            }
