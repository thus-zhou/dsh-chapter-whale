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

    def unregister(self, tool_id: str) -> bool:
        return self._tools.pop(tool_id, None) is not None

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

    def model_tools(self, max_risk: Optional[int] = None) -> List[Dict[str, Any]]:
        """OpenAI-compatible function catalog (optionally only tools up to ``max_risk``)."""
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
            if max_risk is None or spec.risk <= max_risk
        ]

    def resolve_model_name(self, name: str) -> str:
        candidate = name.replace("__", ".")
        if candidate in self._tools:
            return candidate
        raise Invalid(f"unknown tool {name!r}")

    def validate_args(self, tool_id: str, args: Dict[str, Any]) -> None:
        """Validate model-supplied args against the tool's declared schema.

        The loop used to pass any JSON object straight to a handler.  That let a
        model add authorization fields (``rootIds``/``bookId``) or undeclared
        switches (``authorApproved``) and made every handler's ``args[...]``
        indexing a crash surface.  Validation is deliberately small (the
        contracts only use the JSON-Schema subset below) but strict about
        unknown keys unless a schema explicitly opts into them.
        """
        if not isinstance(args, dict):
            raise Invalid("arguments must be a JSON object")
        schema = self.get(tool_id).spec.input_schema or {"type": "object"}
        if schema.get("type", "object") != "object":
            raise Invalid("tool schema must describe an object")
        properties = schema.get("properties") or {}
        additional = schema.get("additionalProperties", False)
        if additional is not True:
            unknown = sorted(set(args) - set(properties))
            if unknown:
                raise Invalid(
                    "unknown argument(s): " + ", ".join(unknown),
                    details={"toolId": tool_id, "unknown": unknown},
                )
        for name in schema.get("required") or []:
            if name not in args:
                raise Invalid(f"missing required argument {name!r}")
        types = {
            "string": str,
            "integer": int,
            "number": (int, float),
            "boolean": bool,
            "array": list,
            "object": dict,
        }
        for name, value in args.items():
            expected = (properties.get(name) or {}).get("type")
            if value is None and name not in (schema.get("required") or []):
                continue
            if expected in types and not isinstance(value, types[expected]):
                raise Invalid(f"argument {name!r} must be {expected}")
            if expected == "integer" and isinstance(value, bool):
                raise Invalid(f"argument {name!r} must be integer")
        return None
