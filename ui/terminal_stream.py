"""
TerminalStream — Terminal en Vivo vía WebSocket
================================================
Captura stdout/stderr del agente y los transmite en tiempo real
a la interfaz Chainlit mediante un buffer asíncrono.

Uso en app.py:
    from ui.terminal_stream import TerminalStream, stream_to_chainlit

    async with TerminalStream() as terminal:
        # El output del agente se envía automáticamente a Chainlit
        await run_agent_task(goal, components)
"""

import asyncio
import io
import sys
import threading
from typing import Optional, Callable, Awaitable
from datetime import datetime

import chainlit as cl


class TerminalStream:
    """
    Intercepta stdout/stderr y los transmite en tiempo real a Chainlit.

    Uso como context manager async:
        async with TerminalStream(step_name="Ejecución") as ts:
            # El output se captura y envía a Chainlit
            print("Este texto aparece en el chat")
    """

    def __init__(
        self,
        step_name: str = "Terminal",
        max_lines: int = 100,
        flush_interval: float = 0.5,
    ):
        self.step_name = step_name
        self.max_lines = max_lines
        self.flush_interval = flush_interval
        self._buffer: list = []
        self._lock = threading.Lock()
        self._original_stdout = sys.stdout
        self._original_stderr = sys.stderr
        self._step: Optional[cl.Step] = None
        self._running = False
        self._flush_task: Optional[asyncio.Task] = None

    async def __aenter__(self):
        self._step = cl.Step(name=self.step_name, type="tool")
        await self._step.__aenter__()
        self._running = True

        # Redirigir stdout/stderr
        sys.stdout = self._StreamCapture(self)
        sys.stderr = self._StreamCapture(self, is_error=True)

        # Iniciar tarea de flush periódico
        self._flush_task = asyncio.create_task(self._periodic_flush())
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        self._running = False

        # Restaurar stdout/stderr
        sys.stdout = self._original_stdout
        sys.stderr = self._original_stderr

        # Cancelar flush periódico
        if self._flush_task:
            self._flush_task.cancel()
            try:
                await self._flush_task
            except asyncio.CancelledError:
                pass

        # Flush final
        await self._do_flush()

        # Cerrar el Step de Chainlit
        if self._step:
            await self._step.__aexit__(exc_type, exc_val, exc_tb)

    def write(self, text: str, is_error: bool = False):
        """Añade texto al buffer."""
        if not text.strip():
            return
        with self._lock:
            timestamp = datetime.now().strftime("%H:%M:%S")
            prefix = "❌" if is_error else ">"
            self._buffer.append(f"[{timestamp}] {prefix} {text.rstrip()}")
            if len(self._buffer) > self.max_lines:
                self._buffer = self._buffer[-self.max_lines:]

    async def _periodic_flush(self):
        """Envía el buffer a Chainlit periódicamente."""
        while self._running:
            await asyncio.sleep(self.flush_interval)
            await self._do_flush()

    async def _do_flush(self):
        """Envía el contenido del buffer al Step de Chainlit."""
        with self._lock:
            if not self._buffer or not self._step:
                return
            content = "\n".join(self._buffer)
            self._buffer = []

        try:
            self._step.output = f"```\n{content}\n```"
            await self._step.update()
        except Exception:
            pass

    class _StreamCapture(io.TextIOBase):
        """Captura de stream que redirige a TerminalStream."""

        def __init__(self, terminal: "TerminalStream", is_error: bool = False):
            self._terminal = terminal
            self._is_error = is_error
            self._original = sys.stderr if is_error else sys.stdout

        def write(self, text: str) -> int:
            if text:
                self._terminal.write(text, is_error=self._is_error)
                # También escribir al stream original para debugging
                try:
                    self._original.write(text)
                except Exception:
                    pass
            return len(text)

        def flush(self):
            try:
                self._original.flush()
            except Exception:
                pass


async def stream_to_chainlit(
    coro: Callable[[], Awaitable],
    step_name: str = "Ejecución del agente",
) -> any:
    """
    Ejecuta una corrutina capturando su output y transmitiéndolo a Chainlit.

    Args:
        coro: Corrutina a ejecutar.
        step_name: Nombre del Step en Chainlit.

    Returns:
        El resultado de la corrutina.
    """
    async with TerminalStream(step_name=step_name) as _:
        return await coro()
