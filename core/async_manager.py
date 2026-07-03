import asyncio
import uuid
import time
from typing import Any, Dict, Optional, Callable, Awaitable
from concurrent.futures import ThreadPoolExecutor

class AsyncManager:
    """
    Handles asynchronous execution (Local-First implementation).
    
    Uses a local ThreadPoolExecutor and asyncio for task management, 
    avoiding external dependencies like Redis/Celery for a simpler local setup.
    """

    def __init__(self, max_workers: int = 5):
        self.max_workers = max_workers
        self.executor = ThreadPoolExecutor(max_workers=max_workers)
        self.tasks: Dict[str, Dict[str, Any]] = {}
        self.is_connected = False

    async def connect(self):
        """Initializes the local async manager."""
        print(f"Initializing Local Async Manager with {self.max_workers} workers...")
        await asyncio.sleep(0.1)
        self.is_connected = True
        print("Local Async Manager initialized.")

    async def enqueue_task(self, task_fn: Callable[..., Awaitable[Any]], *args, **kwargs) -> str:
        """
        Enqueues a task for asynchronous execution.
        
        Args:
            task_fn: The async function to execute.
            *args, **kwargs: Arguments for the function.
            
        Returns:
            A unique task_id.
        """
        if not self.is_connected:
            await self.connect()

        task_id = f"task_{uuid.uuid4().hex[:8]}"
        self.tasks[task_id] = {
            "status": "PENDING",
            "result": None,
            "error": None,
            "start_time": time.time(),
            "end_time": None
        }

        # Ejecutar la tarea en segundo plano sin bloquear
        asyncio.create_task(self._run_task(task_id, task_fn, *args, **kwargs))
        
        print(f"Enqueued task {task_id}")
        return task_id

    async def _run_task(self, task_id: str, task_fn: Callable[..., Awaitable[Any]], *args, **kwargs):
        """Internal method to run the task and update its status."""
        self.tasks[task_id]["status"] = "RUNNING"
        try:
            result = await task_fn(*args, **kwargs)
            self.tasks[task_id]["status"] = "SUCCESS"
            self.tasks[task_id]["result"] = result
        except Exception as e:
            print(f"Error in async task {task_id}: {e}")
            self.tasks[task_id]["status"] = "FAILED"
            self.tasks[task_id]["error"] = str(e)
        finally:
            self.tasks[task_id]["end_time"] = time.time()

    async def get_task_status(self, task_id: str) -> str:
        """Gets the status of an asynchronous task."""
        if task_id not in self.tasks:
            return "NOT_FOUND"
        return self.tasks[task_id]["status"]

    async def get_task_result(self, task_id: str) -> Any:
        """Gets the result of a completed task."""
        if task_id not in self.tasks:
            return None
        return self.tasks[task_id]["result"]

    async def wait_for_task(self, task_id: str, timeout: float = 30.0) -> Any:
        """Waits for a task to complete and returns its result."""
        start_wait = time.time()
        while time.time() - start_wait < timeout:
            status = await self.get_task_status(task_id)
            if status in ["SUCCESS", "FAILED"]:
                return await self.get_task_result(task_id)
            await asyncio.sleep(0.5)
        return None

    async def close(self):
        """Closes the local async manager."""
        print("Closing Local Async Manager...")
        self.executor.shutdown(wait=True)
        self.is_connected = False
        print("Local Async Manager closed.")
