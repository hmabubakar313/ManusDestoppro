import requests
from typing import Any, Dict
from tools.base import BaseTool, ToolSchema

class HttpRequestTool(BaseTool):
    """Tool that performs basic HTTP GET requests."""
    
    def __init__(self):
        input_schema = {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "The URL to fetch."
                },
                "timeout": {
                    "type": "integer",
                    "description": "Timeout in seconds.",
                    "default": 10
                }
            },
            "required": ["url"]
        }
        output_schema = {"type": "object", "properties": {"status_code": {"type": "integer"}, "content": {"type": "string"}, "headers": {"type": "object"}, "success": {"type": "boolean"}}}

        super().__init__(
            name="http_request_tool",
            description="Performs a basic HTTP GET request to a URL. Useful for fetching data from APIs or websites.",
            input_schema=input_schema,
            output_schema=output_schema,
            tool_type="API"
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
        url = kwargs.get("url")
        timeout = kwargs.get("timeout", 10)
        
        if not url:
            return {"error": "No URL provided.", "success": False}
            
        try:
            response = requests.get(url, timeout=timeout)
            return {
                "status_code": response.status_code,
                "content": response.text[:5000],  # Truncate for safety
                "headers": dict(response.headers),
                "success": True
            }
        except Exception as e:
            return {"error": str(e), "success": False}
