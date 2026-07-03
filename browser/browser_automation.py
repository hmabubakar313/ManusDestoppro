import asyncio
import base64
import json
from typing import Dict, Any, Optional, List, Tuple
from pathlib import Path
from datetime import datetime
from pydantic import BaseModel, Field

try:
    from playwright.async_api import async_playwright, Page, Browser, BrowserContext
except ImportError:
    raise ImportError("Playwright is required. Install with: pip install playwright")


class BrowserAction(BaseModel):
    """Modelo para acciones del navegador."""
    action_type: str = Field(description="Tipo de acción: click, type, navigate, screenshot, etc.")
    selector: Optional[str] = Field(default=None, description="Selector CSS o XPath para el elemento")
    text: Optional[str] = Field(default=None, description="Texto a escribir o buscar")
    url: Optional[str] = Field(default=None, description="URL para navegación")
    wait_time: int = Field(default=3000, description="Tiempo de espera en milisegundos")


class BrowserState(BaseModel):
    """Modelo para el estado del navegador."""
    current_url: str = Field(default="", description="URL actual")
    title: str = Field(default="", description="Título de la página")
    screenshot_path: Optional[str] = Field(default=None, description="Ruta de la última captura")
    last_action_result: Optional[str] = Field(default=None, description="Resultado de la última acción")
    is_logged_in: bool = Field(default=False, description="Estado de autenticación")


