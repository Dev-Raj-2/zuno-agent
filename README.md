# Zuno — AI Bug Investigation Agent

Zuno is a conversational agent that investigates bugs in your codebase. Point it at a Jira ticket, a stack trace or a vague "checkout is broken" report, and it decides its own path: it reads the ticket, greps your local repos, reads the suspect code, checks git history, recalls similar past investigations, and comes back with a root cause, the files and lines involved, and a confidence level you can trust.

It works with any team that uses **Jira** and **GitHub** (or just local git clones). Slack and Glean are optional extras.

```
Dev ❯ check SHOP-482

  🧠 memory_read("SHOP-482 checkout discount")      → nothing found
  🐛 jira_get_bug("SHOP-482")                       → Open: Discount applied twice on checkout
  🔎 local_search_code("apply_discount")            → 3 matches in shoplite-api
  📄 local_read_file("app/services/pricing.py")     → 212 lines
  📜 local_git_log("app/services/pricing.py")       → 5 commits

Zuno: Found it, Dev.

  Root cause: `apply_discount()` in shoplite-api/app/services/pricing.py:88
  runs on every cart recalculation, and line 94 adds the discount to
  `order.adjustments` without checking whether it's already there. The
  "update quantity" flow recalculates twice, so the code is applied twice.
  This came in with commit a1b2c3d ("Recalculate totals on quantity change",
  3 days ago), one day before the ticket was filed.

  Fix: guard on the discount code before appending (snippet below).

  Confidence: HIGH — read the code path end to end and the timing of the
  commit matches the first report.

  What next, Dev?
  › ✏️ Propose a fix in the code?
  › 🔎 Check for related open bugs?
```

## Features

- **Tool-calling agent** — Zuno picks which tools to call and when to stop. No fixed pipeline: it does 2 precise searches instead of 10 speculative ones, and runs independent tool calls in parallel.
- **Memory** — Every investigation is saved locally and searched (TF-IDF) at the start of the next one, so recurring problems get faster. `/good` and `/wrong` feedback is remembered too.
- **Confidence levels** — Every answer is HIGH / MEDIUM / LOW, based on the evidence gathered (did it actually read the code? does the stack trace match?), with a mandatory self-challenge step and a note on what would raise the confidence.
- **Propose, don't apply** — Zuno never edits code on its own. When you ask for a fix it shows a diff, and it writes the change only after you approve it.
- **Project-aware** — A short markdown file describing your system (services, stack, domain terms, known trouble spots) is injected into the system prompt.
- **CLI and Slack bot** — A rich terminal UI for individual use, and an `@Zuno` Socket Mode bot that answers in threads.
- **Choice of LLM provider** — Anthropic API (default) or AWS Bedrock. Switch between Haiku, Sonnet and Opus at runtime.

## Tools

| Tool | What it does | Available when |
|------|--------------|----------------|
| `jira_search_bugs`, `jira_get_bug`, `jira_add_comment` | Search, read and comment on Jira issues | always |
| `local_search_code`, `local_read_file` | Grep and read your local repo clones | always |
| `local_git_log`, `local_git_blame` | Commit history and blame for a file | always |
| `local_propose_edit`, `local_apply_edit`, `local_discard_edit` | Propose a diff, apply it after approval, or discard it | always |
| `memory_read`, `memory_write` | Recall and save past investigations and patterns | always |
| `github_search_code`, `github_read_file`, `github_list_repos` | Search and read code across a GitHub org | `GITHUB_TOKEN` is set |
| `slack_notify` | Post a finding to a Slack channel via webhook | `SLACK_WEBHOOK_URL` is set |
| `glean_search`, `glean_chat` | Search your company knowledge base | `GLEAN_MCP_URL` and `GLEAN_API_TOKEN` are set |

Optional tools that aren't configured are not shown to the model at all, so Zuno runs fine with just Jira, your local code and an LLM key.

## Install

Requires Python 3.10+ and git.

```bash
git clone https://github.com/Dev-Raj-2/zuno-agent.git
cd zuno-agent
python3 -m venv venv
source venv/bin/activate
pip install -e .
```

This installs two commands, `zuno` (CLI) and `zuno-bot` (Slack bot). `python run.py` and `python run_bot.py` work as well.

## Configuration

```bash
cp config/.env.example config/.env
```

Then edit `config/.env`. Zuno looks for its config in `$ZUNO_ENV_FILE`, then `./config/.env`, then the repo's `config/.env`, then `./.env`.

