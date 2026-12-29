import pytest

from zuno.tools import registry
from zuno.tools.loader import OPTIONAL_TOOL_GROUPS, register_tools

OPTIONAL_ENV = ["GITHUB_TOKEN", "GITHUB_ORG", "SLACK_WEBHOOK_URL", "GLEAN_MCP_URL", "GLEAN_API_TOKEN"]
CORE = {
    "jira_search_bugs", "jira_get_bug", "jira_add_comment",
    "local_search_code", "local_read_file", "local_git_log", "local_git_blame",
    "local_propose_edit", "local_apply_edit", "local_discard_edit",
    "memory_read", "memory_write",
}
OPTIONAL = {name for spec in OPTIONAL_TOOL_GROUPS.values() for name in spec["tools"]}


@pytest.fixture
def clean_env(monkeypatch):
    for var in OPTIONAL_ENV:
        monkeypatch.delenv(var, raising=False)
    return monkeypatch


def _config_names() -> set[str]:
    return {t["toolSpec"]["name"] for t in registry.get_tool_config()["tools"]}


def test_only_core_tools_without_optional_config(clean_env):
    active = set(register_tools())

    assert CORE <= active
    assert not (OPTIONAL & active)
    assert _config_names() == active


def test_optional_tools_registered_when_configured(clean_env):
    clean_env.setenv("GITHUB_TOKEN", "ghp_test")
    clean_env.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/T/B/X")
    clean_env.setenv("GLEAN_MCP_URL", "https://example.invalid/mcp")
    clean_env.setenv("GLEAN_API_TOKEN", "token")

    active = set(register_tools())

    assert CORE | OPTIONAL <= active


def test_glean_needs_url_and_token(clean_env):
    clean_env.setenv("GLEAN_API_TOKEN", "token")
    active = set(register_tools())
    assert "glean_search" not in active


def test_disabled_tool_cannot_be_executed(clean_env):
    register_tools()
    result = registry.execute("slack_notify", {"message": "hi"})
    assert result["status"] == "error"
    assert "Unknown tool" in result["error"]


def test_extract_file_references_covers_common_languages():
    from zuno.tools.jira_tools import _extract_file_references

    text = (
        "Crash in web/src/components/Cart.tsx:42 and api/app/models/order.rb, "
        "also services/billing.v2/invoice.go:10 and Android/Checkout.kt. "
        "Config lives in config.json and package.json."
    )
    refs = _extract_file_references(text)
    assert "web/src/components/Cart.tsx" in refs
    assert "api/app/models/order.rb" in refs
    assert "services/billing.v2/invoice.go" in refs
    assert "Android/Checkout.kt" in refs
    # .json must not be misread as .js
    assert not any(r.endswith(".js") for r in refs)


def test_extract_stack_trace_detects_go_panic():
    from zuno.tools.jira_tools import _extract_stack_trace

    desc = "Steps...\n```\npanic: runtime error: index out of range\ngoroutine 1 [running]:\n```"
    trace = _extract_stack_trace(desc)
    assert trace and trace.startswith("panic:")
