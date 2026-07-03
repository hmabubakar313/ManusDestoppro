"""
LaunchApp Tool — Lanzador de Aplicaciones Locales (Host Mode)
=============================================================
Lanza aplicaciones del sistema usando subprocess o pyautogui.
Solo disponible en modo host (HOST_MODE=true).

Requiere aprobación explícita del PermissionManager antes de ejecutar.
"""

import asyncio
import os
import subprocess
import shutil
import signal
from typing import Any, Dict, List, Optional, ClassVar
from pydantic import ConfigDict
from tools.base import BaseTool


class LaunchAppTool(BaseTool):
    """
    Herramienta para lanzar aplicaciones locales en el sistema del usuario.

    Solo funciona en HOST_MODE. Requiere permiso explícito del usuario.

    Acciones soportadas:
    - launch: Lanza una aplicación por nombre o ruta.
    - run_command: Ejecuta un comando de shell con captura de output.
    - kill: Termina un proceso por PID o nombre.
    - list_processes: Lista los procesos en ejecución lanzados por el agente.
    """

    name: str = "launch_app"
    description: str = (
        "Lanza aplicaciones locales, ejecuta comandos de shell y gestiona procesos. "
        "Solo disponible en modo host. Requiere aprobación del usuario."
    )
    tool_type: str = "workflow"
    permission_manager: Any = None

    model_config = ConfigDict(arbitrary_types_allowed=True)

    # Aplicaciones permitidas por defecto (lista blanca)
    ALLOWED_APPS: ClassVar[set] = {
        "firefox", "chromium", "chromium-browser", "google-chrome",
        "code", "vscode", "gedit", "nano", "vim",
        "terminal", "xterm", "gnome-terminal",
        "python3", "python", "node", "npm",
        "git", "curl", "wget",
        "nautilus", "thunar", "dolphin", # gestores de archivos
        "vlc", "mpv", "rhythmbox", # multimedia
        "libreoffice", "calc", "writer", # ofimática
    }

    # Comandos peligrosos bloqueados
    BLOCKED_COMMANDS: ClassVar[set] = {
        "rm -rf /", "mkfs", "dd if=", ":(){ :|:& };:",
        "chmod 777 /", "chown root", "sudo rm",
        "mv /", "cp /dev/zero", "shred",
    }

    @property
    def _host_mode(self) -> bool:
        return os.environ.get("HOST_MODE", "false").lower() == "true"

    def __init__(self, **data):
        super().__init__(**data)
        # Usar object.__setattr__ para evitar conflictos con Pydantic
        object.__setattr__(self, '_running_processes', {})

    async def execute(self, action: str, **kwargs) -> Dict[str, Any]:
        """
        Ejecuta una acción de la herramienta.
        """
        if not self._host_mode:
            return {
                "success": False,
                "result": "LaunchApp solo está disponible en HOST_MODE. "
                          "Establece HOST_MODE=true en las variables de entorno.",
            }

        if action == "launch":
            return await self._launch(kwargs.get("app"), kwargs.get("args", []))
        elif action == "run_command":
            return await self._run_command(
                kwargs.get("command"),
                kwargs.get("timeout", 60),
                kwargs.get("capture_output", True),
            )
        elif action == "kill":
            return await self._kill_process(kwargs.get("pid"), kwargs.get("name"))
        elif action == "list_processes":
            return self._list_processes()
        else:
            return {"success": False, "result": f"Acción desconocida: {action}"}

    async def _launch(self, app: str, args: List[Any] = None) -> Dict[str, Any]:
        """Lanza una aplicación de forma asíncrona."""
        if not app:
            return {"success": False, "result": "Nombre de aplicación no especificado."}

        args = args or []
        app_base = os.path.basename(app).lower()
        
        # Solicitar permiso al usuario siempre para lanzar apps
        if self.permission_manager:
            granted = await self.permission_manager.request_user_permission(
                action_type="launch_app",
                resource=app,
                description=f"El agente quiere lanzar la aplicación: {app} {' '.join(map(str, args))}",
            )
            if not granted:
                return {"success": False, "result": f"Permiso denegado para lanzar: {app}"}

        # Verificar que la aplicación existe en el PATH
        app_path = shutil.which(app)
        if not app_path:
            return {"success": False, "result": f"Aplicación no encontrada en el sistema: {app}"}

        try:
            cmd = [app_path] + [str(a) for a in args]
            # Lanzar en un nuevo grupo de procesos para que sobreviva al agente si es necesario
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                close_fds=True
            )
            
            self._running_processes[process.pid] = {
                "app": app,
                "process": process,
                "cmd": " ".join(cmd)
            }
            
            return {
                "success": True,
                "result": f"Aplicación '{app}' lanzada correctamente con PID {process.pid}.",
                "data": {"pid": process.pid, "app": app}
            }
        except Exception as exc:
            return {"success": False, "result": f"Error crítico al lanzar '{app}': {exc}"}

    async def _run_command(self, command: str, timeout: int, capture_output: bool) -> Dict[str, Any]:
        """Ejecuta un comando de shell real."""
        if not command:
            return {"success": False, "result": "Comando vacío."}

        # Seguridad básica
        for blocked in self.BLOCKED_COMMANDS:
            if blocked in command:
                return {"success": False, "result": f"Comando bloqueado por seguridad: {blocked}"}

        if self.permission_manager:
            granted = await self.permission_manager.request_user_permission(
                action_type="run_command",
                resource=command[:100],
                description=f"El agente quiere ejecutar el comando: {command}",
            )
            if not granted:
                return {"success": False, "result": "Permiso denegado por el usuario."}

        try:
            process = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE if capture_output else asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE if capture_output else asyncio.subprocess.DEVNULL
            )
            
            try:
                stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
                return {
                    "success": process.returncode == 0,
                    "result": stdout.decode() if stdout else "Comando ejecutado.",
                    "data": {
                        "returncode": process.returncode,
                        "stdout": stdout.decode() if stdout else "",
                        "stderr": stderr.decode() if stderr else ""
                    }
                }
            except asyncio.TimeoutExpired:
                process.kill()
                return {"success": False, "result": f"Timeout tras {timeout}s."}
                
        except Exception as exc:
            return {"success": False, "result": f"Error de ejecución: {exc}"}

    async def _kill_process(self, pid: Optional[int], name: Optional[str]) -> Dict[str, Any]:
        """Termina procesos activos."""
        if pid:
            try:
                os.kill(pid, signal.SIGTERM)
                self._running_processes.pop(pid, None)
                return {"success": True, "result": f"Proceso {pid} terminado."}
            except ProcessLookupError:
                return {"success": False, "result": f"PID {pid} no encontrado."}
            except Exception as e:
                return {"success": False, "result": f"Error al terminar PID {pid}: {e}"}
        elif name:
            try:
                subprocess.run(["pkill", "-f", name], check=False)
                return {"success": True, "result": f"Procesos coincidentes con '{name}' terminados."}
            except Exception as e:
                return {"success": False, "result": f"Error al ejecutar pkill: {e}"}
        return {"success": False, "result": "Se requiere PID o nombre."}

    def _list_processes(self) -> Dict[str, Any]:
        """Lista procesos gestionados por el agente."""
        active = []
        for pid, info in list(self._running_processes.items()):
            poll = info["process"].poll()
            if poll is None:
                active.append({"pid": pid, "app": info["app"], "cmd": info["cmd"]})
            else:
                self._running_processes.pop(pid)
        
        return {
            "success": True,
            "result": f"Hay {len(active)} procesos activos gestionados.",
            "data": {"processes": active}
        }
