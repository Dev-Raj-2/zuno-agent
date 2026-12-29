from dataclasses import dataclass
from typing import Callable, Any


@dataclass
class ToolDefinition:
    name: str
    description: str
    parameters_schema: dict
    handler: Callable[..., Any]


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, ToolDefinition] = {}
        self._disabled: set[str] = set()

    def register(self, name: str, description: str, parameters_schema: dict):
        def decorator(func: Callable):
            self._tools[name] = ToolDefinition(
                name=name,
                description=description,
                parameters_schema=parameters_schema,
                handler=func
            )
            return func
        return decorator

    def set_enabled(self, name: str, enabled: bool):
        """Enable or disable a registered tool (used for optional integrations)."""
        if enabled:
            self._disabled.discard(name)
        else:
            self._disabled.add(name)

    def _active(self) -> list[ToolDefinition]:
        return [t for name, t in self._tools.items() if name not in self._disabled]

    def get_tool_config(self) -> dict:
        tools = []
        for tool_def in self._active():
            tools.append({
                "toolSpec": {
                    "name": tool_def.name,
                    "description": tool_def.description,
                    "inputSchema": {
                        "json": tool_def.parameters_schema
                    }
                }
            })
        return {"tools": tools}

    def execute(self, name: str, tool_input: dict) -> dict:
        if name not in self._tools or name in self._disabled:
            return {"status": "error", "error": f"Unknown tool: {name}"}
        try:
            result = self._tools[name].handler(**tool_input)
            return {"status": "success", "data": result}
        except Exception as e:
            return {"status": "error", "error": str(e)}

    def list_tools(self) -> list[str]:
        return [t.name for t in self._active()]

    def get_tool_description(self, name: str) -> str:
        if name in self._tools:
            return self._tools[name].description
        return ""


registry = ToolRegistry()
