"""
DAGExecutor — Parallel DAG Execution Engine
==========================================
Dependency resolution and parallel execution support for task graphs.
"""

import asyncio
import json
from typing import Dict, Any, List, Optional
from core.orchestration.state_engine import GraphState
from core.orchestration.tool_router_agent import ToolRouterAgent

class DAGExecutor:
    """
    Executes a list of nodes based on their dependency resolution.
    """

    def __init__(self, tool_router: ToolRouterAgent):
        self.tool_router = tool_router

    async def run(self, state: GraphState) -> Dict[str, Any]:
        """
        Executes the nodes in the state's plan while resolving dependencies.
        """
        nodes = state.plan
        results = {}
        # Track node status: pending, running, completed, failed
        node_status = {node["id"]: "pending" for node in nodes}
        
        # Helper function to check if dependencies are met
        def dependencies_met(node: Dict[str, Any]) -> bool:
            for dep_id in node.get("depends_on", []):
                if node_status.get(dep_id) != "completed":
                    return False
            return True

        # Parallel execution loop
        while any(status in ["pending", "running"] for status in node_status.values()):
            # Find nodes that can be started
            to_start = [
                node for node in nodes 
                if node_status[node["id"]] == "pending" and dependencies_met(node)
            ]
            
            if not to_start and any(status == "pending" for status in node_status.values()):
                # Potential deadlock or unresolvable dependencies
                state.add_error("Deadlock or circular dependency detected in DAG.")
                break

            # Start execution of available nodes
            tasks = []
            for node in to_start:
                node_status[node["id"]] = "running"
                tasks.append(self._execute_node(node, state))

            if tasks:
                # Wait for at least one task to complete (parallel execution)
                node_results = await asyncio.gather(*tasks, return_exceptions=True)
                
                # Update status based on results
                for res in node_results:
                    if isinstance(res, dict) and res.get("success"):
                        node_status[res["node_id"]] = "completed"
                        results[res["node_id"]] = res["result"]
                        state.tool_results.append(res)
                    else:
                        # Handle failure and retry/recovery logic
                        node_id = res.get("node_id") if isinstance(res, dict) else "unknown"
                        node_status[node_id] = "failed"
                        error_msg = res.get("error") if isinstance(res, dict) else str(res)
                        state.add_error(f"Node {node_id} failed: {error_msg}")
                        # Recovery: Try to re-route or fallback if needed
                        await self._handle_failure(node_id, state)
            
            # Small delay to avoid tight loop
            await asyncio.sleep(0.1)

        state.update(current_step="executed")
        return results

    async def _execute_node(self, node: Dict[str, Any], state: GraphState) -> Dict[str, Any]:
        """Runs a single node through the tool router agent."""
        return await self.tool_router.run_task(node, state)

    async def _handle_failure(self, node_id: str, state: GraphState):
        """
        Self-healing logic: retry or fallback for failed nodes.
        """
        # Basic implementation: could involve more advanced routing later
        pass
