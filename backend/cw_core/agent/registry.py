from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from ..errors import Invalid, NotFound
from ..policy.engine import ToolSpec


@dataclass
class ToolContext:
    workspace_id: str
    book_id: Optional[str]
    session_id: str
    run_id: str
    scope: Dict[str, Any]
    clock: Any
    services: Dict[str, Any] = field(default_factory=dict)
    cancel: Any = None
    call_id: str = ""
    op_id: str = ""

    def require(self, name: str) -> Any:
        if name not in self.services:
            from ..errors import CapabilityUnavailable

            raise CapabilityUnavailable(f"tool requires {name}, which this build does not provide")
        return self.services[name]


@dataclass
class Tool:
    spec: ToolSpec
    handler: Callable[[Dict[str, Any], ToolContext], Dict[str, Any]]
    reconcile: Optional[Callable[[Dict[str, Any], ToolContext], Dict[str, Any]]] = None

    def __call__(self, args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
        return self.handler(args, ctx)


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: Dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.spec.id in self._tools:
            raise ValueError(f"duplicate tool id {tool.spec.id}")
        self._tools[tool.spec.id] = tool

    def get(self, tool_id: str) -> Tool:
        tool = self._tools.get(tool_id)
        if tool is None:
            raise NotFound(f"tool {tool_id} is not registered")
        return tool

    def has(self, tool_id: str) -> bool:
        return tool_id in self._tools

    def specs(self) -> List[ToolSpec]:
        return [self._tools[key].spec for key in sorted(self._tools)]

    def contract_catalog(self) -> List[Dict[str, Any]]:
        out = []
        for spec in self.specs():
            item = spec.to_contract()
            item["description"] = spec.description
            out.append(item)
        return out

    def model_tools(self) -> List[Dict[str, Any]]:
        """OpenAI-compatible function catalog."""
        return [
            {
                "type": "function",
                "function": {
                    "name": spec.id.replace(".", "__"),
                    "description": spec.description or spec.id,
                    "parameters": spec.input_schema or {"type": "object", "properties": {}},
                },
            }
            for spec in self.specs()
        ]

    def resolve_model_name(self, name: str) -> str:
        candidate = name.replace("__", ".")
        if candidate in self._tools:
            return candidate
        raise Invalid(f"unknown tool {name!r}")
