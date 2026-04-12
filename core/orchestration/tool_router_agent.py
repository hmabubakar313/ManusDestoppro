"""
ToolRouterAgent — Autonomous Tool Selection and Execution
=========================================================
Decides if external tools are required and maps tasks to functions.
"""

import json
from typing import Dict, Any, List, Optional
from core.ollama_client import OllamaClient
from core.orchestration.state_engine import GraphState

class ToolRouterAgent:
    """
    Analyzes tasks for tool usage and routes them to the correct tool or LLM.
    """

    def __init__(self, ollama_client: OllamaClient, tool_registry: Any):
        self.ollama_client = ollama_client
        self.tool_registry = tool_registry
        self.agent_name = "router" # SmolLM3-3B for speed or Qwen3-4B

    async def run_task(self, node: Dict[str, Any], state: GraphState) -> Dict[str, Any]:
        """
        Routes a single node to its appropriate execution path.
        """
        agent_type = node.get("agent", "llm")
        task_desc = node.get("task", "")
        tool_name = node.get("tool_name")

        # Case 1: External Tool Usage
        if agent_type == "tool" or tool_name:
            # If the tool name is specified, use it directly
            # Otherwise, use the router LLM to map the task to a tool
            if not tool_name:
                tool_name = self._map_task_to_tool(task_desc)

            if tool_name and self.tool_registry.get_tool(tool_name):
                # Execute the tool safely
                try:
                    tool_instance = self.tool_registry.get_tool(tool_name)
                    # Prepare the tool input data (from the node or inferred)
                    input_data = node.get("input_data", {})
                    # Add context if needed
                    input_data["_context"] = state.memory_context
                    
                    result = await tool_instance.execute(**input_data)
                    return {"success": True, "node_id": node["id"], "result": result, "source": "tool"}
                except Exception as e:
                    return {"success": False, "node_id": node["id"], "error": str(e), "source": "tool"}
            else:
                return {"success": False, "node_id": node["id"], "error": f"Tool '{tool_name}' not found", "source": "router"}

        # Case 2: Pure LLM Generation
        elif agent_type == "llm":
            try:
                # Use executor model for generation
                prompt = f"Perform this sub-task: {task_desc}\nContext: {json.dumps(state.memory_context)}"
                result = self.ollama_client.generate_for_agent("executor", prompt)
                return {"success": True, "node_id": node["id"], "result": result, "source": "llm"}
            except Exception as e:
                return {"success": False, "node_id": node["id"], "error": str(e), "source": "llm"}

        # Case 3: Memory Operations (Reading/Writing to memory_context)
        elif agent_type == "memory":
            # Implementation for memory manipulation logic
            # This can involve querying long-term storage or updating short-term state
            return {"success": True, "node_id": node["id"], "result": "Memory operation completed.", "source": "memory"}

        return {"success": False, "node_id": node["id"], "error": f"Unknown agent type: {agent_type}", "source": "router"}

    def _map_task_to_tool(self, task_desc: str) -> Optional[str]:
        """
        Uses an LLM to find the best matching tool for a task description.
        """
        # Get available tools list from registry
        tool_list = [t.name for t in self.tool_registry.list_tools()]
        
        system_prompt = (
            "Map this task to one of the following tools:\n"
            f"{', '.join(tool_list)}\n"
            "Return ONLY the tool name, or 'none' if no match."
        )
        
        response = self.ollama_client.generate_for_agent(
            agent_name="router", 
            prompt=f"{system_prompt}\nTask: {task_desc}"
        )
        
        tool_name = response.strip().lower()
        return tool_name if tool_name in tool_list else None
