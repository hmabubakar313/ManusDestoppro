
from abc import ABC, abstractmethod
from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel, Field, ConfigDict

class ToolSchema(BaseModel):
    name: str
    description: str
    parameters: Dict
    output_schema: Dict
    type: Literal["API", "code", "workflow"]

class BaseTool(BaseModel, ABC):
    name: str = Field(..., description="Unique name of the tool")
    description: str = Field(..., description="Description of the tool's functionality")
    input_schema: Dict = Field(default_factory=dict, description="JSON schema for tool input")
    output_schema: Dict = Field(default_factory=dict, description="JSON schema for tool output")
    tool_type: Literal["API", "code", "workflow"] = Field(..., description="Type of the tool")

    model_config = ConfigDict(arbitrary_types_allowed=True)

    @abstractmethod
    async def execute(self, **kwargs) -> Any:
        """Execute the tool with given parameters."""
        pass

    def to_langchain_format(self) -> Dict:
        """Convert tool to LangChain tool format."""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.input_schema,
        }

    def get_schema(self) -> ToolSchema:
        """Get the full schema of the tool."""
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=self.input_schema,
            output_schema=self.output_schema,
            type=self.tool_type,
        )
