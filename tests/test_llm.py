from types import SimpleNamespace

import pytest

from zuno.llm import get_provider


@pytest.fixture
def no_llm_env(monkeypatch):
    for var in ("LLM_PROVIDER", "ANTHROPIC_API_KEY", "BEDROCK_ARN_PREFIX"):
        monkeypatch.delenv(var, raising=False)
    return monkeypatch


def test_provider_selection(no_llm_env):
    assert get_provider() == "anthropic"
    no_llm_env.setenv("BEDROCK_ARN_PREFIX", "prefix")
    assert get_provider() == "bedrock"
    no_llm_env.setenv("LLM_PROVIDER", "anthropic")
    assert get_provider() == "anthropic"
    no_llm_env.setenv("LLM_PROVIDER", "bedrock")
    assert get_provider() == "bedrock"


def test_anthropic_translation_and_replay(no_llm_env):
    pytest.importorskip("anthropic")
    no_llm_env.setenv("ANTHROPIC_API_KEY", "test-key")
    from zuno.anthropic_client import AnthropicClient, to_anthropic_tools

    client = AnthropicClient()
    assert client.model_id == "claude-sonnet-5-5"

    tools = to_anthropic_tools({"tools": [{"toolSpec": {
        "name": "jira_get_bug", "description": "d", "inputSchema": {"json": {"type": "object"}},
    }}]})
    assert tools == [{"name": "jira_get_bug", "description": "d", "input_schema": {"type": "object"}}]

    # Simulate a model turn that thought, then called a tool.
    final = SimpleNamespace(content=[
        SimpleNamespace(type="thinking", thinking="", signature="sig"),
        SimpleNamespace(type="tool_use", id="tu_1", name="jira_get_bug", input={"bug_key": "SHOP-1"}),
    ])
    converse_content = client._remember(final)
    assert converse_content == [{"toolUse": {"toolUseId": "tu_1", "name": "jira_get_bug", "input": {"bug_key": "SHOP-1"}}}]

    history = [
        {"role": "user", "content": [{"text": "check SHOP-1"}]},
        {"role": "assistant", "content": converse_content},
        {"role": "user", "content": [{"toolResult": {"toolUseId": "tu_1", "content": [{"text": "{}"}], "status": "error"}}]},
    ]
    out = client.to_anthropic_messages(history)

    assert out[0] == {"role": "user", "content": [{"type": "text", "text": "check SHOP-1"}]}
    assert out[1]["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig"}
    assert out[1]["content"][1]["type"] == "tool_use"
    assert out[2]["content"][0]["type"] == "tool_result"
    assert out[2]["content"][0]["is_error"] is True


def test_bedrock_region_has_no_hardcoded_default(monkeypatch):
    import zuno.bedrock_client as bc

    captured = {}
    monkeypatch.setattr(bc.boto3, "client", lambda svc, region_name=None: captured.setdefault("r", region_name))
    for var in ("AWS_REGION", "AWS_DEFAULT_REGION"):
        monkeypatch.delenv(var, raising=False)
    bc.BedrockClient(model_id="x")
    assert captured["r"] is None  # boto3 then uses the AWS profile's region

    captured.clear()
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-west-1")
    bc.BedrockClient(model_id="x")
    assert captured["r"] == "eu-west-1"
