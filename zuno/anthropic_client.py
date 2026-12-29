"""Anthropic API provider.

Exposes the same interface as ``BedrockClient`` (Converse-shaped requests,
responses and stream events) so the agent loop does not need to know which
provider it is talking to. Messages are translated to and from the Anthropic
Messages API format at this boundary.
"""
import os

from rich.console import Console

console = Console()

MODELS = {
    "haiku": {"id": os.getenv("ANTHROPIC_HAIKU_MODEL", "claude-haiku-5-5"), "name": "Claude Haiku 5.5", "speed": "⚡⚡⚡", "intelligence": "★★☆☆"},
    "sonnet": {"id": os.getenv("ANTHROPIC_SONNET_MODEL", "claude-sonnet-5-5"), "name": "Claude Sonnet 5.5", "speed": "⚡⚡", "intelligence": "★★★☆"},
    "opus": {"id": os.getenv("ANTHROPIC_OPUS_MODEL", "claude-opus-5-5"), "name": "Claude Opus 5.5", "speed": "⚡", "intelligence": "★★★★"},
}

DEFAULT_MODEL = os.getenv("ANTHROPIC_DEFAULT_MODEL", "sonnet")

# Models that accept the server-side refusal fallback ("default" routing).
_FALLBACK_MODELS = {"claude-sonnet-5-5", "claude-opus-5-5"}
_FALLBACK_BETA = "server-side-fallback-2026-07-01"


# ─── Format translation (Converse <-> Messages API) ────────────────────────

def to_anthropic_tools(tool_config: dict | None) -> list[dict]:
    tools = []
    for tool in (tool_config or {}).get("tools", []):
        spec = tool.get("toolSpec", {})
        tools.append({
            "name": spec["name"],
            "description": spec.get("description", ""),
            "input_schema": spec.get("inputSchema", {}).get("json", {"type": "object", "properties": {}}),
        })
    return tools


def _block_to_anthropic(block: dict) -> dict | None:
    if "text" in block:
        return {"type": "text", "text": block["text"]} if block["text"] else None
    if "toolUse" in block:
        tu = block["toolUse"]
        return {"type": "tool_use", "id": tu["toolUseId"], "name": tu["name"], "input": tu.get("input", {})}
    if "toolResult" in block:
        tr = block["toolResult"]
        content = [
            {"type": "text", "text": c["text"]}
            for c in tr.get("content", [])
            if isinstance(c, dict) and c.get("text")
        ]
        return {
            "type": "tool_result",
            "tool_use_id": tr["toolUseId"],
            "content": content or [{"type": "text", "text": "(empty)"}],
            "is_error": tr.get("status") == "error",
        }
    return None


