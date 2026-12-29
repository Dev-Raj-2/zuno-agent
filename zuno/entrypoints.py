"""Console-script entry points (``zuno`` and ``zuno-bot``)."""
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def load_env():
    """Load configuration from ZUNO_ENV_FILE, ./config/.env, the repo's config/.env, or ./.env."""
    from dotenv import load_dotenv

    candidates = [
        os.getenv("ZUNO_ENV_FILE", ""),
        str(Path.cwd() / "config" / ".env"),
        str(REPO_ROOT / "config" / ".env"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            load_dotenv(candidate)
            return
    load_dotenv()


def get_version() -> str:
    try:
        from importlib.metadata import version

        return version("zuno-agent")
    except Exception:
        return "dev"


USAGE = """Usage:
  zuno                 start the interactive bug-investigation agent
  zuno-bot             run Zuno as a Slack bot (Socket Mode)
  zuno --version       print the version

Configuration is read from $ZUNO_ENV_FILE, ./config/.env, the repo's config/.env or ./.env.
See config/.env.example and README.md for every setting."""


def _handle_flags(argv) -> bool:
    if any(a in ("-h", "--help") for a in argv):
        print(USAGE)
        return True
    if any(a in ("-V", "--version") for a in argv):
        print(f"zuno {get_version()}")
        return True
    return False


def cli_main():
    if _handle_flags(sys.argv[1:]):
        return
    load_env()
    from .cli import CLI

    CLI().run()


def bot_main():
    if _handle_flags(sys.argv[1:]):
        return
    load_env()

    bot_token = os.getenv("SLACK_BOT_TOKEN")
    app_token = os.getenv("SLACK_APP_TOKEN")
    if not bot_token or not app_token:
        print("Missing SLACK_BOT_TOKEN or SLACK_APP_TOKEN in .env")
        sys.exit(1)

    from .llm import get_provider

    if get_provider() == "bedrock":
        from .auth import ensure_aws_auth

        print("Checking AWS auth...")
        if not ensure_aws_auth():
            print("AWS SSO login failed. Bot cannot start without Bedrock access.")
            sys.exit(1)

    from .slack_bot import start_bot

    print("Starting Zuno Slack Bot...")
    print(f"  Allowed channel: {os.getenv('SLACK_ALLOWED_CHANNEL', 'ALL (no restriction)')}")
    start_bot()
