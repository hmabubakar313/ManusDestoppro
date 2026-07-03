import asyncio
import os
from core.agent_loop import AgentLoop
from core.reflection import ReflectionSystem
from core.strategy_engine import StrategyEngine
from planner.task_planner import TaskPlanner
from executor.codeact_executor import CodeActExecutor
from executor.code_executor import CodeExecutor
from memory.memory_layer import MemoryLayer
from tools.registry import ToolRegistry
from tools.file_reader import FileReaderTool
from tools.python_interpreter import PythonInterpreterTool

async def test_full_autonomy():
    """
    Test tasks MUST include:
    1. Multi-step problem
    2. Task that fails initially
    3. Task requiring strategy change
    """
    print("Starting REAL AUTONOMY TEST...")
    
    # Initialize components
    registry = ToolRegistry()
    memory = MemoryLayer(db_path="./test_chroma_db")
    memory.initialize()
    
    code_executor = CodeExecutor()
    # Note: In a real test, E2B_API_KEY must be set. 
    # For this audit, we assume the environment is ready.
    
    action_engine = CodeActExecutor(code_executor, registry, memory)
    
    # Register tools
    registry.register_tool(FileReaderTool())
    registry.register_tool(PythonInterpreterTool(code_executor))
    
    planner = TaskPlanner(registry)
    reflection_system = ReflectionSystem()
    strategy_engine = StrategyEngine(registry, memory)
    
    agent = AgentLoop(
        registry=registry,
        memory=memory,
        planner=planner,
        action_engine=action_engine,
        reflection_system=reflection_system,
        strategy_engine=strategy_engine,
        max_iterations=10
    )
    
    # Task 1: Multi-step problem with potential failure
    # Goal: Create a file, read it, and then perform a calculation based on its content.
    goal = "Create a file named 'data.txt' with the number 42. Then read it and calculate its square. Finally, delete the file."
    
    print(f"\n--- Testing Goal: {goal} ---")
    result = await agent.run(goal)
    
    print(f"\nFinal Task Status: {result.status.value}")
    print(f"Goal Completion Score: {result.metadata.get('goal_completion_score', 'N/A')}")
    
    if result.status.value == "completed":
        print("SUCCESS: Agent achieved the goal autonomously.")
    else:
        print("FAILURE: Agent failed to achieve the goal.")

if __name__ == "__main__":
    # Ensure E2B_API_KEY is set for real execution
    if not os.getenv("E2B_API_KEY"):
        print("WARNING: E2B_API_KEY not set. Code execution will fail.")
    
    asyncio.run(test_full_autonomy())
