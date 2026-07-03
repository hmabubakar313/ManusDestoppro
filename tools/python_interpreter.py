from typing import Any, Dict
from tools.base import BaseTool, ToolSchema
from executor.code_executor import CodeExecutor

class PythonInterpreterTool(BaseTool):
    """Tool that executes Python code in a secure E2B sandbox."""
    
    def __init__(self, executor: CodeExecutor):
        input_schema = {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "The Python code to execute."
                }
            },
            "required": ["code"]
        }
        output_schema = {"type": "object", "properties": {"stdout": {"type": "string"}, "stderr": {"type": "string"}, "result": {"type": "string"}, "success": {"type": "boolean"}}}

        super().__init__(
            name="code_executor_tool",
            description="Executes Python code in a secure sandbox. Use this for calculations, data analysis, or any task requiring code execution.",
            input_schema=input_schema,
            output_schema=output_schema,
            tool_type="code"
        )
        self.executor = executor

    def get_schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=self.input_schema,
            output_schema=self.output_schema,
            type=self.tool_type
        )

    async def execute(self, **kwargs) -> Any:
        code = kwargs.get("code")
        if not code:
            return {"error": "No code provided.", "success": False}
            
        result = await self.executor.execute_python(code)
        return result
