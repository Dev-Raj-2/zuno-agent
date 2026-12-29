from zuno.prompts import DEFAULT_PROJECT_NAME, build_system_prompt, load_project_context

CORE_TOOLS = ["jira_get_bug", "local_search_code", "memory_read", "memory_write"]


def _build(**kwargs):
    defaults = dict(memory_context="(none)", current_date="2026-01-01", available_tools=CORE_TOOLS)
    defaults.update(kwargs)
    return build_system_prompt(**defaults)


def test_context_file_is_injected(tmp_path, monkeypatch):
    context = tmp_path / "context.md"
    # Braces must survive templating untouched.
    context.write_text("## Stack\nThe orders service uses {curly} config keys.\n")
    monkeypatch.setenv("PROJECT_CONTEXT_FILE", str(context))
    monkeypatch.setenv("PROJECT_NAME", "Acme Store")

    prompt = _build()

    assert "The orders service uses {curly} config keys." in prompt
    assert "expert AI bug investigator for Acme Store" in prompt
    assert load_project_context() .startswith("## Stack")


def test_missing_context_file_falls_back(monkeypatch):
    monkeypatch.delenv("PROJECT_CONTEXT_FILE", raising=False)
    monkeypatch.delenv("PROJECT_NAME", raising=False)

    prompt = _build()

    assert "No project context file was provided" in prompt
    assert f"bug investigator for {DEFAULT_PROJECT_NAME}" in prompt


def test_optional_tools_shape_prompt(monkeypatch):
    monkeypatch.setenv("SLACK_CHANNEL", "#triage")

    core_only = _build(project_context="ctx")
    assert "glean_search" not in core_only
    assert "Post to #triage" not in core_only

    with_optional = _build(project_context="ctx", available_tools=CORE_TOOLS + ["slack_notify", "glean_search"])
    assert "**glean_search**" in with_optional
    assert "Post to #triage" in with_optional


def test_slack_interface_adds_speed_constraint():
    prompt = _build(project_context="ctx", interface="slack")
    assert "SLACK SPEED CONSTRAINT" in prompt
    assert "Add a comment to the Jira ticket" in prompt


def test_provider_label_is_rendered():
    prompt = _build(project_context="ctx", model_name="Claude Sonnet 5.5", provider_label="the Anthropic API")
    assert "Claude Sonnet 5.5 (Anthropic) via the Anthropic API" in prompt
