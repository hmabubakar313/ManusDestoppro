"""
PermissionManager — Gestor de Permisos Interactivo
===================================================
Soporta tres modos de operación:
  - CLI: solicita confirmación por consola (modo legacy).
  - Chainlit: envía un mensaje con botones Approve/Deny y espera respuesta.
  - Auto: permite todo automáticamente (para testing/modo headless).

Persiste decisiones en JSON (rápido) y SQLite (historial completo).
"""

import asyncio
import json
import sqlite3
import os
from enum import Enum
from pathlib import Path
from typing import Optional, Dict, Any, Callable, Awaitable
from datetime import datetime


def _default_permissions_path() -> str:
    """Devuelve la ruta de permisos configurable vía env var, sin hardcoding."""
    return os.environ.get(
        "MANUS_DATA_PATH",
        str(Path.home() / "ManusDesktopPro" / "data"),
    )


class PermissionStatus(Enum):
    ASK_ONCE = "ASK_ONCE"
    ALLOW_ALWAYS = "ALLOW_ALWAYS"
    DENY = "DENY"


class UIMode(Enum):
    CLI = "cli"
    CHAINLIT = "chainlit"
    AUTO = "auto"


class PermissionManager:
    """
    Gestor centralizado de permisos para acciones críticas del agente.

    Modos:
    - CLI: solicita confirmación por consola.
    - Chainlit: envía botones Approve/Deny a través de un callback async.
    - Auto: permite todo automáticamente (útil para testing).

    Persiste decisiones en JSON y SQLite para historial completo.
    """

    def __init__(
        self,
        base_path: str = "",
        ui_mode: UIMode = UIMode.CLI,
    ):
        if not base_path:
            base_path = _default_permissions_path()
        self.base_path = base_path
        self.ui_mode = ui_mode
        os.makedirs(self.base_path, exist_ok=True)
        self.json_path = os.path.join(self.base_path, "permissions.json")
        self.db_path = os.path.join(self.base_path, "permissions_history.db")
        self._init_db()
        self.permissions = self._load_permissions()

        # Callback para modo Chainlit: async fn(action, resource, description) -> bool
        self._chainlit_callback: Optional[Callable[[str, str, str], Awaitable[bool]]] = None

        # Cola de eventos para sincronización con UI
        self._pending_requests: Dict[str, asyncio.Event] = {}
        self._pending_results: Dict[str, bool] = {}

    # ------------------------------------------------------------------
    # Configuración del modo Chainlit
    # ------------------------------------------------------------------

    def set_chainlit_callback(
        self,
        callback: Callable[[str, str, str], Awaitable[bool]],
    ):
        """
        Registra el callback async que se invocará para solicitar permisos en Chainlit.

        El callback recibe (action_type, resource, description) y debe devolver
        True (aprobado) o False (denegado).

        Ejemplo en app.py de Chainlit:
            permission_manager.set_chainlit_callback(ask_user_permission)
        """
        self._chainlit_callback = callback
        self.ui_mode = UIMode.CHAINLIT
        print("PermissionManager: Modo Chainlit activado.")

    def set_ui_mode(self, mode: UIMode):
        """Cambia el modo de UI en tiempo de ejecución."""
        self.ui_mode = mode
        print(f"PermissionManager: Modo UI → {mode.value}")

    # ------------------------------------------------------------------
    # Persistencia
    # ------------------------------------------------------------------

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS permission_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action_type TEXT,
                    resource TEXT,
                    status TEXT,
                    granted INTEGER,
                    timestamp DATETIME
                )
            """)

    def _load_permissions(self) -> Dict[str, str]:
        if os.path.exists(self.json_path):
            try:
                with open(self.json_path, "r") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    def _save_permissions(self):
        with open(self.json_path, "w") as f:
            json.dump(self.permissions, f, indent=4)

    def _log_history(
        self,
        action_type: str,
        resource: str,
        status: PermissionStatus,
        granted: bool,
    ):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO permission_history "
                "(action_type, resource, status, granted, timestamp) VALUES (?, ?, ?, ?, ?)",
                (
                    action_type,
                    resource,
                    status.value,
                    1 if granted else 0,
                    datetime.now().isoformat(),
                ),
            )

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------

    def check_permission(self, action_type: str, resource: str) -> PermissionStatus:
        """Consulta el estado de permiso para una acción y recurso."""
        key = f"{action_type}:{resource}"
        status_str = self.permissions.get(key, PermissionStatus.ASK_ONCE.value)
        return PermissionStatus(status_str)

    def update_permission(
        self,
        action_type: str,
        resource: str,
        status: PermissionStatus,
    ):
        """Actualiza y persiste el estado de un permiso."""
        key = f"{action_type}:{resource}"
        self.permissions[key] = status.value
        self._save_permissions()
        self._log_history(action_type, resource, status, granted=status != PermissionStatus.DENY)

    async def request_user_permission(
        self,
        action_type: str,
        resource: str,
        description: str,
    ) -> bool:
        """
        Solicita permiso al usuario para una acción crítica.

        Comportamiento según ui_mode:
        - AUTO: siempre devuelve True.
        - CLI: solicita confirmación por consola.
        - CHAINLIT: invoca el callback async registrado.

        Returns:
            True si el usuario aprueba, False si deniega.
        """
        status = self.check_permission(action_type, resource)

        # Permisos ya decididos
        if status == PermissionStatus.ALLOW_ALWAYS:
            self._log_history(action_type, resource, status, granted=True)
            return True
        if status == PermissionStatus.DENY:
            self._log_history(action_type, resource, status, granted=False)
            return False

        # Modo AUTO
        if self.ui_mode == UIMode.AUTO:
            print(f"[PERMISSION AUTO-APPROVED] {action_type} on {resource}")
            self._log_history(action_type, resource, status, granted=True)
            return True

        # Modo CHAINLIT
        if self.ui_mode == UIMode.CHAINLIT and self._chainlit_callback:
            try:
                granted = await self._chainlit_callback(action_type, resource, description)
                self._log_history(action_type, resource, status, granted=granted)
                return granted
            except Exception as exc:
                print(f"PermissionManager: Chainlit callback error — {exc}. Denegando.")
                return False

        # Modo CLI (fallback)
        return await self._ask_cli(action_type, resource, description, status)

    async def _ask_cli(
        self,
        action_type: str,
        resource: str,
        description: str,
        status: PermissionStatus,
    ) -> bool:
        """Solicita permiso por consola de forma asíncrona."""
        print("\n" + "=" * 60)
        print(f"[PERMISO REQUERIDO]")
        print(f"  Acción  : {action_type}")
        print(f"  Recurso : {resource}")
        print(f"  Detalle : {description}")
        print("=" * 60)
        print("  [A] Aprobar una vez")
        print("  [S] Aprobar siempre")
        print("  [D] Denegar")
        print("  [N] Denegar siempre")

        # Ejecutar input en un hilo para no bloquear el event loop
        loop = asyncio.get_event_loop()
        try:
            choice = await loop.run_in_executor(
                None, lambda: input("  Selección [A/S/D/N]: ").strip().upper()
            )
        except Exception:
            choice = "A"

        if choice == "S":
            self.update_permission(action_type, resource, PermissionStatus.ALLOW_ALWAYS)
            return True
        elif choice == "N":
            self.update_permission(action_type, resource, PermissionStatus.DENY)
            return False
        elif choice == "D":
            self._log_history(action_type, resource, status, granted=False)
            return False
        else:
            # Por defecto: aprobar una vez
            self._log_history(action_type, resource, status, granted=True)
            return True

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------

    def get_permission_history(self, limit: int = 50) -> list:
        """Recupera el historial de permisos."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                "SELECT action_type, resource, status, granted, timestamp "
                "FROM permission_history ORDER BY timestamp DESC LIMIT ?",
                (limit,),
            )
            rows = cursor.fetchall()
        return [
            {
                "action_type": r[0],
                "resource": r[1],
                "status": r[2],
                "granted": bool(r[3]),
                "timestamp": r[4],
            }
            for r in rows
        ]

    def reset_permissions(self):
        """Elimina todos los permisos guardados (útil para testing)."""
        self.permissions = {}
        self._save_permissions()
        print("PermissionManager: Todos los permisos han sido eliminados.")
