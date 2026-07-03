import json
from typing import Any, Dict
from tools.registry import ToolRegistry
from tasks.task_state import TaskStep, StepStatus
from memory.memory_layer import MemoryLayer

class ActionEngine:
    """
    Executes a single planned step using the appropriate tool.
    """
    def __init__(self, registry: ToolRegistry, memory: MemoryLayer):
        self.registry = registry
        self.memory = memory

    async def execute_step(self, step: TaskStep) -> Dict[str, Any]:
        """
        Executes a single step from the task plan.
        Returns a dictionary containing the result or error, and a summary.
        """
        print(f"ActionEngine: Executing step {step.id}: {step.description}")
        
        tool_name = step.tool
        tool_args = step.tool_args
        
        tool = self.registry.get_tool(tool_name)
        if not tool:
            error_msg = f"Error: Tool \'{tool_name}\' not found in registry."
            print(error_msg)
            self.memory.store_tool_usage(tool_name, tool_args, {"error": error_msg})
            return {"status": StepStatus.FAILED, "error": error_msg, "summary": f"Failed: Tool \'{tool_name}\' not found."}

        try:
            # Execute the tool
            result = await tool.execute(**tool_args)
            
            # Create a summary for successful execution
            summary = f"Tool \'{tool_name}\' executed successfully. Result: {str(result)[:100]}..."
            
            # Store tool usage and result in memory
            self.memory.store_tool_usage(tool_name, tool_args, result)
            
            print(f"ActionEngine: Step {step.id} completed successfully.")
            return {"status": StepStatus.COMPLETED, "result": result, "summary": summary}
        except Exception as e:
            error_msg = f"Error executing tool \'{tool_name}\' for step {step.id}: {e}"
            print(error_msg)
            # Store error in memory
            self.memory.store_tool_usage(tool_name, tool_args, {"error": error_msg})
            return {"status": StepStatus.FAILED, "error": error_msg, "summary": f"Failed to execute tool \'{tool_name}\': {e}"}
