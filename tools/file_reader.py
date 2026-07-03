import os
from typing import Any, Dict
from tools.base import BaseTool, ToolSchema

class FileReaderTool(BaseTool):
    """Tool that reads local files safely."""
    
    def __init__(self):
        input_schema = {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "The absolute or relative path to the file."
                }
            },
            "required": ["file_path"]
        }
        output_schema = {"type": "object", "properties": {"content": {"type": "string"}, "success": {"type": "boolean"}}}

        super().__init__(
            name="file_reader_tool",
            description="Reads the content of a local file. Useful for analyzing logs, reports, or configuration files.",
            input_schema=input_schema,
            output_schema=output_schema,
            tool_type="code"
        )

    def get_schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=self.input_schema,
            output_schema=self.output_schema,
            type=self.tool_type
        )

    async def execute(self, **kwargs) -> Any:
        file_path = kwargs.get("file_path")
        if not file_path:
            return {"error": "No file path provided.", "success": False}
            
        try:
            if not os.path.exists(file_path):
                return {"error": f"File not found: {file_path}", "success": False}
                
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            return {"content": content, "success": True}
        except Exception as e:
            return {"error": str(e), "success": False}
