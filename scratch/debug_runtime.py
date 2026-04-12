
import sys
import os

# Add current directory to sys.path
sys.path.append(os.getcwd())

print("Testing imports and Pydantic models...")

try:
    from tools.registry import ToolRegistry
    print("✓ ToolRegistry imported")
    registry = ToolRegistry(auto_register=True)
    print("✓ ToolRegistry initialized")
    print(f"  Tools registered: {registry.list_tool_names()}")
except Exception as e:
    print(f"✗ ToolRegistry error: {e}")
    import traceback
    traceback.print_exc()

try:
    from core.ollama_client import OllamaClient
    print("✓ OllamaClient imported")
except Exception as e:
    print(f"✗ OllamaClient error: {e}")
    import traceback
    traceback.print_exc()

try:
    from core.agent_loop import AgentLoop
    print("✓ AgentLoop imported")
except Exception as e:
    print(f"✗ AgentLoop error: {e}")
    import traceback
    traceback.print_exc()
