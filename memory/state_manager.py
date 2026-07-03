"""
PersistentStateManager — Gestor de Estado Persistente
======================================================
Almacena:
  - Estado estructurado del flujo (workflow_state)
  - Historial de planes (plans)
  - Registro de errores (error_logs)
  - Divisiones de tareas (task_divisions)  ← NUEVO
  - Memoria dedicada por agente (agent_memory)  ← NUEVO

Backend: SQLite (estructurado) + ChromaDB/MemoryLayer (semántico).
"""

import sqlite3
import os
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
from datetime import datetime

from memory.memory_layer import MemoryLayer


def _default_data_path() -> str:
    """Devuelve la ruta de datos configurable vía env var, sin hardcoding."""
    return os.environ.get(
        "MANUS_DATA_PATH",
        str(Path.home() / "ManusDesktopPro" / "data"),
    )


class PersistentStateManager:
    """
    Reemplaza el sistema de memoria anterior con un almacén SQLite estructurado
    y memoria semántica ChromaDB.

    Novedades v2:
    - Tabla agent_memory: namespace de memoria dedicado por agente.
    - Tabla task_divisions: historial de divisiones de tareas (TaskDivider).
    - Métodos save_agent_memory / get_agent_memory / get_agent_history.
    """

    def __init__(self, base_path: str = ""):
        if not base_path:
            base_path = _default_data_path()
        self.base_path = base_path
        os.makedirs(self.base_path, exist_ok=True)
        self.db_path = os.path.join(self.base_path, "state_store.db")
        self.chroma_path = os.path.join(self.base_path, "chroma_db")
        self._init_db()
        self.semantic_memory = MemoryLayer(db_path=self.chroma_path)

    # ------------------------------------------------------------------
    # Inicialización de la base de datos
    # ------------------------------------------------------------------

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            # Estado estructurado del flujo
            conn.execute("""
                CREATE TABLE IF NOT EXISTS workflow_state (
                    key TEXT PRIMARY KEY,
                    value TEXT,
                    updated_at DATETIME
                )
            """)
            # Historial de planes
            conn.execute("""
                CREATE TABLE IF NOT EXISTS plans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    goal TEXT,
                    plan_json TEXT,
                    status TEXT,
                    created_at DATETIME
                )
            """)
            # Registro de errores (para CorrectionEngine)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS error_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    error_type TEXT,
                    message TEXT,
                    stack_trace TEXT,
                    context_json TEXT,
                    timestamp DATETIME
                )
            """)
            # Divisiones de tareas (para TaskDivider)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS task_divisions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    goal TEXT NOT NULL,
                    division_json TEXT NOT NULL,
                    success INTEGER DEFAULT 0,
                    created_at DATETIME
                )
            """)
            # Memoria dedicada por agente
            conn.execute("""
                CREATE TABLE IF NOT EXISTS agent_memory (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    agent_name TEXT NOT NULL,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    updated_at DATETIME,
                    UNIQUE(agent_name, key)
                )
            """)

    # ------------------------------------------------------------------
    # Estado estructurado del flujo
    # ------------------------------------------------------------------

    def save_state(self, key: str, value: Any):
        """Guarda un par clave-valor en el almacén de estado."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO workflow_state (key, value, updated_at) VALUES (?, ?, ?)",
                (key, json.dumps(value), datetime.now().isoformat()),
            )

    def get_state(self, key: str) -> Optional[Any]:
        """Recupera un valor del almacén de estado."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                "SELECT value FROM workflow_state WHERE key = ?", (key,)
            )
            row = cursor.fetchone()
            return json.loads(row[0]) if row else None

    # ------------------------------------------------------------------
    # Registro de errores
    # ------------------------------------------------------------------

    def log_error(
        self,
        error_type: str,
        message: str,
        stack_trace: str,
        context: Dict[str, Any],
    ):
        """Registra un error para análisis posterior por el CorrectionEngine."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO error_logs (error_type, message, stack_trace, context_json, timestamp) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    error_type,
                    message,
                    stack_trace,
                    json.dumps(context),
                    datetime.now().isoformat(),
                ),
            )
        # También almacenar en memoria semántica para aprendizaje entre proyectos
        self.semantic_memory.store_experience(
            goal=context.get("goal", "unknown"),
            strategy=context.get("strategy", "unknown"),
            outcome=message,
            success=False,
            code=context.get("code"),
        )

    def get_recent_errors(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Recupera los errores más recientes."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                "SELECT error_type, message, stack_trace, context_json, timestamp "
                "FROM error_logs ORDER BY timestamp DESC LIMIT ?",
                (limit,),
            )
            rows = cursor.fetchall()
        return [
            {
                "error_type": r[0],
                "message": r[1],
                "stack_trace": r[2],
                "context": json.loads(r[3]),
                "timestamp": r[4],
            }
            for r in rows
        ]

    # ------------------------------------------------------------------
    # Historial de planes
    # ------------------------------------------------------------------

    def save_plan(
        self,
        goal: str,
        plan: List[Dict[str, Any]],
        status: str = "generated",
    ):
        """Guarda un plan generado en el historial."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO plans (goal, plan_json, status, created_at) VALUES (?, ?, ?, ?)",
                (goal, json.dumps(plan), status, datetime.now().isoformat()),
            )

    def get_latest_plan(self, goal: str) -> Optional[List[Dict[str, Any]]]:
        """Recupera el plan más reciente para un objetivo dado."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                "SELECT plan_json FROM plans WHERE goal = ? ORDER BY created_at DESC LIMIT 1",
                (goal,),
            )
            row = cursor.fetchone()
            return json.loads(row[0]) if row else None

    # ------------------------------------------------------------------
    # Memoria dedicada por agente  ← NUEVO
    # ------------------------------------------------------------------

    def save_agent_memory(self, agent_name: str, key: str, value: Any):
        """
        Guarda un valor en el namespace de memoria dedicado de un agente.

        Args:
            agent_name: 'planner' | 'executor' | 'critic' | 'router'
            key: Clave descriptiva (ej. 'last_invocation', 'learned_patterns')
            value: Valor a almacenar (serializable a JSON)
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO agent_memory (agent_name, key, value, updated_at) "
                "VALUES (?, ?, ?, ?)",
                (
                    agent_name,
                    key,
                    json.dumps(value),
                    datetime.now().isoformat(),
                ),
            )

    def get_agent_memory(self, agent_name: str, key: str) -> Optional[Any]:
        """
        Recupera un valor del namespace de memoria de un agente.

        Returns:
            El valor almacenado o None si no existe.
        """
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                "SELECT value FROM agent_memory WHERE agent_name = ? AND key = ?",
                (agent_name, key),
            )
            row = cursor.fetchone()
            return json.loads(row[0]) if row else None

    def get_agent_history(
        self, agent_name: str, limit: int = 20
    ) -> List[Dict[str, Any]]:
        """
        Recupera el historial completo de memoria de un agente.

        Returns:
            Lista de registros {key, value, updated_at} ordenados por fecha.
        """
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                "SELECT key, value, updated_at FROM agent_memory "
                "WHERE agent_name = ? ORDER BY updated_at DESC LIMIT ?",
                (agent_name, limit),
            )
            rows = cursor.fetchall()
        return [
            {"key": r[0], "value": json.loads(r[1]), "updated_at": r[2]}
            for r in rows
        ]

    def clear_agent_memory(self, agent_name: str):
        """Limpia toda la memoria de un agente específico."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "DELETE FROM agent_memory WHERE agent_name = ?", (agent_name,)
            )
        print(f"PersistentStateManager: Memoria del agente '{agent_name}' limpiada.")

    # ------------------------------------------------------------------
    # Memoria semántica
    # ------------------------------------------------------------------

    def store_semantic_context(self, content: str, metadata: Optional[Dict] = None):
        """Almacena contexto general del proyecto en memoria semántica."""
        self.semantic_memory.store_interaction(
            role="system", content=content, metadata=metadata
        )

    def retrieve_relevant_context(self, query: str) -> str:
        """Recupera contexto relevante de la memoria semántica."""
        return self.semantic_memory.retrieve_context(query)
