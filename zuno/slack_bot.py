import os
import re
import random
import threading
import time

from rich.console import Console

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler
from slack_sdk import WebClient

from .agent import Agent, CancelledError
from .tools.slack_tools import _md_to_slack

console = Console()


GREETINGS = {"hi", "hello", "hey", "yo", "sup", "howdy", "hola", "whats up", "what's up"}

GREETING_RESPONSES = [
    "Hey! What can I help with?",
    "What's up? Got a bug for me?",
    "Hey there! Point me at something and I'll dig in.",
    "Present! What are we looking at?",
    "Yo! Ready when you are.",
]

ACKNOWLEDGEMENTS = {"thanks", "thank you", "thx", "ty", "cool", "got it", "nice", "perfect",
                    "awesome", "great", "ok", "okay", "k", "cheers", "appreciated", "good job",
                    "well done", "nailed it", "that helps", "makes sense"}

ACKNOWLEDGEMENT_RESPONSES = [
    "Anytime! Hit me up when the next one lands.",
    "Happy to help! You know where to find me.",
    "No problem, Dev. Ping me when you need me.",
    "Cheers! Ready when you are.",
]

THINKING_MESSAGES = [
    "On it... give me a moment.",
    "Let me dig into that...",
    "Pulling on that thread...",
    "Investigating... one sec.",
    "Looking into it now...",
]


ALLOWED_CHANNEL = os.getenv("SLACK_ALLOWED_CHANNEL", "")

app = App(token=os.getenv("SLACK_BOT_TOKEN"))

# Thread-keyed conversation contexts (thread_ts -> Agent instance)
_thread_agents: dict[str, Agent] = {}
_thread_lock = threading.Lock()

SLACK_MODEL = os.getenv("SLACK_BOT_MODEL", "sonnet")

# Pre-warmed shared state (initialized once at bot startup)
_shared_memory = None


def _init_shared():
    """Initialize shared resources once at bot startup."""
    global _shared_memory
    from .auth import run_health_check
    from .memory import MemorySystem

    run_health_check(verbose=True)
    _shared_memory = MemorySystem()
    _shared_memory.load_all()


def _attach_logging(agent: Agent, thread_ts: str):
    """Wire agent callbacks to print live investigation progress to terminal."""
    short_ts = thread_ts[-6:]

    def on_thinking(iteration):
        console.print(f"  [dim][{short_ts}] iteration {iteration + 1}...[/dim]")

    def on_tool_start(tool_name, tool_input):
        args_preview = ""
        if isinstance(tool_input, dict):
            first_val = next(iter(tool_input.values()), "")
            if isinstance(first_val, str):
                args_preview = first_val[:60]
        console.print(f"  [cyan][{short_ts}][/cyan] [bold]{tool_name}[/bold]({args_preview})")

    def on_tool_end(tool_name, success, summary):
        status = "[green]OK[/green]" if success else "[red]FAIL[/red]"
        console.print(f"  [cyan][{short_ts}][/cyan]   -> {status} {summary}")

    agent.on_thinking = on_thinking
    agent.on_tool_start = on_tool_start
    agent.on_tool_end = on_tool_end


def _get_agent_for_thread(thread_ts: str) -> Agent:
    with _thread_lock:
        if thread_ts not in _thread_agents:
            agent = Agent(interface="slack")
            agent.memory = _shared_memory
            agent.llm.switch_model(SLACK_MODEL)
            _attach_logging(agent, thread_ts)
            _thread_agents[thread_ts] = agent
        else:
            _trim_thread_history(_thread_agents[thread_ts])
        return _thread_agents[thread_ts]


def _trim_thread_history(agent: Agent):
    """Keep only text-based user/assistant exchanges, drop internal tool call history.
    This prevents context bloat across multiple @Zuno calls in a thread."""
    trimmed = []
    for msg in agent.messages:
        content = msg.get("content", [])
        has_tool = any(
            isinstance(b, dict) and ("toolUse" in b or "toolResult" in b)
            for b in content
        )
        if has_tool:
            text_blocks = [b for b in content if isinstance(b, dict) and "text" in b]
            if text_blocks:
                trimmed.append({"role": msg["role"], "content": text_blocks})
        else:
            trimmed.append(msg)

    # Keep last 10 exchanges max to avoid token overflow
    if len(trimmed) > 20:
        trimmed = trimmed[-20:]

    agent.messages = trimmed


def _strip_mention(text: str) -> str:
    return re.sub(r"<@[A-Z0-9]+>", "", text).strip()