**Minimum setup:**

```bash
PROJECT_NAME=ShopLite
PROJECT_CONTEXT_FILE=/path/to/project_context.md

LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=your-anthropic-api-key

JIRA_URL=https://your-company.atlassian.net
JIRA_EMAIL=you@example.com
JIRA_API_TOKEN=your-jira-api-token        # https://id.atlassian.com/manage-profile/security/api-tokens
JIRA_PROJECT_KEY=PROJ

GIT_REPOS_PATH=/path/to/your/backend-repo,/path/to/your/frontend-repo
```

### LLM provider

| Variable | Default | Notes |
|----------|---------|-------|
| `LLM_PROVIDER` | `anthropic` | `anthropic` or `bedrock`. If unset, Bedrock is used only when `BEDROCK_ARN_PREFIX` is set and `ANTHROPIC_API_KEY` is not. |
| `ANTHROPIC_API_KEY` | — | Your Anthropic API key. |
| `ANTHROPIC_DEFAULT_MODEL` | `sonnet` | `haiku`, `sonnet` or `opus`. `sonnet` maps to `claude-sonnet-5-5`. |
| `ANTHROPIC_HAIKU_MODEL` / `_SONNET_MODEL` / `_OPUS_MODEL` | `claude-haiku-5-5` / `claude-sonnet-5-5` / `claude-opus-5-5` | Override the model ID behind each alias. |
| `ANTHROPIC_MAX_TOKENS` | `16000` | Max output tokens per call. |
| `ANTHROPIC_SERVER_FALLBACK` | `true` | Use the API's server-side fallback when a supported model declines a request. |

**AWS Bedrock:** set `LLM_PROVIDER=bedrock`, `AWS_PROFILE`, `AWS_REGION`, `BEDROCK_ARN_PREFIX` (your application inference profile ARN up to the final `/`) and at least one of `BEDROCK_HAIKU_ID`, `BEDROCK_SONNET_ID`, `BEDROCK_OPUS_ID`. Zuno checks your AWS SSO session at startup and runs `aws sso login` if it has expired. Find your profiles with `aws bedrock list-inference-profiles`.

### Optional integrations

| Integration | Variables |
|-------------|-----------|
| GitHub search | `GITHUB_TOKEN`, `GITHUB_ORG`, `GITHUB_REPOS` (comma-separated) |
| Slack notifications | `SLACK_WEBHOOK_URL`, `SLACK_CHANNEL` (display name, default `#bug-triage`) |
| Slack bot | `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`, `SLACK_ALLOWED_CHANNEL`, `SLACK_BOT_MODEL` |
| Glean | `GLEAN_MCP_URL`, `GLEAN_API_TOKEN` |

Other settings: `JIRA_BUG_JQL` (default query for "any new bugs?"), `MAX_BUGS_PER_RUN`, `DAYS_LOOKBACK`, `MEMORY_PATH` (default `./memory`). See `config/.env.example` for every option.

## Writing a project context file

The context file is how Zuno learns about *your* system. It is plain markdown, injected into the system prompt on every request. Start from [`examples/project_context.example.md`](examples/project_context.example.md) (a fictional e-commerce app) and cover:

- **What the product does**, in two or three sentences.
- **Repositories**: names as they appear in `GIT_REPOS_PATH` / `GITHUB_REPOS`, what lives in each, and the stack.
- **Architecture**: how requests flow, the datastores, queues and third-party services.
- **Domain terms** that show up in tickets and code.
- **Where things usually break**: the modules and files behind recurring bugs. This is the part that pays off most.
- **Conventions**: ticket key format, feature flags, logging and error-tracking tags.
- **Frontend/backend hints**: which paths are FE and which are BE, for bug classification.

Keep it short (under ~150 lines) and factual. Anything in it is sent to your LLM provider with every request, so leave out secrets.

## Usage

### CLI

```bash
zuno            # or: python run.py
```

Ask in plain language:

```
Any new bugs on the board?
Check PROJ-123
Search for payment timeout errors
Why would the order confirmation email go out twice?
Fix it          # after an investigation: Zuno proposes a diff and waits for approval
```

