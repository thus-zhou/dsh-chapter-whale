"""Default tool bundles assembled by the composition root."""

from __future__ import annotations

from cw_core.agent.registry import ToolRegistry

from .documents.text import register_document_tools
from .models.tools import register_model_tools
from .os_tools.fs import register_fs_tools
from .os_tools.shell import register_shell_tools
from .web.tools import register_web_tools


def register_core_tools(registry: ToolRegistry) -> ToolRegistry:
    register_fs_tools(registry)
    register_document_tools(registry)
    register_web_tools(registry)
    register_shell_tools(registry)
    register_model_tools(registry)
    return registry