def _truncate(text: str, limit: int = 3000) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n\n_...response truncated_"


@app.event("app_mention")
def handle_mention(event, say, client: WebClient):
    channel = event.get("channel", "")
    thread_ts = event.get("thread_ts") or event.get("ts")
    user_text = _strip_mention(event.get("text", ""))

    # Channel whitelist
    if ALLOWED_CHANNEL and channel != ALLOWED_CHANNEL:
        say(
            text="Hey! I only operate in <#" + ALLOWED_CHANNEL + ">. Find me there.",
            channel=channel,
            thread_ts=thread_ts,
        )
        try:
            client.conversations_leave(channel=channel)
        except Exception:
            pass
        return

    if not user_text:
        say(text="You rang? What can I help with?", channel=channel, thread_ts=thread_ts)
        return

    # Quick greeting — respond instantly, no investigation needed
    if user_text.lower().rstrip("!?.") in GREETINGS:
        say(text=random.choice(GREETING_RESPONSES), channel=channel, thread_ts=thread_ts)
        return

    # Acknowledgement — don't re-investigate
    if user_text.lower().rstrip("!?.") in ACKNOWLEDGEMENTS:
        say(text=random.choice(ACKNOWLEDGEMENT_RESPONSES), channel=channel, thread_ts=thread_ts)
        return

    # Post a "thinking" message
    thinking_msg = client.chat_postMessage(
        channel=channel,
        thread_ts=thread_ts,
        text=random.choice(THINKING_MESSAGES),
    )
    thinking_ts = thinking_msg["ts"]

    # Run the agent in a thread with timeout
    timed_out = threading.Event()

    def run_investigation():
        short_ts = thread_ts[-6:]
        console.print(f"\n[bold yellow][{short_ts}] Investigation started[/bold yellow]")
        console.print(f"  [dim]user:[/dim] {user_text[:100]}")
        start = time.time()

        try:
            agent = _get_agent_for_thread(thread_ts)
            response = agent.run(user_text)
            elapsed = time.time() - start
            slack_text = _md_to_slack(response)
            slack_text = _truncate(slack_text)

            client.chat_update(
                channel=channel,
                ts=thinking_ts,
                text=slack_text,
            )
            console.print(f"[bold green][{short_ts}] Done[/bold green] ({elapsed:.1f}s)")
        except CancelledError:
            elapsed = time.time() - start
            if not timed_out.is_set():
                client.chat_update(
                    channel=channel,
                    ts=thinking_ts,
                    text="Investigation cancelled.",
                )
                console.print(f"[bold red][{short_ts}] Cancelled[/bold red] ({elapsed:.1f}s)")
            else:
                console.print(f"[bold red][{short_ts}] Timed out[/bold red] ({elapsed:.1f}s)")
        except Exception as e:
            elapsed = time.time() - start
            console.print(f"[bold red][{short_ts}] Error:[/bold red] {str(e)[:100]} ({elapsed:.1f}s)")
            console.print("  [dim]Retrying with clean history...[/dim]")
            agent = _get_agent_for_thread(thread_ts)
            agent.clear_history()
            try:
                response = agent.run(user_text)
                slack_text = _md_to_slack(response)
                slack_text = _truncate(slack_text)
                client.chat_update(
                    channel=channel,
                    ts=thinking_ts,
                    text=slack_text,
                )
                console.print(f"[bold green][{short_ts}] Retry succeeded[/bold green]")
            except Exception as retry_err:
                client.chat_update(
                    channel=channel,
                    ts=thinking_ts,
                    text=f"Something went wrong: {str(retry_err)[:200]}",
                )
                console.print(f"[bold red][{short_ts}] Retry failed:[/bold red] {str(retry_err)[:100]}")

    worker = threading.Thread(target=run_investigation, daemon=True)
    worker.start()

    # Timeout guard — if still running after 2 min, notify user
    def timeout_guard():
        worker.join(timeout=120)
        if worker.is_alive():
            timed_out.set()
            try:
                agent = _get_agent_for_thread(thread_ts)
                agent.cancel()
                client.chat_update(
                    channel=channel,
                    ts=thinking_ts,
                    text="Investigation timed out (2 min). Try a more specific question or break it down.",
                )
            except Exception:
                pass

    threading.Thread(target=timeout_guard, daemon=True).start()


def start_bot():
    _init_shared()
    handler = SocketModeHandler(app, os.getenv("SLACK_APP_TOKEN"))
    print("Zuno bot is online. Listening for @mentions...")
    handler.start()
