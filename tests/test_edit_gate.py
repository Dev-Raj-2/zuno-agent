"""Edits must not be applied in the same turn they were proposed in."""

import json

import pytest

import zuno.agent as agent_mod


class _FakeLLM:
    current_model_name = "fake"
    provider_label = "fake"


@pytest.fixture
def agent(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORY_PATH", str(tmp_path / "memory"))
    monkeypatch.setenv("GIT_REPOS_PATH", str(tmp_path))
    monkeypatch.setattr(agent_mod, "create_llm_client", lambda: _FakeLLM())
    return agent_mod.Agent()


def _call(agent, name, payload):
    out = agent._execute_single_tool({"name": name, "input": payload, "toolUseId": "t1"})
    return out["toolResult"]["status"], json.loads(out["toolResult"]["content"][0]["text"])


def test_apply_in_same_turn_is_refused_then_allowed_after_user_replies(agent, tmp_path):
    target = tmp_path / "pricing.py"
    target.write_text("total = subtotal - discount\n")

    agent._turn = 1  # the user's message that led to the proposal
    status, proposed = _call(agent, "local_propose_edit", {
        "file_path": str(target), "old_text": "- discount", "new_text": "- max(discount, 0)"})
    assert status == "success"
    edit_id = proposed["data"]["edit_id"]

    status, refused = _call(agent, "local_apply_edit", {"edit_id": edit_id})
    assert status == "error" and "Not applied" in refused["error"]
    assert target.read_text() == "total = subtotal - discount\n"

    agent._turn = 2  # the user replied ("yes, apply it")
    status, _ = _call(agent, "local_apply_edit", {"edit_id": edit_id})
    assert status == "success"
    assert target.read_text() == "total = subtotal - max(discount, 0)\n"


def test_apply_unknown_edit_is_refused(agent):
    agent._turn = 3
    status, refused = _call(agent, "local_apply_edit", {"edit_id": "deadbeef"})
    assert status == "error" and "Not applied" in refused["error"]
