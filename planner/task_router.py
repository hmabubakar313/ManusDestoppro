import os
import json
from typing import Annotated, Dict, List, Literal, TypedDict, Union, Any, Optional
from langgraph.graph import StateGraph, END

from core.ollama_client import OllamaClient
from tools.registry import ToolRegistry
from memory.memory_layer import MemoryLayer

# Definir tipos de mensajes locales para evitar dependencias de langchain_core si es posible,
# pero como LangGraph suele usarlos, mantendremos una estructura compatible.
class Message(TypedDict):
    role: str
    content: str
    tool_calls: Optional[List[Dict[str, Any]]]
    tool_call_id: Optional[str]

class AgentState(TypedDict):
    task: str
    messages: List[Message]
    next_step: str
    results: List[Dict[str, Any]]
    context: str
    finished: bool

class TaskRouter:
    """
    Routes tasks using LangGraph with real multi-step reasoning.
    100% Local-First: Uses OllamaClient with SmolLM3 for routing.
    """
    
    def __init__(self, registry: ToolRegistry, memory: MemoryLayer, ollama_client: Optional[OllamaClient] = None):
        self.registry = registry
        self.memory = memory
        self.ollama_client = ollama_client or OllamaClient()
        # El modelo para el Router es smollm3:3b según el mapa de agentes
        self.model = "smollm3:3b"
        self.graph = self._build_graph()

    def _build_graph(self):
        workflow = StateGraph(AgentState)

        # Define nodes
        workflow.add_node("memory_retriever", self._memory_node)
        workflow.add_node("planner", self._planner_node)
        workflow.add_node("tool_executor", self._tool_node)
        workflow.add_node("responder", self._responder_node)

        # Define edges
        workflow.set_entry_point("memory_retriever")
        workflow.add_edge("memory_retriever", "planner")
        
        workflow.add_conditional_edges(
            "planner",
            self._route_decision,
            {
                "tool": "tool_executor",
                "finish": "responder"
            }
        )
        
        workflow.add_edge("tool_executor", "planner")
        workflow.add_edge("responder", END)

        return workflow.compile()

    async def _memory_node(self, state: AgentState) -> AgentState:
        """Retrieves relevant past context from MemoryLayer."""
        print(f"Router: Retrieving memory context for task with {self.model}...")
        # Nota: MemoryLayer.retrieve_context podría necesitar actualización si usa OpenAI
        context = self.memory.retrieve_context(state["task"])
        state["context"] = context
        return state

    async def _planner_node(self, state: AgentState) -> AgentState:
        """Decides the next action using the local LLM and available tools."""
        print("Router: Planning next step...")
        
        tools_info = self.registry.get_tools_info()
        
        system_prompt = (
            "You are a senior AI agent. Use the provided tools to complete the task.\n"
            "If you have enough information, provide a final answer.\n"
            f"Available Tools:\n{json.dumps(tools_info, indent=2)}\n"
            f"Past Context:\n{state['context']}\n\n"
            "IMPORTANT: If you want to use a tool, respond with a JSON object containing 'tool_calls'.\n"
            "Example: {\"tool_calls\": [{\"name\": \"tool_name\", \"args\": {\"arg1\": \"val1\"}}]}\n"
            "If you are finished, just provide the final answer text."
        )
        
        # Convertir historial de mensajes al formato de Ollama
        prompt = state["task"]
        if state["messages"]:
            # Usar el último mensaje o construir un hilo
            prompt = "\n".join([f"{m['role']}: {m['content']}" for m in state["messages"]])

        try:
            response_text = self.ollama_client.generate(
                model=self.model,
                system_prompt=system_prompt,
                prompt=prompt
            )
            
            # Intentar detectar si es una llamada a herramienta (JSON)
            try:
                data = json.loads(response_text)
                if "tool_calls" in data:
                    new_message = {
                        "role": "assistant",
                        "content": "I will use a tool.",
                        "tool_calls": data["tool_calls"]
                    }
                    state["next_step"] = "tool"
                else:
                    new_message = {"role": "assistant", "content": response_text, "tool_calls": None}
                    state["next_step"] = "finish"
            except json.JSONDecodeError:
                new_message = {"role": "assistant", "content": response_text, "tool_calls": None}
                state["next_step"] = "finish"
                
            state["messages"].append(new_message)
            
        except Exception as e:
            print(f"Router: Error in planner node: {e}")
            state["messages"].append({"role": "assistant", "content": f"Error: {e}", "tool_calls": None})
            state["next_step"] = "finish"
            
        return state

    def _route_decision(self, state: AgentState) -> str:
        return state["next_step"]

    async def _tool_node(self, state: AgentState) -> AgentState:
        """Executes the tool selected by the planner."""
        last_message = state["messages"][-1]
        
        if not last_message.get("tool_calls"):
            state["next_step"] = "finish"
            return state
            
        for tool_call in last_message["tool_calls"]:
            tool_name = tool_call["name"]
            tool_args = tool_call.get("args", {})
            
            print(f"Router: Executing tool '{tool_name}'...")
            tool = self.registry.get_tool(tool_name)
            
            if tool:
                result = await tool.execute(**tool_args)
                # Store in memory
                self.memory.store_tool_usage(tool_name, tool_args, result)
                
                # Add to messages for LLM context
                state["messages"].append({
                    "role": "tool",
                    "content": json.dumps(result),
                    "tool_call_id": tool_call.get("id", "default"),
                    "tool_calls": None
                })
                state["results"].append({"tool": tool_name, "result": result})
            else:
                error_msg = f"Error: Tool '{tool_name}' not found."
                state["messages"].append({
                    "role": "tool",
                    "content": error_msg,
                    "tool_call_id": tool_call.get("id", "default"),
                    "tool_calls": None
                })
                
        return state

    async def _responder_node(self, state: AgentState) -> AgentState:
        """Finalizes the response and stores the interaction in memory."""
        print("Router: Composing final response...")
        last_message = state["messages"][-1]
        
        # Store final interaction in memory
        self.memory.store_interaction("user", state["task"])
        self.memory.store_interaction("assistant", last_message["content"])
        
        state["finished"] = True
        return state

    async def run(self, task: str):
        initial_state = {
            "task": task,
            "messages": [{"role": "user", "content": task, "tool_calls": None}],
            "next_step": "",
            "results": [],
            "context": "",
            "finished": False
        }
        return await self.graph.ainvoke(initial_state)
