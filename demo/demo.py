#!/usr/bin/env python3
"""Reproduce the README demo GIF against demo/fake_jira.py (all data is fictional).

    python3 demo/fake_jira.py &             # 1. start the fake Jira
    python3 demo/demo.py setup /tmp/zd      # 2. build the fictional shoplite-api repo
    python3 demo/demo.py replay /tmp/zd     # 3. what demo/zuno.tape records

`replay` calls Zuno's real tools live (Jira, code search, file read, git log/blame)
against the fake Jira and the fictional repo, then prints the diagnosis Claude gave
for that same tool output in a real session. It is a replay for the GIF, not a live
model call, so it needs no API key.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DIM, BOLD, CYAN, GREEN, YELLOW, MAGENTA, RESET = (
    "\033[2m", "\033[1m", "\033[36m", "\033[32m", "\033[33m", "\033[35m", "\033[0m")


def setup(base: Path) -> None:
    base.mkdir(parents=True, exist_ok=True)
    subprocess.run(["bash", str(ROOT / "demo" / "make_shoplite_repo.sh"), str(base)], check=True)


def slow(text: str, delay: float) -> None:
    for ch in text:
        sys.stdout.write(ch)
        sys.stdout.flush()
        time.sleep(delay)


def tool(icon: str, call: str, outcome: str) -> None:
    print(f"  {icon} {CYAN}{call:<46}{RESET} {DIM}→{RESET} {outcome}")
    time.sleep(0.6)


def replay(base: Path) -> None:
    repo = base / "shoplite-api"
    os.environ.update({
        "JIRA_URL": "http://127.0.0.1:8766", "JIRA_EMAIL": "demo@example.com",
        "JIRA_API_TOKEN": "demo", "GIT_REPOS_PATH": str(repo), "MEMORY_PATH": str(base / "memory"),
    })
    from zuno.tools import jira_tools, local_code_tools as code, memory_tools

    print(f"{DIM}Zuno · tools run live · answer replayed from a Claude session · fictional data{RESET}\n")
    sys.stdout.write(f"{MAGENTA}{BOLD}Dev ❯{RESET} ")
    slow("check SHOP-482", 0.06)
    print("\n")
    time.sleep(0.5)

    hits = memory_tools.memory_read("SHOP-482 checkout discount")
    tool("🧠", 'memory_read("SHOP-482 checkout discount")', f"{len(hits)} similar past investigations")
    bug = jira_tools.jira_get_bug("SHOP-482")
    tool("🐛", 'jira_get_bug("SHOP-482")', f"{bug['status']}: {bug['summary']}")
    found = code.local_search_code("apply_discount")
    tool("🔎", 'local_search_code("apply_discount")', f"{len(found)} matches in {found[0]['repo']}")
    callers = code.local_search_code("recalculate(")
    cart_lines = sorted(c["line"] for c in callers if c["path"].endswith("cart.py"))
    tool("🔎", 'local_search_code("recalculate(")', f"called from cart.py:{', '.join(map(str, cart_lines))}")
    src = code.local_read_file("app/services/pricing.py")
    tool("📄", 'local_read_file("app/services/pricing.py")', f"{src['total_lines']} lines")
    log = code.local_git_log("app/services/pricing.py")
    tool("📜", 'local_git_log("app/services/pricing.py")', f"{len(log)} commits")
    blame = code.local_git_blame("app/services/pricing.py", 22, 28)
    doc = next(b for b in blame if "stacked" in b.get("code", ""))
    commit = next(c for c in log if c["message"] == doc["commit_message"])
    sha = commit["sha"][:7]
    tool("🔍", 'local_git_blame("app/services/pricing.py", 22, 28)', f"{sha} {commit['author']}")
    print()
    time.sleep(0.8)

    answer = f"""\
{BOLD}Zuno:{RESET} Found it, Dev.

  {BOLD}Root cause:{RESET} {YELLOW}apply_discount(){RESET} in shoplite-api/app/services/pricing.py:22
  appends a new WINTER10 adjustment every time it runs (line 28) and never
  removes the old one. recalculate() calls it on every cart change (cart.py:
  {', '.join(map(str, cart_lines))}), so after the quantity change the order keeps the old $2.00 line
  and adds a new $4.00 one: $40.00 - $6.00 = {BOLD}$34.00{RESET} instead of $36.00.
  Blame points at {CYAN}{sha}{RESET} "{commit['message']}" ({commit['author']}, {commit['date']}),
  which matches "started after the Dec 26 release".

  {BOLD}Fix:{RESET} drop any earlier adjustment for the same code before appending:
    {GREEN}order.adjustments = [a for a in order.adjustments if a.code != code]{RESET}

  {BOLD}Confidence: HIGH{RESET} — read the whole code path, and the ticket's numbers
  match exactly.

  What next, Dev?
  › ✏️  Propose this fix as a diff?
  › 🧪 Add a regression test for repeated recalculation?
"""
    for line in answer.splitlines():
        print(line)
        time.sleep(0.12)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in {"setup", "replay"}:
        sys.exit(__doc__)
    {"setup": setup, "replay": replay}[sys.argv[1]](Path(sys.argv[2]).expanduser())
