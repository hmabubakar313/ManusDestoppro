"""
MemoryLayer — Capa de Memoria Persistente Local
================================================
Almacena experiencias, lecciones, uso de herramientas y contexto
usando SQLite local (sin dependencias externas).

Mejoras v5 (Iteración 5):
  - Ruta de base de datos configurable vía variable de entorno MANUS_MEMORY_DB.
  - Sin rutas hardcodeadas: usa Path.home() como base portable.
  - Métodos adicionales: store_context, search_context, store_lesson, get_lessons.
  - Compatible con el test E2E completo.
"""

import os
import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional


def _default_memory_db_path() -> str:
    """Devuelve la ruta de la base de datos de memoria, configurable vía env var."""
    return os.environ.get(
        "MANUS_MEMORY_DB",
        str(Path.home() / "ManusDesktopPro" / "data" / "memory.db"),
    )


class MemoryLayer:
    """
    True Learning Memory: Stores successful strategies, failed strategies,
    code patterns, and task-to-solution mapping.

    100% Local-First: SQLite-based semantic-lite memory.

    Mejoras v5:
    - Ruta configurable vía MANUS_MEMORY_DB (sin hardcoding).
    - Métodos store_context, search_context, store_lesson, get_lessons.
    """

    def __init__(self, db_path: str = ""):
        if not db_path:
            db_path = _default_memory_db_path()
        self.db_path = db_path
        self.is_initialized = False
        self.user_id = "production_user"

    def initialize(self, user_id: str = "production_user"):
        """Initializes the local SQLite database for memory storage."""
        if self.is_initialized:
            return

        db_dir = os.path.dirname(self.db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)

        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT,
                    content TEXT,
                    role TEXT,
                    type TEXT,
                    metadata TEXT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)
            # Índice para búsquedas rápidas por tipo y usuario
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_memories_user_type "
                "ON memories(user_id, type)"
            )

        self.user_id = user_id
        self.is_initialized = True
        print(f"MemoryLayer: Initialized with SQLite at {self.db_path}")

    def store_interaction(self, role: str, content: str, metadata: Optional[Dict] = None):
        """Stores a real interaction (query or response) in persistent memory."""
        if not self.is_initialized:
            self.initialize()

        meta = metadata or {}
        meta.update({"role": role, "type": "interaction"})

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO memories (user_id, content, role, type, metadata) "
                "VALUES (?, ?, ?, ?, ?)",
                (self.user_id, content, role, "interaction", json.dumps(meta)),
            )
        print(f"MemoryLayer: Stored {role} interaction.")

    def store_experience(
        self,
        goal: str,
        strategy: str,
        outcome: str,
        success: bool,
        code: Optional[str] = None,
    ):
        """
        Stores a specific experience (success or failure) for future retrieval.
        """
        if not self.is_initialized:
            self.initialize()

        experience_type = "success_pattern" if success else "failure_lesson"
        content = (
            f"TASK: {goal}\n"
            f"STRATEGY: {strategy}\n"
            f"OUTCOME: {outcome}\n"
            f"CODE_PATTERN: {code if code else 'N/A'}\n"
            f"SUCCESS: {success}"
        )

        metadata = {
            "type": "experience",
            "experience_type": experience_type,
            "success": success,
            "goal": goal,
            "strategy": strategy,
        }

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO memories (user_id, content, role, type, metadata) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    self.user_id,
                    content,
                    "system",
                    "experience",
                    json.dumps(metadata),
                ),
            )
        print(f"MemoryLayer: Stored {experience_type} for task: {goal[:30]}...")

    def store_tool_usage(
        self,
        tool_name: str,
        tool_args: Dict[str, Any],
        result: Dict[str, Any],
    ):
        """
        Stores details about tool usage, including arguments and results.
        """
        if not self.is_initialized:
            self.initialize()

        content = (
            f"TOOL_NAME: {tool_name}\n"
            f"TOOL_ARGS: {json.dumps(tool_args)}\n"
            f"TOOL_RESULT: {json.dumps(result)}"
        )

        metadata = {
            "type": "tool_usage",
            "tool_name": tool_name,
            "success": result.get("success", False),
        }

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO memories (user_id, content, role, type, metadata) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    self.user_id,
                    content,
                    "system",
                    "tool_usage",
                    json.dumps(metadata),
                ),
            )
        print(f"MemoryLayer: Stored tool usage for {tool_name}.")

    def store_context(self, key: str, value: str, metadata: Optional[Dict] = None):
        """
        Almacena un contexto con clave identificadora para recuperación posterior.
        Alias semántico de store_interaction para uso en StrategyEngine y tests.
        """
        if not self.is_initialized:
            self.initialize()

        meta = metadata or {}
        meta.update({"key": key, "type": "context"})

        content = f"KEY: {key}\nVALUE: {value}"

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO memories (user_id, content, role, type, metadata) "
                "VALUES (?, ?, ?, ?, ?)",
                (self.user_id, content, "system", "context", json.dumps(meta)),
            )
        print(f"MemoryLayer: Stored context for key='{key}'.")

    def search_context(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        """
        Busca contextos almacenados que contengan la consulta.
        Devuelve una lista de diccionarios con 'key', 'value', 'timestamp'.
        """
        if not self.is_initialized:
            self.initialize()

        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                "SELECT content, metadata, timestamp FROM memories "
                "WHERE user_id = ? AND type = 'context' AND content LIKE ? "
                "ORDER BY timestamp DESC LIMIT ?",
                (self.user_id, f"%{query}%", limit),
            )
            rows = cursor.fetchall()

        results = []
        for content, meta_str, ts in rows:
            try:
                meta = json.loads(meta_str) if meta_str else {}
            except Exception:
                meta = {}
            results.append(
                {
                    "content": content,
                    "key": meta.get("key", ""),
                    "timestamp": ts,
                }
            )
        return results

    def store_lesson(self, goal: str, lesson: str, success: bool = True):
        """
        Almacena una lección aprendida de una tarea.
        Alias semántico de store_experience para uso en tests y StrategyEngine.
        """
        self.store_experience(
            goal=goal,
            strategy=lesson,
            outcome="Lección registrada",
            success=success,
        )

    def get_lessons(self, query: str, limit: int = 5) -> List[str]:
        """
        Recupera lecciones relevantes para una consulta.
        Devuelve una lista de strings con el contenido de cada lección.
        """
        if not self.is_initialized:
            self.initialize()

        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                "SELECT content FROM memories "
                "WHERE user_id = ? AND type = 'experience' AND content LIKE ? "
                "ORDER BY timestamp DESC LIMIT ?",
                (self.user_id, f"%{query}%", limit),
            )
            rows = cursor.fetchall()

        if not rows:
            # Fallback: últimas lecciones sin filtro
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.execute(
                    "SELECT content FROM memories "
                    "WHERE user_id = ? AND type = 'experience' "
                    "ORDER BY timestamp DESC LIMIT ?",
                    (self.user_id, limit),
                )
                rows = cursor.fetchall()

        return [row[0] for row in rows]

    def retrieve_lessons(self, query: str, limit: int = 3) -> str:
        """
        Retrieves relevant past lessons and success patterns.
        Devuelve un string formateado (compatibilidad con versiones anteriores).
        """
        lessons = self.get_lessons(query, limit)
        if not lessons:
            return "No relevant past lessons found."
        return "\n".join([f"--- PAST EXPERIENCE ---\n{l}" for l in lessons])

    def retrieve_context(self, query: str, limit: int = 5) -> str:
        """
        Retrieves relevant past context.
        Devuelve un string formateado (compatibilidad con versiones anteriores).
        """
        if not self.is_initialized:
            self.initialize()

        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                "SELECT content FROM memories WHERE user_id = ? "
                "ORDER BY timestamp DESC LIMIT ?",
                (self.user_id, limit),
            )
            results = cursor.fetchall()

        if not results:
            return "No relevant past context found."

        return "\n".join([f"- {res[0]}" for res in results])

    def clear_memory(self):
        """Clears all memories for the current user."""
        if not self.is_initialized:
            self.initialize()
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "DELETE FROM memories WHERE user_id = ?", (self.user_id,)
            )
        print(f"MemoryLayer: All memories cleared for {self.user_id}.")