def _raw_block_to_param(block) -> dict | None:
    """Keep only the fields needed to replay an assistant block."""
    btype = getattr(block, "type", None)
    if btype == "text":
        return {"type": "text", "text": block.text}
    if btype == "tool_use":
        return {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
    if btype == "thinking":
        return {"type": "thinking", "thinking": block.thinking, "signature": block.signature}
    if btype == "redacted_thinking":
        return {"type": "redacted_thinking", "data": block.data}
    return None


def _raw_block_to_converse(block) -> dict | None:
    btype = getattr(block, "type", None)
    if btype == "text":
        return {"text": block.text}
    if btype == "tool_use":
        return {"toolUse": {"toolUseId": block.id, "name": block.name, "input": block.input}}
    return None


def _replay_key(converse_content: list[dict]) -> tuple:
    """Identify an assistant turn by its tool-use IDs, or by its text."""
    ids = tuple(b["toolUse"]["toolUseId"] for b in converse_content if isinstance(b, dict) and "toolUse" in b)
    if ids:
        return ("tools", ids)
    return ("text", "".join(b.get("text", "") for b in converse_content if isinstance(b, dict)))


class AnthropicClient:
    provider = "anthropic"
    provider_label = "the Anthropic API"
    models = MODELS

    def __init__(self, model_key: str = None):
        import anthropic

        self._anthropic = anthropic
        self.client = anthropic.Anthropic()
        self.max_tokens = int(os.getenv("ANTHROPIC_MAX_TOKENS", "16000"))
        self.use_fallback = os.getenv("ANTHROPIC_SERVER_FALLBACK", "true").lower() not in ("0", "false", "no")
        key = model_key or DEFAULT_MODEL
        self._current_model_key = key if key in MODELS else "sonnet"
        self.model_id = os.getenv("ANTHROPIC_MODEL") or MODELS[self._current_model_key]["id"]
        # Full assistant content (including thinking blocks) keyed by turn, so
        # it can be replayed unchanged on the next request.
        self._replay: dict[tuple, list[dict]] = {}

    @property
    def current_model_name(self) -> str:
        return MODELS.get(self._current_model_key, {}).get("name", self.model_id)

    @property
    def current_model_key(self) -> str:
        return self._current_model_key

    def switch_model(self, model_key: str) -> bool:
        if model_key not in MODELS:
            return False
        self.model_id = MODELS[model_key]["id"]
        self._current_model_key = model_key
        return True

    # ─── Request building ────────────────────────────────────────────────

    def to_anthropic_messages(self, messages: list) -> list[dict]:
        out = []
        for msg in messages:
            content = msg.get("content", [])
            if msg.get("role") == "assistant":
                cached = self._replay.get(_replay_key(content))
                if cached:
                    out.append({"role": "assistant", "content": cached})
                    continue
            blocks = [b for b in (_block_to_anthropic(x) for x in content if isinstance(x, dict)) if b]
            if blocks:
                out.append({"role": msg["role"], "content": blocks})
        return out

    def _request_kwargs(self, system_prompt: str, messages: list, tool_config: dict | None) -> dict:
        kwargs = {
            "model": self.model_id,
            "max_tokens": self.max_tokens,
            "system": system_prompt,
            "messages": self.to_anthropic_messages(messages),
        }
        tools = to_anthropic_tools(tool_config)
        if tools:
            kwargs["tools"] = tools
        return kwargs

    def _messages_api(self, kwargs: dict):
        """Return the messages resource to call, adding the refusal fallback when supported."""
        if self.use_fallback and kwargs["model"] in _FALLBACK_MODELS:
            kwargs["betas"] = [_FALLBACK_BETA]
            kwargs["extra_body"] = {"fallbacks": "default"}
            return self.client.beta.messages
        return self.client.messages

    def _remember(self, final_message) -> list[dict]:
        converse_content = [b for b in (_raw_block_to_converse(x) for x in final_message.content) if b]
        replay = [b for b in (_raw_block_to_param(x) for x in final_message.content) if b]
        if replay:
            self._replay[_replay_key(converse_content)] = replay
        return converse_content

    # ─── Public interface (mirrors BedrockClient) ────────────────────────

    def converse(self, system_prompt: str, messages: list, tool_config: dict = None) -> dict:
        kwargs = self._request_kwargs(system_prompt, messages, tool_config)
        api = self._messages_api(kwargs)
        with api.stream(**kwargs) as stream:
            final = stream.get_final_message()
        return {
            "output": {"message": {"role": "assistant", "content": self._remember(final)}},
            "stopReason": final.stop_reason or "end_turn",
        }

    def converse_stream(self, system_prompt: str, messages: list, tool_config: dict = None):
        kwargs = self._request_kwargs(system_prompt, messages, tool_config)
        api = self._messages_api(kwargs)
        manager = api.stream(**kwargs)
        stream = manager.__enter__()  # open the request now so errors surface to the caller
        return self._translate_stream(manager, stream)

    def _translate_stream(self, manager, stream):
        """Yield Converse-shaped stream events from an Anthropic message stream."""
        stop_reason = "end_turn"
        tool_block_indexes: set[int] = set()
        try:
            for event in stream:
                etype = getattr(event, "type", None)
                if etype == "content_block_start":
                    block = event.content_block
                    if block.type == "tool_use":
                        tool_block_indexes.add(event.index)
                        yield {"contentBlockStart": {"start": {"toolUse": {"toolUseId": block.id, "name": block.name}}}}
                elif etype == "content_block_delta":
                    delta = event.delta
                    if delta.type == "text_delta":
                        yield {"contentBlockDelta": {"delta": {"text": delta.text}}}
                    elif delta.type == "input_json_delta":
                        yield {"contentBlockDelta": {"delta": {"toolUse": {"input": delta.partial_json}}}}
                elif etype == "content_block_stop":
                    yield {"contentBlockStop": {}}
                elif etype == "message_delta":
                    if getattr(event.delta, "stop_reason", None):
                        stop_reason = event.delta.stop_reason
            final = stream.get_final_message()
            self._remember(final)
            if stop_reason == "refusal" and not any(getattr(b, "type", "") == "text" for b in final.content):
                yield {"contentBlockDelta": {"delta": {"text": "The model declined to answer this request."}}}
                yield {"contentBlockStop": {}}
            yield {"messageStop": {"stopReason": stop_reason}}
        finally:
            manager.__exit__(None, None, None)

    def test_connection(self) -> bool:
        try:
            response = self.converse(
                system_prompt="You are a helpful assistant.",
                messages=[{"role": "user", "content": [{"text": "Say ok"}]}],
            )
            return response.get("stopReason") in ("end_turn", "max_tokens")
        except Exception as e:
            console.print(f"[red]Anthropic API connection failed: {e}[/red]")
            return False