| Command | Description |
|---------|-------------|
| `/model [haiku\|sonnet\|opus]` | Show or switch the model |
| `/save [name]`, `/resume [name]`, `/sessions` | Save, resume and list sessions |
| `/good [note]`, `/wrong [note]` | Feedback on the last answer (remembered) |
| `/memory`, `/tools`, `/status` | Memory stats, active tools, configuration status |
| `/bot [start\|stop\|restart]` | Control a local Slack bot process |
| `/help` | All commands |

Keys: **Enter** sends, **Alt+Enter** adds a new line, **Esc** cancels a running investigation.

### Slack bot

The bot uses Socket Mode, so it needs no public URL.

1. Create an app at [api.slack.com/apps](https://api.slack.com/apps).
2. Enable **Socket Mode** and create an app-level token (`xapp-...`).
3. Under **OAuth & Permissions**, add the bot scopes `app_mentions:read`, `chat:write`, `channels:history` and `groups:history`.
4. Under **Event Subscriptions**, subscribe to `app_mention`.
5. Install the app to your workspace and copy the bot token (`xoxb-...`).
6. Invite the bot to a channel and set `SLACK_ALLOWED_CHANNEL` to that channel's ID.
7. Run it:

```bash
zuno-bot        # or: python run_bot.py
```

Then mention it in the channel:

```
@Zuno check PROJ-123
@Zuno any new bugs on the board?
```

Zuno replies in the thread and keeps context per thread. In Slack it runs under a tighter tool-call budget and a two-minute timeout so answers stay quick. It only responds in the allowed channel and leaves any other channel it is invited to.

Run **one** bot process per Slack app. Every connected Socket Mode client receives each mention, so two running instances means duplicate answers.

## How it works

```
question ─▶ agent loop (zuno/agent.py)
              │  system prompt = Zuno persona + project context + memory hits
              ├─▶ LLM (Anthropic API or Bedrock) with tool definitions
              │     └─ "call jira_get_bug" ─▶ run tool ─▶ result back to LLM
              │     └─ "call local_search_code" ─▶ run tool ─▶ result back
              │     └─ "I have enough" ─▶ answer + confidence + next steps
              └─▶ memory_write (saved for next time)
```

```
zuno/
├── agent.py             # agent loop: streaming, parallel tool calls, history repair
├── llm.py               # picks the provider from LLM_PROVIDER
├── anthropic_client.py  # Anthropic API provider
├── bedrock_client.py    # AWS Bedrock provider
├── prompts.py           # system prompt template + project context loading
├── memory.py            # local JSON memory with TF-IDF search
├── cli.py               # terminal UI (rich + prompt_toolkit)
├── slack_bot.py         # Slack bot (Socket Mode)
├── auth.py              # startup health checks
├── entrypoints.py       # `zuno` / `zuno-bot` commands
└── tools/               # tool registry and integrations (Jira, local code, GitHub, Slack, Glean, memory)
```

## Privacy

Zuno runs on your machine, but the model does not. Ticket contents, code snippets it reads, git log output, memory hits and your project context file are sent to the LLM provider you configure (Anthropic, or AWS Bedrock in your account) as part of each request. Check that this fits your organization's policy before pointing Zuno at private code.

Everything else stays local: memory is stored as JSON files under `MEMORY_PATH`, sessions under `~/.zuno_sessions`, and secrets in `config/.env` (git-ignored). Code edits are applied only after you approve them, and the Slack bot is limited to a single channel.

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest
```

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| `○ Anthropic API — ANTHROPIC_API_KEY not set` | Set `ANTHROPIC_API_KEY` in `config/.env`. |
| `✗ AWS Bedrock (SSO)` | Run `aws sso login --profile <your-profile>` and check `AWS_PROFILE`. |
| `✗ Bedrock models — ... placeholder value` | Fill in `BEDROCK_ARN_PREFIX` and the profile IDs from `aws bedrock list-inference-profiles`. |
| `✗ Jira — missing: ...` | Set `JIRA_URL`, `JIRA_EMAIL` and `JIRA_API_TOKEN`. A 401 usually means the token expired. |
| `✗ Code repos — none of the paths exist` | Use absolute paths in `GIT_REPOS_PATH` (no `~`). |
| `✗ Project context — file not found` | Check `PROJECT_CONTEXT_FILE`. Relative paths are resolved from the current directory, then the repo root. |
| Slack bot answers twice | More than one bot process is running. Stop all but one. |
| `Investigation timed out (2 min)` in Slack | Ask a narrower question, or use the CLI for deep dives. |

## License

MIT — see [LICENSE](LICENSE).