class BrowserAutomation:
    """
    Automatización de navegador real usando Playwright.
    Soporta visión (capturas), clics, escritura, navegación y login persistente.
    """
    
    def __init__(self, headless: bool = True, screenshots_dir: str = "./browser_screenshots"):
        """
        Inicializa la automatización del navegador.
        
        Args:
            headless: Ejecutar en modo headless (sin interfaz gráfica)
            screenshots_dir: Directorio para guardar capturas de pantalla
        """
        self.headless = headless
        self.screenshots_dir = Path(screenshots_dir)
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)
        
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self.state = BrowserState()
        self.action_history: List[Dict[str, Any]] = []
        self.is_connected = False
        
    async def launch_browser(self, headless: Optional[bool] = None) -> bool:
        """
        Lanza una instancia del navegador.
        
        Args:
            headless: Sobrescribir configuración de headless
            
        Returns:
            True si se lanzó exitosamente, False en caso contrario
        """
        try:
            headless = headless if headless is not None else self.headless
            playwright = await async_playwright().start()
            self.browser = await playwright.chromium.launch(headless=headless)
            self.is_connected = True
            print(f"BrowserAutomation: Navegador lanzado (headless={headless})")
            return True
        except Exception as e:
            print(f"BrowserAutomation: Error al lanzar navegador: {e}")
            return False
    
    async def create_context(self, user_data_dir: Optional[str] = None) -> bool:
        """
        Crea un contexto de navegador con soporte para persistencia de login.
        
        Args:
            user_data_dir: Directorio para almacenar datos de usuario (cookies, etc.)
            
        Returns:
            True si se creó exitosamente
        """
        try:
            if not self.browser:
                await self.launch_browser()
            
            context_args = {}
            if user_data_dir:
                context_args["user_data_dir"] = user_data_dir
            
            self.context = await self.browser.new_context(**context_args)
            self.page = await self.context.new_page()
            
            # Configurar viewport
            await self.page.set_viewport_size({"width": 1280, "height": 720})
            
            print("BrowserAutomation: Contexto de navegador creado")
            return True
        except Exception as e:
            print(f"BrowserAutomation: Error al crear contexto: {e}")
            return False
    
    async def navigate_to(self, url: str, wait_until: str = "networkidle") -> bool:
        """
        Navega a una URL específica.
        
        Args:
            url: URL a navegar
            wait_until: Esperar hasta 'load', 'domcontentloaded' o 'networkidle'
            
        Returns:
            True si la navegación fue exitosa
        """
        try:
            if not self.page:
                await self.create_context()
            
            await self.page.goto(url, wait_until=wait_until)
            self.state.current_url = url
            self.state.title = await self.page.title()
            
            self._record_action("navigate", {"url": url})
            print(f"BrowserAutomation: Navegado a {url}")
            return True
        except Exception as e:
            print(f"BrowserAutomation: Error al navegar a {url}: {e}")
            self.state.last_action_result = str(e)
            return False
    
    async def click(self, selector: str, button: str = "left") -> bool:
        """
        Hace clic en un elemento.
        
        Args:
            selector: Selector CSS del elemento
            button: Botón del ratón ('left', 'right', 'middle')
            
        Returns:
            True si el clic fue exitoso
        """
        try:
            if not self.page:
                raise RuntimeError("No hay página activa")
            
            await self.page.click(selector, button=button)
            self._record_action("click", {"selector": selector, "button": button})
            print(f"BrowserAutomation: Clic en {selector}")
            return True
        except Exception as e:
            print(f"BrowserAutomation: Error al hacer clic en {selector}: {e}")
            self.state.last_action_result = str(e)
            return False
    
    async def type_text(self, selector: str, text: str, delay: int = 50) -> bool:
        """
        Escribe texto en un elemento.
        
        Args:
            selector: Selector CSS del elemento
            text: Texto a escribir
            delay: Retraso entre caracteres en ms
            
        Returns:
            True si la escritura fue exitosa
        """
        try:
            if not self.page:
                raise RuntimeError("No hay página activa")
            
            await self.page.fill(selector, text)
            self._record_action("type", {"selector": selector, "text": text[:50] + "..." if len(text) > 50 else text})
            print(f"BrowserAutomation: Texto escrito en {selector}")
            return True
        except Exception as e:
            print(f"BrowserAutomation: Error al escribir en {selector}: {e}")
            self.state.last_action_result = str(e)
            return False
    
    async def take_screenshot(self, filename: Optional[str] = None) -> Optional[str]:
        """
        Captura una pantalla de la página actual.
        
        Args:
            filename: Nombre del archivo (sin extensión). Si es None, genera uno automático.
            
        Returns:
            Ruta del archivo de captura o None si falló
        """
        try:
            if not self.page:
                raise RuntimeError("No hay página activa")
            
            if filename is None:
                filename = f"screenshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            
            filepath = self.screenshots_dir / f"{filename}.png"
            await self.page.screenshot(path=str(filepath))
            
            self.state.screenshot_path = str(filepath)
            self._record_action("screenshot", {"path": str(filepath)})
            print(f"BrowserAutomation: Captura guardada en {filepath}")
            return str(filepath)
        except Exception as e:
            print(f"BrowserAutomation: Error al capturar pantalla: {e}")
            return None
    
    async def get_screenshot_base64(self) -> Optional[str]:
        """
        Obtiene una captura de pantalla en formato base64.
        
        Returns:
            String base64 de la captura o None si falló
        """
        try:
            if not self.page:
                raise RuntimeError("No hay página activa")
            
            screenshot_bytes = await self.page.screenshot()
            return base64.b64encode(screenshot_bytes).decode('utf-8')
        except Exception as e:
            print(f"BrowserAutomation: Error al obtener captura en base64: {e}")
            return None
    
    async def get_page_content(self) -> Optional[str]:
        """
        Obtiene el contenido HTML de la página actual.
        
        Returns:
            HTML de la página o None si falló
        """
        try:
            if not self.page:
                raise RuntimeError("No hay página activa")
            
            return await self.page.content()
        except Exception as e:
            print(f"BrowserAutomation: Error al obtener contenido: {e}")
            return None
    
    async def get_page_text(self) -> Optional[str]:
        """
        Obtiene el texto visible de la página actual.
        
        Returns:
            Texto de la página o None si falló
        """
        try:
            if not self.page:
                raise RuntimeError("No hay página activa")
            
            return await self.page.evaluate("() => document.body.innerText")
        except Exception as e:
            print(f"BrowserAutomation: Error al obtener texto: {e}")
            return None
    
    async def find_elements(self, selector: str) -> Optional[List[str]]:
        """
        Encuentra todos los elementos que coinciden con un selector.
        
        Args:
            selector: Selector CSS
            
        Returns:
            Lista de textos de los elementos o None si falló
        """
        try:
            if not self.page:
                raise RuntimeError("No hay página activa")
            
            elements = await self.page.query_selector_all(selector)
            texts = []
            for element in elements:
                text = await element.text_content()
                if text:
                    texts.append(text.strip())
            
            return texts
        except Exception as e:
            print(f"BrowserAutomation: Error al buscar elementos: {e}")
            return None
    
    async def wait_for_selector(self, selector: str, timeout: int = 5000) -> bool:
        """
        Espera a que un elemento esté presente en la página.
        
        Args:
            selector: Selector CSS
            timeout: Tiempo máximo de espera en ms
            
        Returns:
            True si el elemento apareció, False si se agotó el tiempo
        """
        try:
            if not self.page:
                raise RuntimeError("No hay página activa")
            
            await self.page.wait_for_selector(selector, timeout=timeout)
            return True
        except Exception as e:
            print(f"BrowserAutomation: Tiempo de espera agotado para {selector}: {e}")
            return False
    
    async def wait_for_navigation(self, timeout: int = 30000) -> bool:
        """
        Espera a que ocurra una navegación.
        
        Args:
            timeout: Tiempo máximo de espera en ms
            
        Returns:
            True si ocurrió navegación
        """
        try:
            if not self.page:
                raise RuntimeError("No hay página activa")
            
            await self.page.wait_for_load_state("networkidle", timeout=timeout)
            self.state.current_url = self.page.url
            self.state.title = await self.page.title()
            return True
        except Exception as e:
            print(f"BrowserAutomation: Error esperando navegación: {e}")
            return False
    
    async def execute_script(self, script: str, *args) -> Any:
        """
        Ejecuta JavaScript en el contexto de la página.
        
        Args:
            script: Código JavaScript a ejecutar
            *args: Argumentos para pasar al script
            
        Returns:
            Resultado del script o None si falló
        """
        try:
            if not self.page:
                raise RuntimeError("No hay página activa")
            
            result = await self.page.evaluate(script, args)
            self._record_action("execute_script", {"script": script[:100]})
            return result
        except Exception as e:
            print(f"BrowserAutomation: Error ejecutando script: {e}")
            return None
    
    async def login(self, username_selector: str, password_selector: str, 
                   username: str, password: str, submit_selector: str) -> bool:
        """
        Realiza un login en la página.
        
        Args:
            username_selector: Selector del campo de usuario
            password_selector: Selector del campo de contraseña
            username: Nombre de usuario
            password: Contraseña
            submit_selector: Selector del botón de envío
            
        Returns:
            True si el login fue exitoso
        """
        try:
            if not self.page:
                raise RuntimeError("No hay página activa")
            
            # Llenar usuario
            await self.type_text(username_selector, username)
            
            # Llenar contraseña
            await self.type_text(password_selector, password)
            
            # Hacer clic en enviar
            await self.click(submit_selector)
            
            # Esperar a que se complete la navegación
            await self.wait_for_navigation()
            
            self.state.is_logged_in = True
            self._record_action("login", {"username": username})
            print(f"BrowserAutomation: Login exitoso para {username}")
            return True
        except Exception as e:
            print(f"BrowserAutomation: Error durante login: {e}")
            self.state.last_action_result = str(e)
            return False
    
    async def close_browser(self) -> bool:
        """
        Cierra el navegador y libera recursos.
        
        Returns:
            True si se cerró exitosamente
        """
        try:
            if self.context:
                await self.context.close()
            if self.browser:
                await self.browser.close()
            
            self.is_connected = False
            print("BrowserAutomation: Navegador cerrado")
            return True
        except Exception as e:
            print(f"BrowserAutomation: Error al cerrar navegador: {e}")
            return False
    
    def _record_action(self, action_type: str, details: Dict[str, Any]) -> None:
        """Registra una acción en el historial."""
        self.action_history.append({
            "timestamp": datetime.now().isoformat(),
            "action": action_type,
            "details": details
        })
    
    def get_action_history(self) -> List[Dict[str, Any]]:
        """Retorna el historial de acciones."""
        return self.action_history
    
    def get_state(self) -> BrowserState:
        """Retorna el estado actual del navegador."""
        return self.state
