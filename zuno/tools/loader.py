"""Decides which tools are exposed to the model based on configuration.

Core tools (Jira, local code, memory) are always available. Optional
integrations are only exposed when their configuration is present.
"""
import os

from . import registry

OPTIONAL_TOOL_GROUPS = {
    "github": {
        "tools": ["github_search_code", "github_read_file", "github_list_repos"],
        "env": ["GITHUB_TOKEN"],
    },
    "slack": {
        "tools": ["slack_notify"],
        "env": ["SLACK_WEBHOOK_URL"],
    },
    "glean": {
        "tools": ["glean_search", "glean_chat"],
        "env": ["GLEAN_MCP_URL", "GLEAN_API_TOKEN"],
    },
}


def is_configured(group: str) -> bool:
    return all(os.getenv(var, "").strip() for var in OPTIONAL_TOOL_GROUPS[group]["env"])


def register_tools(memory=None) -> list[str]:
    """Import every tool module, then enable/disable optional groups.

    Returns the list of active tool names.
    """
    from . import (  # noqa: F401
        github_tools,
        glean_tools,
        jira_tools,
        local_code_tools,
        memory_tools,
        slack_tools,
    )

    for group, spec in OPTIONAL_TOOL_GROUPS.items():
        enabled = is_configured(group)
        for name in spec["tools"]:
            registry.set_enabled(name, enabled)

    if memory is not None:
        memory_tools.set_memory_system(memory)

    return registry.list_tools()
