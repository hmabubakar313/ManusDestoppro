import os
import asyncio
from typing import Any, Dict, Optional
from sandbox.sandbox_manager import SandboxManager, RuntimeType

class CodeExecutor:
    """
    Handles secure code execution using the Multi-Runtime Sandbox Engine.
    100% Local-First: No cloud dependencies.
    """
    
    def __init__(self, sandbox_manager: Optional[SandboxManager] = None):
        self.sandbox_manager = sandbox_manager or SandboxManager()
        self.is_connected = True # Always connected to the local engine

    async def connect(self):
        """Establishes a connection to the local sandbox engine."""
        print("CodeExecutor: Connected to Multi-Runtime Sandbox Engine.")
        self.is_connected = True

    async def execute_python(self, code: str, task_description: str = "Python execution") -> Dict[str, Any]:
        """
        Executes Python code in the dynamically selected sandbox.
        Captures stdout, stderr, and returns a structured result.
        """
        if not self.is_connected:
            await self.connect()
            
        print(f"CodeExecutor: Executing Python code for task: {task_description[:50]}...")
        try:
            # Route to the sandbox manager for execution
            result = await self.sandbox_manager.execute(
                code=code, 
                task_description=task_description, 
                language='python'
            )
            
            # Ensure the output format is consistent with what CodeActExecutor expects
            return {
                "output": result.get("output", ""),
                "error": result.get("error", ""),
                "results": [result.get("output", "")],
                "success": result.get("success", False)
            }
        except Exception as e:
            print(f"CodeExecutor: Execution exception: {e}")
            return {
                "output": "",
                "error": str(e),
                "results": [],
                "success": False
            }

    async def close(self):
        """Closes the sandbox engine and releases resources."""
        if self.is_connected:
            print("CodeExecutor: Closing sandbox engine connection...")
            await self.sandbox_manager.cleanup()
            self.is_connected = False
            print("CodeExecutor: Connection closed.")
