import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import dotenv  # noqa: F401
except ModuleNotFoundError:
    print("ERROR: Dependencies not installed.")
    print()
    print("Run these commands first:")
    print("  python3 -m venv venv")
    print("  source venv/bin/activate")
    print("  pip install -e .")
    print()
    print("Then try again: python run.py")
    sys.exit(1)

from zuno.entrypoints import cli_main  # noqa: E402


if __name__ == "__main__":
    cli_main()
