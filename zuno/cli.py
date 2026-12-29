import sys
import json
import random
import threading
import select
import tty
import termios
from pathlib import Path
from datetime import datetime

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.live import Live
from rich.spinner import Spinner
from rich.rule import Rule
from rich.theme import Theme
from rich import box
from prompt_toolkit import PromptSession
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.history import FileHistory
from prompt_toolkit.formatted_text import HTML

from .agent import Agent, CancelledError
from .prompts import get_project_name
from .tools import registry

SESSIONS_DIR = Path.home() / ".zuno_sessions"

custom_theme = Theme({
    "accent": "bright_cyan",
    "success": "#50fa7b",
    "warning": "#f1fa8c",
    "danger": "#ff5555",
    "muted": "grey62",
    "tool.name": "#bd93f9",
    "tool.arg": "#8be9fd",
    "agent.border": "#50fa7b",
    "user.color": "#ffb86c",
    "banner.border": "#6272a4",
    "banner.title": "#f8f8f2",
    "banner.subtitle": "#6272a4",
    "gutter": "#44475a",
    "zuno": "#50fa7b",
})

console = Console(theme=custom_theme)
HISTORY_FILE = Path.home() / ".bug_analyzer_agent_history"

# ─── Zuno's personality ──────────────────────────────────────────────────

GREETINGS = [
    "I'm Zuno — your AI agent for hunting bugs. Point me at something, Dev! 👋",
    "Zuno online. Your AI-powered bug investigator, ready to dig in. 🧠",
    "Your AI agent is live! Got a bug that needs squashing, Dev?",
    "AI agent Zuno reporting for duty. What are we investigating today? ⚡",
    "Zuno here — I search code, read Jira, dig through docs. What's broken, Dev?",
]

ZUNO_REACTIONS = [
    "On it, Dev! Let me dig into that...",
    "Interesting one, Dev. Let me trace this...",
    "Got it. Give me a sec to investigate...",
    "Hmm, let me pull on that thread...",
    "Roger that. Diving in now...",
]

ZUNO_CANCEL = [
    "Alright Dev, stopping. I was onto something though 👀",
    "Pulled back. Let me know when you're ready to go again.",
    "Stopped! Got distracted by some interesting code in there...",
    "Okay okay, I'll stop. You're the boss, Dev.",
]

ZUNO_GOODBYE = [
    "Later, Dev! 🤙 Don't let those bugs multiply while I'm gone.",
    "Peace out! Remember — if it's broken at 2am, I don't sleep. Just say the word.",
    "Catch you later, Dev. I'll keep those patterns in memory for next time.",
    "👋 Until next time. The bugs aren't going anywhere... unfortunately.",
    "Signing off. Go ship some code, Dev — I'll be here when things break.",
]

ZUNO_NAME_CALLED = [
    "You rang? 🧠 What can I do for you, Dev?",
    "Present! What's on your mind?",
    "I'm here! What do you need?",
    "Zuno at your service. What are we looking at?",
    "Yeah? I'm listening, Dev.",
]


def _time_greeting() -> str:
    hour = datetime.now().hour
    if hour < 12:
        return "morning"
    elif hour < 17:
        return "afternoon"
    else:
        return "evening"


