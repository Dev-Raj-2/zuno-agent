import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from rich.console import Console

from .llm import create_llm_client
from .memory import MemorySystem
from .prompts import build_system_prompt
from .tools import registry

console = Console()

MAX_ITERATIONS = {"cli": 15, "slack": 12}


class CancelledError(Exception):
    pass


class Agent:
    def __init__(self, interface: str = "cli"):
        self.interface = interface
        self.max_iterations = MAX_ITERATIONS.get(interface, 25)
        self.llm = create_llm_client()
        self.memory = MemorySystem()
        self.messages: list[dict] = []
        self.on_tool_start = None
        self.on_tool_end = None
        self.on_thinking = None
        self.on_stream_token = None
        self._last_tool_result = None
        self._cancelled = threading.Event()
        # Approval gate: an edit can only be applied in a later turn than the one that
        # proposed it, so the user always gets to see the diff and reply first.
        self._turn = 0
        self._proposed_in_turn: dict[str, int] = {}
        self._register_tools()

    def _register_tools(self):
        from .tools.loader import register_tools
        register_tools(self.memory)

    def cancel(self):
        self._cancelled.set()

    def run(self, user_message: str) -> str:
        self._cancelled.clear()
        self._turn += 1

        self.messages.append({
            "role": "user",
            "content": [{"text": user_message}]
        })

        system_prompt = build_system_prompt(
            memory_context=self.memory.get_context_for_prompt(user_message),
            current_date=datetime.now().strftime("%Y-%m-%d"),
            model_name=self.llm.current_model_name,
            interface=self.interface,
            available_tools=registry.list_tools(),
            provider_label=self.llm.provider_label,
        )
        tool_config = registry.get_tool_config()
        accumulated_text = []

        for iteration in range(self.max_iterations):
            if self._cancelled.is_set():
                raise CancelledError()

            if self.on_thinking:
                self.on_thinking(iteration)

            wrap_up_at = 10 if self.interface == "cli" else self.max_iterations - 2
            if iteration == wrap_up_at:
                self.messages.append({
                    "role": "user",
                    "content": [{"text": "[SYSTEM: You are approaching the tool call limit. Wrap up NOW — summarize findings and give your best analysis. You MUST call memory_write to save your findings before responding — this is non-negotiable.]"}]
                })

            self._sanitize_messages()
            response = self._converse_with_stream(system_prompt, tool_config)

            if self._cancelled.is_set():
                raise CancelledError()

            stop_reason = response["stop_reason"]
            assistant_message = response["message"]
            self.messages.append(assistant_message)

            if response["text"]:
                accumulated_text.append(response["text"])

            if stop_reason == "tool_use":
                tool_results = self._handle_tool_use_parallel(assistant_message)
                if not tool_results:
                    return "\n\n".join(accumulated_text) or "I ran into an issue processing tools. Could you rephrase?"
                self.messages.append({"role": "user", "content": tool_results})
            else:
                return "\n\n".join(accumulated_text)

        return "\n\n".join(accumulated_text) or "I've reached my investigation limit for this turn. Here's what I have so far."

    def _sanitize_messages(self):
        """Ensure message history is valid for the LLM provider's API.

        Rules:
        1. Messages must alternate user/assistant
        2. Every assistant toolUse block must be followed by a user message with matching toolResult
        3. Every user toolResult must have a preceding assistant toolUse with matching ID
        """
        if not self.messages:
            return

        # Pass 1: Pair tool_use with tool_results, drop orphans
        clean = []
        i = 0
        while i < len(self.messages):
            msg = self.messages[i]
            role = msg.get("role")
            content = msg.get("content", [])

            if role == "assistant":
                tool_use_ids = set(
                    block["toolUse"]["toolUseId"]
                    for block in content
                    if isinstance(block, dict) and "toolUse" in block
                )

                if tool_use_ids:
                    # Check if next message has matching tool results
                    next_msg = self.messages[i + 1] if i + 1 < len(self.messages) else None
                    if next_msg and next_msg.get("role") == "user":
                        next_content = next_msg.get("content", [])
                        result_ids = set(
                            block["toolResult"]["toolUseId"]
                            for block in next_content
                            if isinstance(block, dict) and "toolResult" in block
                        )
                        if tool_use_ids & result_ids:
                            # Valid pair — keep both
                            clean.append(msg)
                            # Only keep results that match
                            valid_results = [
                                block for block in next_content
                                if isinstance(block, dict) and (
                                    ("toolResult" in block and block["toolResult"]["toolUseId"] in tool_use_ids)
                                    or "text" in block
                                )
                            ]
                            clean.append({"role": "user", "content": valid_results})
                            i += 2
                            continue
                        else:
                            # No matching results — drop both tool_use blocks from assistant
                            text_blocks = [b for b in content if isinstance(b, dict) and "text" in b]
                            if text_blocks:
                                clean.append({"role": "assistant", "content": text_blocks})
                            i += 1
                            continue
                    else:
                        # No next user message — drop tool_use blocks, keep text
                        text_blocks = [b for b in content if isinstance(b, dict) and "text" in b]
                        if text_blocks:
                            clean.append({"role": "assistant", "content": text_blocks})
                        i += 1
                        continue

                clean.append(msg)
                i += 1
            elif role == "user":
                has_tool_results = any(
                    isinstance(block, dict) and "toolResult" in block
                    for block in content
                )
                if has_tool_results:
                    # Orphan tool results (no preceding assistant toolUse) — skip
                    if not clean or clean[-1].get("role") != "assistant":
                        i += 1
                        continue
                    prev_tool_ids = set(
                        block["toolUse"]["toolUseId"]
                        for block in clean[-1].get("content", [])
                        if isinstance(block, dict) and "toolUse" in block
                    )
                    if not prev_tool_ids:
                        i += 1
                        continue
                clean.append(msg)
                i += 1
            else:
                clean.append(msg)
                i += 1

        # Pass 2: Ensure alternating roles
        final = []
        for msg in clean:
            if not msg.get("content"):
                continue
            if final and final[-1].get("role") == msg.get("role"):
                if msg.get("role") == "user":
                    final[-1]["content"].extend(msg.get("content", []))
                continue
            final.append(msg)

        # Pass 3: Must start with user, end check
        if final and final[0].get("role") != "user":
            final = final[1:]

        self.messages = final

    def _converse_with_stream(self, system_prompt: str, tool_config: dict) -> dict:
        try:
            stream = self.llm.converse_stream(
                system_prompt=system_prompt,
                messages=self.messages,
                tool_config=tool_config,
            )
        except Exception:
            response = self.llm.converse(
                system_prompt=system_prompt,
                messages=self.messages,
                tool_config=tool_config,
            )
            msg = response["output"]["message"]
            return {
                "stop_reason": response["stopReason"],
                "message": msg,
                "text": self._extract_text(msg),
            }

        content_blocks = []
        current_text = ""
        current_tool_use = None
        current_tool_input_json = ""
        stop_reason = "end_turn"

        for event in stream:
            if self._cancelled.is_set():
                raise CancelledError()

            if "contentBlockStart" in event:
                start = event["contentBlockStart"]["start"]
                if "toolUse" in start:
                    current_tool_use = {
                        "toolUseId": start["toolUse"]["toolUseId"],
                        "name": start["toolUse"]["name"],
                    }
                    current_tool_input_json = ""

            elif "contentBlockDelta" in event:
                delta = event["contentBlockDelta"]["delta"]
                if "text" in delta:
                    chunk = delta["text"]
                    current_text += chunk
                    if self.on_stream_token:
                        self.on_stream_token(chunk)
                elif "toolUse" in delta:
                    current_tool_input_json += delta["toolUse"].get("input", "")

            elif "contentBlockStop" in event:
                if current_tool_use:
                    try:
                        tool_input = json.loads(current_tool_input_json) if current_tool_input_json else {}
                    except json.JSONDecodeError:
                        tool_input = {}
                    current_tool_use["input"] = tool_input
                    content_blocks.append({"toolUse": current_tool_use})
                    current_tool_use = None
                    current_tool_input_json = ""
                elif current_text:
                    content_blocks.append({"text": current_text})
                    current_text = ""

            elif "messageStop" in event:
                stop_reason = event["messageStop"].get("stopReason", "end_turn")

        if current_text:
            content_blocks.append({"text": current_text})

        message = {"role": "assistant", "content": content_blocks}
        full_text = "".join(b.get("text", "") for b in content_blocks)

        return {
            "stop_reason": stop_reason,
            "message": message,
            "text": full_text,
        }

    def _handle_tool_use_parallel(self, assistant_message: dict) -> list[dict]:
        tool_calls = []
        for block in assistant_message["content"]:
            if "toolUse" in block:
                tool_calls.append(block["toolUse"])

        if not tool_calls:
            return []

        if len(tool_calls) == 1:
            return [self._execute_single_tool(tool_calls[0])]

        results = [None] * len(tool_calls)

        def run_tool(index, tool_use):
            results[index] = self._execute_single_tool(tool_use)

        with ThreadPoolExecutor(max_workers=min(len(tool_calls), 4)) as executor:
            futures = []
            for i, tool_use in enumerate(tool_calls):
                futures.append(executor.submit(run_tool, i, tool_use))
            for f in futures:
                f.result()

        return [r for r in results if r is not None]

    def _execute_single_tool(self, tool_use: dict) -> dict:
        tool_name = tool_use["name"]
        tool_input = tool_use["input"]
        tool_use_id = tool_use["toolUseId"]

        if self.on_tool_start:
            self.on_tool_start(tool_name, tool_input)

        result = self._gated_execute(tool_name, tool_input)
        summary = self._summarize_tool_result(tool_name, result)

        if self.on_tool_end:
            self.on_tool_end(tool_name, result.get("status") == "success", summary)

        result_text = json.dumps(result, default=str)
        if len(result_text) > 4000:
            result_text = result_text[:4000] + "\n...[truncated]"

        return {
            "toolResult": {
                "toolUseId": tool_use_id,
                "content": [{"text": result_text}],
                "status": "success" if result.get("status") == "success" else "error"
            }
        }

    def _gated_execute(self, tool_name: str, tool_input: dict) -> dict:
        if tool_name == "local_apply_edit":
            edit_id = str(tool_input.get("edit_id", ""))
            proposed = self._proposed_in_turn.get(edit_id)
            if proposed is None or proposed >= self._turn:
                return {
                    "status": "error",
                    "error": (
                        "Not applied: the user has not replied since this edit was proposed. "
                        "Show them the diff and wait for their approval in their next message."
                    ),
                }
        result = registry.execute(tool_name, tool_input)
        if tool_name == "local_propose_edit" and result.get("status") == "success":
            data = result.get("data")
            if isinstance(data, dict) and data.get("edit_id"):
                self._proposed_in_turn[str(data["edit_id"])] = self._turn
        elif tool_name == "local_apply_edit" and result.get("status") == "success":
            self._proposed_in_turn.pop(str(tool_input.get("edit_id", "")), None)
        return result

    def _summarize_tool_result(self, tool_name: str, result: dict) -> str:
        status = result.get("status", "")
        data = result.get("data")

        if status == "error":
            err = result.get("error", "unknown error")
            return f"error: {err[:60]}"

        if data is None:
            return ""

        if tool_name == "local_search_code":
            if isinstance(data, list):
                count = len(data)
                if count == 0:
                    return "no matches"
                repos = set(r.get("repo", "") for r in data if isinstance(r, dict))
                return f"{count} matches in {', '.join(repos)}"
        elif tool_name == "local_read_file":
            if isinstance(data, dict):
                lines = data.get("total_lines", "?")
                return f"{lines} lines"
        elif tool_name == "jira_search_bugs":
            if isinstance(data, list):
                return f"{len(data)} bugs found"
        elif tool_name == "jira_get_bug":
            if isinstance(data, dict):
                status_val = data.get("status", "")
                summary = data.get("summary", "")[:40]
                return f"{status_val}: {summary}"
        elif tool_name == "memory_read":
            if isinstance(data, list):
                return f"{len(data)} results" if data else "nothing found"
            if isinstance(data, str) and "No relevant" in data:
                return "nothing found"
        elif tool_name == "memory_write":
            return "saved"
        elif tool_name == "glean_search":
            if isinstance(data, str):
                doc_count = data.count("datasource:")
                if doc_count:
                    return f"{doc_count} docs found"
                return "results returned"
        elif tool_name == "glean_chat":
            if isinstance(data, str):
                return f"{len(data)} chars response"
        elif tool_name == "local_git_log":
            if isinstance(data, list):
                return f"{len(data)} commits"
        elif tool_name == "local_git_blame":
            if isinstance(data, list):
                return f"{len(data)} lines"
        elif tool_name == "slack_notify":
            return "posted"
        elif tool_name == "local_propose_edit":
            if isinstance(data, dict):
                edit_id = data.get("edit_id", "")
                return f"proposed ({edit_id})"
        elif tool_name == "local_apply_edit":
            if isinstance(data, dict) and data.get("applied"):
                return "applied"
        elif tool_name == "local_discard_edit":
            return "discarded"

        return ""

    def _extract_text(self, message: dict) -> str:
        parts = []
        for block in message.get("content", []):
            if "text" in block:
                parts.append(block["text"])
        return "\n".join(parts)

    def clear_history(self):
        self.messages = []

    def initialize(self) -> bool:
        from .auth import run_health_check
        results = run_health_check(verbose=True)
        if not results.get("llm"):
            return False
        if not self.llm.test_connection():
            return False
        self.memory.load_all()
        return True