class CLI:
    def __init__(self):
        self.agent = Agent()
        self.agent.on_tool_start = self._on_tool_start
        self.agent.on_tool_end = self._on_tool_end
        self.agent.on_thinking = self._on_thinking
        self._live = None
        self._streaming_started = False
        self._stream_buffer = ""
        self._tool_count = 0
        self._start_time = None
        self._setup_prompt()

    def _setup_prompt(self):
        bindings = KeyBindings()

        @bindings.add("enter")
        def _(event):
            event.current_buffer.validate_and_handle()

        @bindings.add("escape", "enter")
        def _(event):
            event.current_buffer.insert_text("\n")

        @bindings.add("c-j")
        def _(event):
            event.current_buffer.insert_text("\n")

        self.session = PromptSession(
            history=FileHistory(str(HISTORY_FILE)),
            key_bindings=bindings,
            multiline=False,
        )

    # ─── Callbacks from Agent ────────────────────────────────────────────

    def _on_thinking(self, iteration: int):
        if self._live and not self._streaming_started:
            elapsed = (datetime.now() - self._start_time).seconds if self._start_time else 0
            time_str = f"{elapsed}s" if elapsed > 0 else ""
            spinner_text = Text.assemble(
                ("  ", ""),
                ("⚡ ", "#f1fa8c"),
                ("Thinking", "#f1fa8c"),
                (f" step {iteration + 1}", "#6272a4"),
                (f"  {time_str}", "#6272a4") if time_str else ("", ""),
            )
            self._live.update(Spinner("dots12", text=spinner_text, style="#f1fa8c"))

    def _on_tool_start(self, tool_name: str, tool_input: dict):
        self._tool_count += 1
        if self._live:
            icon = self._get_tool_icon(tool_name)
            input_str = self._format_input_short(tool_input)
            self._live.update(Spinner("dots12", text=Text.assemble(
                ("  ", ""),
                (f"{icon} ", ""),
                (f"{tool_name}", "#6272a4"),
                ("  ", ""),
                (f"{input_str}", "#44475a"),
            ), style="#6272a4"))

    def _on_tool_end(self, tool_name: str, success: bool, summary: str = ""):
        pass

    # ─── Tool display helpers ────────────────────────────────────────────

    def _get_tool_icon(self, tool_name: str) -> str:
        icons = {
            "jira_search_bugs": "🎫",
            "jira_get_bug": "🐛",
            "jira_add_comment": "💬",
            "local_search_code": "🔎",
            "local_read_file": "📄",
            "local_propose_edit": "✏️",
            "local_apply_edit": "✅",
            "local_discard_edit": "🗑️",
            "local_git_log": "📜",
            "local_git_blame": "👤",
            "slack_notify": "📢",
            "memory_read": "🧠",
            "memory_write": "💾",
            "glean_search": "🌐",
            "glean_chat": "💡",
        }
        return icons.get(tool_name, "🔧")

    def _format_input_short(self, tool_input: dict) -> str:
        parts = []
        for k, v in tool_input.items():
            val = f'"{v}"' if isinstance(v, str) else str(v)
            if len(val) > 40:
                val = val[:37] + '..."'
            parts.append(f"{k}={val}")
        return ", ".join(parts)

    # ─── Zuno interaction ────────────────────────────────────────────────

    def _is_calling_zuno(self, text: str) -> bool:
        lower = text.lower().strip()
        zuno_triggers = ["zuno", "hey zuno", "hi zuno", "yo zuno"]
        return any(lower == t or lower.startswith(t + " ") or lower.startswith(t + ",") for t in zuno_triggers)

    def _handle_zuno_call(self, user_input: str):
        stripped = user_input.lower().strip()
        # Pure greeting — no actual question
        for trigger in ["zuno", "hey zuno", "hi zuno", "yo zuno"]:
            stripped = stripped.removeprefix(trigger).strip(" ,!.")

        if not stripped:
            console.print()
            self._zuno_says(random.choice(ZUNO_NAME_CALLED))
            return True
        return False

    def _zuno_says(self, message: str):
        console.print(f"  [#50fa7b bold]🧠 Zuno:[/#50fa7b bold] [#f8f8f2]{message}[/#f8f8f2]")

    # ─── Agent execution with cancel ─────────────────────────────────────

    def _run_agent_with_cancel(self, user_input: str) -> str | None:
        result = {"response": None, "error": None}
        self._streaming_started = False
        self._stream_buffer = ""
        self._start_time = datetime.now()

        def on_token(token: str):
            self._stream_buffer += token
            if not self._streaming_started:
                self._streaming_started = True
            if self._live and self._streaming_started:
                preview = self._stream_buffer[:80].replace("\n", " ")
                if len(self._stream_buffer) > 80:
                    preview += "..."
                self._live.update(Text.assemble(
                    ("  ", ""),
                    ("✍ ", "#50fa7b"),
                    (preview, "#f8f8f2 italic"),
                ))

        self.agent.on_stream_token = on_token

        def agent_worker():
            try:
                result["response"] = self.agent.run(user_input)
            except CancelledError:
                result["error"] = "cancelled"
            except Exception as e:
                result["error"] = str(e)

        agent_thread = threading.Thread(target=agent_worker, daemon=True)

        # Show a Zuno-flavored thinking message
        thinking_msg = random.choice(ZUNO_REACTIONS)
        console.print(f"  [#6272a4 italic]{thinking_msg}[/#6272a4 italic]")
        console.print()

        with Live(
            Spinner("dots12", text=Text.assemble(
                ("  ", ""),
                ("⚡ ", "#f1fa8c"),
                ("Thinking...", "#f1fa8c"),
            ), style="#f1fa8c"),
            console=console,
            refresh_per_second=12,
            transient=True,
        ) as live:
            self._live = live
            agent_thread.start()

            old_settings = termios.tcgetattr(sys.stdin)
            try:
                tty.setcbreak(sys.stdin.fileno())
                while agent_thread.is_alive():
                    agent_thread.join(timeout=0.05)
                    if select.select([sys.stdin], [], [], 0)[0]:
                        ch = sys.stdin.read(1)
                        if ch == '\x1b':
                            self.agent.cancel()
                            agent_thread.join(timeout=5)
                            break
            finally:
                termios.tcsetattr(sys.stdin, termios.TCSADRAIN, old_settings)

            if self._live:
                self._live = None

        self.agent.on_stream_token = None

        if result["error"] == "cancelled":
            if self._stream_buffer:
                sys.stdout.write("\n")
                sys.stdout.flush()
                return self._stream_buffer
            console.print()
            self._zuno_says(random.choice(ZUNO_CANCEL))
            return None
        elif result["error"]:
            console.print()
            console.print(f"[danger bold]  ✗ Error:[/danger bold] [danger]{result['error']}[/danger]")
            return None

        if self._streaming_started:
            sys.stdout.write("\n")
            sys.stdout.flush()

        return result["response"]

    # ─── Main loop ───────────────────────────────────────────────────────

    def run(self):
        self._print_banner()

        if not self.agent.initialize():
            console.print("[danger bold]  ✗ Zuno couldn't start up.[/danger bold]")
            console.print("[danger]    Check your LLM provider credentials and .env config.[/danger]")
            console.print("[dim]    New here? cp config/.env.example config/.env, then set ANTHROPIC_API_KEY,[/dim]")
            console.print("[dim]    JIRA_URL, JIRA_EMAIL, JIRA_API_TOKEN and GIT_REPOS_PATH. See README → Configuration.[/dim]")
            sys.exit(1)

        self._print_greeting()
        console.print()
        self._print_quick_start()

        while True:
            try:
                console.print()
                user_input = self.session.prompt(
                    HTML("<b><style fg='#ffb86c'>Dev</style> <style fg='#ffb86c'>❯</style></b> ")
                ).strip()
                if not user_input:
                    continue
                if user_input.lower() in ("exit", "quit", "q", "/exit", "/quit"):
                    self._print_goodbye()
                    break
                if user_input.startswith("/"):
                    self._handle_command(user_input)
                    continue

                # Check if just calling Zuno's name
                if self._handle_zuno_call(user_input):
                    continue

                # Normal message — run agent
                console.print()
                console.print(Rule(characters="─", style="#44475a"))
                console.print(Text.assemble(
                    ("  ", ""),
                    ("Esc", "#6272a4"),
                    (" to cancel", "#6272a4"),
                ))
                console.print()
                self._tool_count = 0

                response = self._run_agent_with_cancel(user_input)

                if response is None:
                    continue

                # Final rendered panel
                console.print()
                elapsed = (datetime.now() - self._start_time).seconds
                subtitle_parts = []
                if self._tool_count:
                    subtitle_parts.append(f"⚙ {self._tool_count} tools")
                subtitle_parts.append(f"{elapsed}s")
                subtitle_parts.append(datetime.now().strftime("%H:%M"))
                subtitle = " · ".join(subtitle_parts)

                console.print(Panel(
                    Markdown(response),
                    title="[#50fa7b bold]🧠 Zuno[/#50fa7b bold]",
                    subtitle=f"[#6272a4]{subtitle}[/#6272a4]",
                    box=box.HORIZONTALS,
                    border_style="#50fa7b",
                    padding=(1, 2),
                ))

            except KeyboardInterrupt:
                if self._live:
                    self._live.stop()
                    self._live = None
                self.agent.cancel()
                console.print("\n[muted]  (Interrupted — type /exit to quit)[/muted]")
            except EOFError:
                break
            except Exception as e:
                if self._live:
                    self._live.stop()
                    self._live = None
                console.print(f"\n[danger bold]  ✗ Error:[/danger bold] [danger]{e}[/danger]")

    # ─── Session persistence ────────────────────────────────────────────

    def _save_session(self, name: str = None):
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        if not self.agent.messages:
            self._zuno_says("Nothing to save — session is empty.")
            return

        session_name = name or datetime.now().strftime("%Y%m%d_%H%M%S")
        session_data = {
            "name": session_name,
            "model": self.agent.llm.current_model_key,
            "messages": self.agent.messages,
            "saved_at": datetime.now().isoformat(),
            "message_count": len(self.agent.messages),
        }
        file_path = SESSIONS_DIR / f"{session_name}.json"
        file_path.write_text(json.dumps(session_data, default=str, indent=2))
        self._zuno_says(f"Session saved as [#8be9fd]{session_name}[/#8be9fd] ({len(self.agent.messages)} messages)")

    def _resume_session(self, name: str = None):
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        if name:
            file_path = SESSIONS_DIR / f"{name}.json"
            if not file_path.exists():
                self._zuno_says(f"No session named '{name}' found.")
                return
        else:
            sessions = sorted(SESSIONS_DIR.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
            if not sessions:
                self._zuno_says("No saved sessions found.")
                return
            file_path = sessions[0]

        data = json.loads(file_path.read_text())
        self.agent.messages = data["messages"]
        model_key = data.get("model", "opus")
        self.agent.llm.switch_model(model_key)
        session_name = data.get("name", file_path.stem)
        msg_count = data.get("message_count", len(self.agent.messages))
        self._zuno_says(f"Resumed session [#8be9fd]{session_name}[/#8be9fd] ({msg_count} messages, model: {self.agent.llm.models.get(model_key, {}).get('name', model_key)})")

    def _list_sessions(self):
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        sessions = sorted(SESSIONS_DIR.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
        if not sessions:
            self._zuno_says("No saved sessions yet.")
            return

        console.print()
        table = Table(
            border_style="#44475a",
            title="[#f8f8f2 bold]💾 Saved Sessions[/#f8f8f2 bold]",
            box=box.ROUNDED,
        )
        table.add_column("Name", style="#8be9fd bold")
        table.add_column("Messages", justify="right", style="#f8f8f2")
        table.add_column("Model", style="#bd93f9")
        table.add_column("Saved", style="#6272a4")

        for f in sessions[:10]:
            try:
                data = json.loads(f.read_text())
                table.add_row(
                    data.get("name", f.stem),
                    str(data.get("message_count", "?")),
                    self.agent.llm.models.get(data.get("model", ""), {}).get("name", "?"),
                    data.get("saved_at", "")[:16].replace("T", " "),
                )
            except (json.JSONDecodeError, KeyError):
                continue

        console.print(table)
        console.print("  [#6272a4]Usage: /resume <name> | /resume (loads latest)[/#6272a4]")
        console.print()

    # ─── Feedback loop ───────────────────────────────────────────────────

    def _handle_feedback(self, cmd: str, parts: list[str]):
        feedback_text = " ".join(parts[1:]).strip() if len(parts) > 1 else ""

        if cmd == "/good":
            if not self.agent.messages:
                self._zuno_says("No investigation to mark as good yet.")
                return
            last_query = self._get_last_user_query()
            self.agent.memory.save(
                key=f"feedback_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
                type_name="knowledge",
                content={
                    "type": "positive_feedback",
                    "query": last_query,
                    "note": feedback_text or "User confirmed this was helpful",
                    "context": self._get_last_assistant_summary(),
                },
                tags=["feedback", "positive"],
            )
            self._zuno_says("Noted! I'll remember what worked here. 💪")

        elif cmd == "/wrong":
            if not self.agent.messages:
                self._zuno_says("No investigation to correct yet.")
                return
            last_query = self._get_last_user_query()
            self.agent.memory.save(
                key=f"correction_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
                type_name="knowledge",
                content={
                    "type": "correction",
                    "query": last_query,
                    "correction": feedback_text or "User indicated the answer was wrong",
                    "context": self._get_last_assistant_summary(),
                },
                tags=["feedback", "correction"],
            )
            self._zuno_says("Got it — I'll adjust. " + (f"Saved your note: \"{feedback_text}\"" if feedback_text else "Tell me what was off and I'll do better next time."))

    def _get_last_user_query(self) -> str:
        for msg in reversed(self.agent.messages):
            if msg.get("role") == "user":
                for block in msg.get("content", []):
                    if isinstance(block, dict) and "text" in block:
                        text = block["text"]
                        if not text.startswith("[SYSTEM:"):
                            return text[:200]
        return ""

    def _get_last_assistant_summary(self) -> str:
        for msg in reversed(self.agent.messages):
            if msg.get("role") == "assistant":
                for block in msg.get("content", []):
                    if isinstance(block, dict) and "text" in block:
                        return block["text"][:300]
        return ""

    # ─── Bot control ───────────────────────────────────────────────────

    def _handle_bot(self, action: str = None):
        import subprocess

        if not action:
            result = subprocess.run(
                ["pgrep", "-f", "run_bot.py"],
                capture_output=True, text=True
            )
            if result.stdout.strip():
                pids = result.stdout.strip().split("\n")
                self._zuno_says(f"Slack bot is [#50fa7b]running[/#50fa7b] (PID: {pids[0]})")
            else:
                self._zuno_says("Slack bot is [#ff5555]offline[/#ff5555]")
            console.print("  [#6272a4]Usage: /bot start | /bot stop | /bot restart[/#6272a4]")
            return

        action = action.lower().strip()

        if action == "stop":
            result = subprocess.run(["pkill", "-f", "run_bot.py"], capture_output=True)
            if result.returncode == 0:
                self._zuno_says("Slack bot stopped.")
            else:
                self._zuno_says("Bot wasn't running.")

        elif action == "start":
            result = subprocess.run(
                ["pgrep", "-f", "run_bot.py"],
                capture_output=True, text=True
            )
            if result.stdout.strip():
                self._zuno_says("Bot is already running!")
                return
            subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve().parent.parent / "run_bot.py")],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            self._zuno_says("Slack bot started in background.")

        elif action == "restart":
            subprocess.run(["pkill", "-f", "run_bot.py"], capture_output=True)
            import time
            time.sleep(1)
            subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve().parent.parent / "run_bot.py")],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            self._zuno_says("Slack bot restarted.")

        else:
            self._zuno_says("Usage: /bot start | /bot stop | /bot restart")

    # ─── Commands ────────────────────────────────────────────────────────

    def _handle_command(self, cmd: str):
        parts = cmd.split()
        command = parts[0].lower()

        if command == "/help":
            self._print_help()
        elif command == "/clear":
            self.agent.clear_history()
            self._zuno_says("Memory wiped for this session. Fresh start! 🧹")
        elif command == "/memory":
            self._print_memory_stats()
        elif command == "/tools":
            self._print_tools()
        elif command == "/status":
            self._print_status()
        elif command == "/model":
            self._handle_model_switch(parts[1] if len(parts) > 1 else None)
        elif command == "/save":
            self._save_session(parts[1] if len(parts) > 1 else None)
        elif command == "/resume":
            self._resume_session(parts[1] if len(parts) > 1 else None)
        elif command == "/sessions":
            self._list_sessions()
        elif command in ("/good", "/wrong"):
            self._handle_feedback(command, parts)
        elif command == "/bot":
            self._handle_bot(parts[1] if len(parts) > 1 else None)
        else:
            self._zuno_says("Don't know that one, Dev. Try /help")

    def _handle_model_switch(self, model_key: str = None):
        console.print()
        if not model_key:
            # Show current model and options
            current = self.agent.llm.current_model_key
            table = Table(
                border_style="#44475a",
                title="[#f8f8f2 bold]🧠 Model Selection[/#f8f8f2 bold]",
                box=box.ROUNDED,
            )
            table.add_column("Model", style="#f8f8f2 bold", min_width=10)
            table.add_column("Name", style="#bd93f9")
            table.add_column("Speed", style="#f1fa8c")
            table.add_column("Intelligence", style="#8be9fd")
            table.add_column("", width=3)

            for key, info in self.agent.llm.models.items():
                active = "[#50fa7b]●[/#50fa7b]" if key == current else " "
                table.add_row(key, info["name"], info["speed"], info["intelligence"], active)

            console.print(table)
            console.print()
            console.print(f"  [#6272a4]Current: [#50fa7b bold]{self.agent.llm.models[current]['name']}[/#50fa7b bold][/#6272a4]")
            console.print("  [#6272a4]Usage: /model haiku | /model sonnet | /model opus[/#6272a4]")
            console.print()
            return

        model_key = model_key.lower().strip()
        if model_key not in self.agent.llm.models:
            self._zuno_says("Don't know that model, Dev. Try: haiku, sonnet, or opus")
            return

        if self.agent.llm.switch_model(model_key):
            responses = {
                "haiku": "Switched to Haiku — I'll be lightning fast but keep answers brief, Dev. ⚡",
                "sonnet": "Sonnet mode. Good balance of speed and depth. Let's roll, Dev.",
                "opus": "Full Opus brain engaged. 🧠 I'll go deep on whatever you throw at me, Dev.",
            }
            self._zuno_says(responses[model_key])

    # ─── UI Panels ───────────────────────────────────────────────────────

    def _print_banner(self):
        from rich.cells import cell_len

        from .entrypoints import get_version

        inner = 46
        border = "#6272a4"

        def row(logo, parts):
            logo.append("  ┃", style=border)
            used = 0
            for text, style in parts:
                logo.append(text, style=style)
                used += cell_len(text)
            logo.append(" " * max(0, inner - used) + "┃\n", style=border)

        project = get_project_name()
        version = f"v{get_version()}"
        max_project = inner - cell_len(f"      {version}  ·  ") - 1
        if cell_len(project) > max_project:
            project = project[: max_project - 1] + "…"

        console.print()
        logo = Text()
        logo.append("  ┏" + "━" * inner + "┓\n", style=border)
        row(logo, [("      🧠  ", ""), ("Z U N O", "bold #50fa7b")])
        row(logo, [("      AI Agent · Bug Intelligence", "#bd93f9")])
        row(logo, [(f"      {version}", border), ("  ·  ", "#44475a"), (project, border)])
        logo.append("  ┗" + "━" * inner + "┛", style=border)
        console.print(logo)
        console.print()

    def _print_greeting(self):
        greeting = random.choice(GREETINGS)
        time_of_day = _time_greeting()
        console.print(f"  [#50fa7b bold]🧠 Zuno:[/#50fa7b bold] [#f8f8f2]Good {time_of_day}! {greeting}[/#f8f8f2]")

    def _print_quick_start(self):
        content = Text()
        content.append("  ", style="")
        content.append("Try asking:\n", style="#f8f8f2 bold")
        examples = [
            '"Any new bugs on the board?"',
            '"Hey Zuno, check PROJ-123"',
            '"Search for payment timeout errors"',
            '"What do you know about checkout latency?"',
        ]
        for ex in examples:
            content.append("    ", style="")
            content.append("›", style="#50fa7b")
            content.append(f"  {ex}\n", style="#f8f8f2")

        content.append("\n  ", style="")
        content.append("Shortcuts:\n", style="#f8f8f2 bold")
        content.append("    ", style="")
        content.append("Enter", style="#8be9fd bold")
        content.append(" submit", style="#f8f8f2")
        content.append("  ·  ", style="#44475a")
        content.append("Alt+Enter", style="#8be9fd bold")
        content.append(" new line", style="#f8f8f2")
        content.append("  ·  ", style="#44475a")
        content.append("Esc", style="#8be9fd bold")
        content.append(" cancel", style="#f8f8f2")
        content.append("  ·  ", style="#44475a")
        content.append("/good", style="#50fa7b bold")
        content.append(" or ", style="#f8f8f2")
        content.append("/wrong", style="#ff5555 bold")
        content.append(" to give feedback\n", style="#f8f8f2")

        console.print(Panel(
            content,
            border_style="#44475a",
            padding=(0, 1),
        ))

    def _print_help(self):
        console.print()
        table = Table(
            border_style="#44475a",
            show_lines=False,
            title="[#f8f8f2 bold]Commands[/#f8f8f2 bold]",
            title_style="#f8f8f2",
            box=box.ROUNDED,
        )
        table.add_column("Command", style="#8be9fd bold", min_width=12)
        table.add_column("Description", style="#f8f8f2")
        table.add_row("/help", "Show this help")
        table.add_row("/status", "Zuno's status & recent activity")
        table.add_row("/model", "Switch model (haiku / sonnet / opus)")
        table.add_row("/save [name]", "Save current session to disk")
        table.add_row("/resume [name]", "Resume a saved session (latest if no name)")
        table.add_row("/sessions", "List all saved sessions")
        table.add_row("/bot", "Slack bot: start / stop / restart / status")
        table.add_row("/good [note]", "Mark last answer as helpful")
        table.add_row("/wrong [note]", "Correct last answer — I'll learn from it")
        table.add_row("/clear", "Clear conversation history")
        table.add_row("/memory", "Show saved memory stats")
        table.add_row("/tools", "List all available tools")
        table.add_row("/exit", "Exit Zuno")
        console.print(table)

        console.print()
        console.print("  [#f8f8f2 bold]Input[/#f8f8f2 bold]")
        console.print("  [#8be9fd]Enter[/#8be9fd]       → Submit message")
        console.print("  [#8be9fd]Alt+Enter[/#8be9fd]   → New line (multi-line input)")
        console.print("  [#8be9fd]Ctrl+J[/#8be9fd]      → New line (alternative)")
        console.print("  [#8be9fd]Esc[/#8be9fd]         → Cancel running agent")
        console.print("  [#8be9fd]Paste[/#8be9fd]       → Multi-line auto-detected")
        console.print()

    def _print_memory_stats(self):
        console.print()
        mem = self.agent.memory
        table = Table(
            border_style="#44475a",
            title="[#f8f8f2 bold]🧠 Zuno's Memory[/#f8f8f2 bold]",
            box=box.ROUNDED,
        )
        table.add_column("Type", style="#f8f8f2 bold")
        table.add_column("Count", justify="right", style="#8be9fd bold")
        table.add_row("Investigations", str(len(mem.investigations)))
        table.add_row("Patterns", str(len(mem.patterns)))
        table.add_row("Knowledge", str(len(mem.knowledge)))
        table.add_row("", "")
        table.add_row("[#f8f8f2 bold]Total[/#f8f8f2 bold]", f"[#50fa7b bold]{mem.total_entries()}[/#50fa7b bold]")
        console.print(table)
        console.print()

    def _print_tools(self):
        console.print()
        table = Table(
            border_style="#44475a",
            title="[#f8f8f2 bold]🔧 Zuno's Toolkit[/#f8f8f2 bold]",
            box=box.ROUNDED,
        )
        table.add_column("Tool", style="#bd93f9 bold", min_width=22)
        table.add_column("Description", style="#f8f8f2")
        for name in registry.list_tools():
            icon = self._get_tool_icon(name)
            desc = registry.get_tool_description(name) or ""
            if len(desc) > 60:
                desc = desc[:57] + "..."
            table.add_row(f"{icon} {name}", desc)
        console.print(table)
        console.print()

    def _print_status(self):
        console.print()
        mem = self.agent.memory
        msgs = len(self.agent.messages)

        status_table = Table(
            border_style="#44475a",
            title="[#f8f8f2 bold]📊 Zuno Status[/#f8f8f2 bold]",
            box=box.ROUNDED,
            show_lines=True,
        )
        status_table.add_column("", style="#6272a4", width=18)
        status_table.add_column("", style="#f8f8f2")

        status_table.add_row("Session", f"{msgs} messages in history")
        status_table.add_row("Memory",
            f"{len(mem.investigations)} investigations · "
            f"{len(mem.patterns)} patterns · "
            f"{len(mem.knowledge)} knowledge"
        )
        status_table.add_row("Tools", f"{len(registry.list_tools())} registered")

        status_table.add_row("LLM", f"{self.agent.llm.current_model_name} via {self.agent.llm.provider_label}")

        from .tools.loader import OPTIONAL_TOOL_GROUPS, is_configured
        for group in OPTIONAL_TOOL_GROUPS:
            ok = is_configured(group)
            group_status = "[#50fa7b]● enabled[/#50fa7b]" if ok else "[#6272a4]○ not configured[/#6272a4]"
            status_table.add_row(group.capitalize(), group_status)

        console.print(status_table)

        recent = mem.get_recent(5)
        if recent:
            console.print()
            recent_table = Table(
                border_style="#44475a",
                title="[#f8f8f2 bold]Recent Memory[/#f8f8f2 bold]",
                box=box.ROUNDED,
            )
            recent_table.add_column("Key", style="#8be9fd", max_width=30)
            recent_table.add_column("Type", style="#bd93f9", width=15)
            recent_table.add_column("Tags", style="#6272a4")
            recent_table.add_column("Date", style="#6272a4", width=12)

            for item in recent:
                date_str = item["date"][:10] if item["date"] else "—"
                tags = ", ".join(item["tags"][:3]) if item["tags"] else "—"
                recent_table.add_row(item["key"], item["type"], tags, date_str)

            console.print(recent_table)

        console.print()

    def _print_goodbye(self):
        goodbye = random.choice(ZUNO_GOODBYE)
        console.print()
        console.print(Rule(characters="─", style="#44475a"))
        console.print()
        console.print(f"  [#50fa7b bold]🧠 Zuno:[/#50fa7b bold] [#f8f8f2]{goodbye}[/#f8f8f2]")
        console.print()
