<p align="center">
  <img src="assets/banner.svg" alt="Zuno, the AI bug investigator: reads the ticket, follows the code and git history, and names the root cause with a confidence level" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Dev-Raj-2/zuno-agent/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Dev-Raj-2/zuno-agent/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-cba6f7?logo=python&logoColor=white">
  <img alt="Claude via Anthropic API or AWS Bedrock" src="https://img.shields.io/badge/Claude-Anthropic%20%C2%B7%20Bedrock-f5c2e7">
  <img alt="CLI and Slack bot" src="https://img.shields.io/badge/works%20in-terminal%20%C2%B7%20Slack-89b4fa">
  <img alt="Edits only after you reply" src="https://img.shields.io/badge/edits-only%20after%20you%20reply-a6e3a1">
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-f9e2af"></a>
</p>

<p align="center">
  <a href="#-get-started"><b>Get started</b></a> ·
  <a href="#-try-it-on-a-sample-bug"><b>Try a sample bug</b></a> ·
  <a href="#-the-toolbox"><b>Tools</b></a> ·
  <a href="#-teach-it-your-system"><b>Project context</b></a> ·
  <a href="#-slack-bot"><b>Slack bot</b></a>
</p>

---

**Hand Zuno a Jira ticket, a stack trace or a vague "checkout is broken", and it comes back with
the root cause, the files and lines involved, the commit that introduced it, and how sure it is.**
Zuno is a tool-calling agent: it decides what to look at, reads your local code and git history,
recalls similar past cases, and stops when the evidence is enough. It never touches your code
until you've seen the diff and said yes.

<p align="center">
  <img src="assets/demo.gif" alt="Zuno investigating SHOP-482: reads the ticket, searches the code, reads pricing.py, checks git log and blame, and names apply_discount() line 28 and commit 98d0453 as the cause with HIGH confidence" width="100%">
  <br><sub><i>A made-up shop and ticket. Zuno's real tools run live against
  <a href="demo/fake_jira.py"><code>demo/fake_jira.py</code></a> and a fictional repo; the answer is
  replayed from a real Claude session over that same output. <a href="demo/README.md">Reproduce it</a>.</i></sub>
</p>

> [!NOTE]
> Early days (v0.2). It works and it's tested, but expect changes before 1.0.

## 🧠 Why Zuno

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>🧭 Investigates, doesn't run a script</h3>
      No fixed pipeline. The model chooses each tool call, runs independent ones in parallel, and
      prefers two precise searches over ten speculative ones.
    </td>
    <td width="50%" valign="top">
      <h3>🎯 Honest about certainty</h3>
      Every answer is <b>HIGH</b>, <b>MEDIUM</b> or <b>LOW</b> confidence, based on what it actually
      read, with a self-challenge step and a note on what would raise it.
    </td>
  </tr>
  <tr>
    <td valign="top">
      <h3>📚 Learns from every case</h3>
      Investigations are saved locally and recalled at the start of the next one, so repeat bugs get
      faster. <code>/good</code> and <code>/wrong</code> feedback is remembered too.
    </td>
    <td valign="top">
      <h3>✋ Hands off your code</h3>
      Fixes are proposed as a diff. The code refuses to apply an edit in the same turn it was
      proposed, so a change only lands after you've replied.
    </td>
  </tr>
  <tr>
    <td valign="top">
      <h3>🗺️ Knows your system</h3>
      A short markdown file about your services, stack and trouble spots goes into every prompt.
      That's how it knows where checkout bugs usually live.
    </td>
    <td valign="top">
      <h3>💬 Where your team already is</h3>
      A rich terminal UI for deep dives, and an <code>@Zuno</code> Slack bot that answers in
      threads. Works with just Jira, local clones and a Claude key.
    </td>
  </tr>
</table>

## 🔬 How an investigation runs

<p align="center">
  <img src="assets/how-it-works.svg" alt="How a Zuno investigation runs: a ticket, stack trace or question goes into the agent loop with your project context and similar past cases. Claude picks tools such as Jira, code search, file reads, git log and blame and memory, plus GitHub, Glean and Slack when configured, and returns a case report with the root cause, files and lines, a confidence level with a self-challenge, and next steps, saved to memory. A fix is proposed as a diff and applied only after you reply; the code enforces that." width="100%">
</p>

## 🚀 Get started

You need **Python 3.10+**, git, a Jira API token, local clones of your repos, and Claude through
the [Anthropic API](https://console.anthropic.com/) or AWS Bedrock.

```bash
git clone https://github.com/Dev-Raj-2/zuno-agent.git && cd zuno-agent
python3 -m venv venv && source venv/bin/activate
pip install -e .
cp config/.env.example config/.env       # then fill it in (below)
zuno
```

The minimum `config/.env`:

```bash
PROJECT_NAME=ShopLite
PROJECT_CONTEXT_FILE=/path/to/project_context.md   # optional, but it's what makes Zuno good

LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=your-anthropic-api-key

JIRA_URL=https://your-company.atlassian.net
JIRA_EMAIL=you@example.com
JIRA_API_TOKEN=your-jira-api-token        # https://id.atlassian.com/manage-profile/security/api-tokens
JIRA_PROJECT_KEY=PROJ

GIT_REPOS_PATH=/path/to/backend-repo,/path/to/frontend-repo
```

On start-up Zuno checks each connection and tells you exactly what's missing. Config is read from
`$ZUNO_ENV_FILE`, then `./config/.env`, the repo's `config/.env`, then `./.env`.

### 🧪 Try it on a sample bug

[`demo/`](demo/README.md) has a fake Jira with one ticket and a script that builds a small
fictional repo with a planted bug:

```bash
python3 demo/fake_jira.py &                       # http://127.0.0.1:8766
bash demo/make_shoplite_repo.sh /tmp/zuno-demo
```

Point `JIRA_URL` at `http://127.0.0.1:8766` (any email and token) and `GIT_REPOS_PATH` at
`/tmp/zuno-demo/shoplite-api`, run `zuno`, and ask **`check SHOP-482`**. The agent still needs a
Claude key.

## 💬 Ask it anything

```
Any new bugs on the board?          Check PROJ-123            Search for payment timeout errors
Why would the confirmation email go out twice?               Fix it
```

| | Command | What it does |
|:-:|---|---|
| 🔀 | `/model [haiku\|sonnet\|opus]` | Show or switch the model |
| 💾 | `/save [name]` · `/resume [name]` · `/sessions` | Save, resume and list sessions |
| 👍 | `/good [note]` · `/wrong [note]` | Feedback on the last answer, remembered |
| 🧠 | `/memory` · `/tools` · `/status` | Memory stats, active tools, connection status |
| 🤖 | `/bot [start\|stop\|restart]` | Control a local Slack bot process |
| ❓ | `/help` | Everything else |

**Enter** sends, **Alt+Enter** adds a line, **Esc** cancels a running investigation.

## 🧰 The toolbox

| | Tool | What it does | Available |
|:-:|---|---|---|
| 🐛 | `jira_search_bugs` · `jira_get_bug` · `jira_add_comment` | Search, read and comment on Jira issues | always |
| 🔎 | `local_search_code` · `local_read_file` | Grep and read your local clones | always |
| 📜 | `local_git_log` · `local_git_blame` | Commit history and blame for a file | always |
| ✏️ | `local_propose_edit` · `local_apply_edit` · `local_discard_edit` | Propose a diff, apply it after you reply, or drop it | always |
| 🧠 | `memory_read` · `memory_write` | Recall and save past investigations | always |
| 🐙 | `github_search_code` · `github_read_file` · `github_list_repos` | Search and read code across a GitHub org | `GITHUB_TOKEN` set |
| 📣 | `slack_notify` | Post a finding to a channel by webhook | `SLACK_WEBHOOK_URL` set |
| 🔭 | `glean_search` · `glean_chat` | Search your company knowledge base | `GLEAN_MCP_URL` + `GLEAN_API_TOKEN` set |

Tools that aren't configured are hidden from the model entirely.

## 📝 Teach it your system

The project context file is plain markdown, sent with every request. Start from
[`examples/project_context.example.md`](examples/project_context.example.md) (a fictional shop)
and cover:

- 🏷️ **What the product does**, in two or three sentences
- 📦 **Repositories**: names as in `GIT_REPOS_PATH` or `GITHUB_REPOS`, what's in each, the stack
- 🔌 **Architecture**: how requests flow, datastores, queues, third-party services
- 📖 **Domain terms** that show up in tickets and code
- 🔥 **Where things usually break**: the modules behind recurring bugs. This pays off most.
- 📏 **Conventions**: ticket keys, feature flags, logging and error-tracking tags
- 🧭 **Frontend or backend**: which paths are which, for classifying bugs

Keep it under about 150 lines and factual. It's sent to your LLM provider, so no secrets.

## 🧰 Configuration

<details>
<summary><b>LLM provider</b></summary>
<br>

| Variable | Default | Notes |
|---|---|---|
| `LLM_PROVIDER` | `anthropic` | `anthropic` or `bedrock`. Unset: Bedrock only when `BEDROCK_ARN_PREFIX` is set and `ANTHROPIC_API_KEY` isn't. |
| `ANTHROPIC_API_KEY` | | Your Anthropic API key |
| `ANTHROPIC_DEFAULT_MODEL` | `sonnet` | `haiku`, `sonnet` or `opus`; `sonnet` maps to `claude-sonnet-5-5` |
| `ANTHROPIC_HAIKU_MODEL` / `_SONNET_MODEL` / `_OPUS_MODEL` | `claude-haiku-5-5` / `claude-sonnet-5-5` / `claude-opus-5-5` | The model ID behind each alias |
| `ANTHROPIC_MAX_TOKENS` | `16000` | Max output tokens per call |
| `ANTHROPIC_SERVER_FALLBACK` | `true` | Use the API's server-side fallback when a model declines a request |

**AWS Bedrock:** set `LLM_PROVIDER=bedrock`, `AWS_PROFILE`, `BEDROCK_ARN_PREFIX` (your inference
profile ARN up to the final `/`) and at least one of `BEDROCK_HAIKU_ID`, `BEDROCK_SONNET_ID`,
`BEDROCK_OPUS_ID`. The region comes from `AWS_REGION`, `AWS_DEFAULT_REGION` or your profile. Zuno
checks your AWS SSO session at start-up and runs `aws sso login` if it has expired; find profiles
with `aws bedrock list-inference-profiles`.

</details>

<details>
<summary><b>Optional integrations and other settings</b></summary>
<br>

| Integration | Variables |
|---|---|
| GitHub search | `GITHUB_TOKEN`, `GITHUB_ORG`, `GITHUB_REPOS` (comma-separated) |
| Slack notifications | `SLACK_WEBHOOK_URL`, `SLACK_CHANNEL` (display name, default `#bug-triage`) |
| Slack bot | `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`, `SLACK_ALLOWED_CHANNEL`, `SLACK_BOT_MODEL` |
| Glean | `GLEAN_MCP_URL`, `GLEAN_API_TOKEN` |

Also: `JIRA_BUG_JQL` (the query behind "any new bugs?"), `MAX_BUGS_PER_RUN`, `DAYS_LOOKBACK`,
`MEMORY_PATH` (default `./memory`). [`config/.env.example`](config/.env.example) lists every option.

</details>

## 🤖 Slack bot

The bot uses Socket Mode, so it needs no public URL.

<details>
<summary><b>Set it up in seven steps</b></summary>
<br>

1. Create an app at [api.slack.com/apps](https://api.slack.com/apps).
2. Turn on **Socket Mode** and create an app-level token (`xapp-...`).
3. Under **OAuth & Permissions**, add the bot scopes `app_mentions:read`, `chat:write`,
   `channels:history` and `groups:history`.
4. Under **Event Subscriptions**, subscribe to `app_mention`.
5. Install the app to your workspace and copy the bot token (`xoxb-...`).
6. Invite the bot to a channel and set `SLACK_ALLOWED_CHANNEL` to that channel's ID.
7. Run `zuno-bot` (or `python run_bot.py`), then `@Zuno check PROJ-123`.

</details>

Zuno answers in the thread and keeps context per thread. In Slack it has a tighter tool budget and
a two-minute timeout, answers only in the allowed channel, and leaves any other channel it's
invited to. Run **one** bot process per Slack app: every Socket Mode client gets each mention, so
two processes means double answers.

## 🔍 What it can and cannot do

| | Can it? |
|---|:-:|
| Read Jira issues, your local clones and their git history | ✅ |
| Comment on a Jira issue | ✅ When the model decides to (`jira_add_comment`) |
| Write to a file | ✅ Only a diff it proposed earlier, after you've replied; the code enforces it |
| Commit, push, or open a pull request | ❌ There is no tool for it |
| Change Jira issues other than commenting | ❌ |
| Use GitHub, Slack or Glean | Only when you configure them |

## 🔐 Privacy

Zuno runs on your machine; the model doesn't. Ticket text, code it reads, git output, memory hits
and your project context file go to the LLM provider you configure (Anthropic, or Bedrock in your
own AWS account) as part of each request. Check that fits your organisation's policy before
pointing it at private code.

Everything else stays local: memory as JSON under `MEMORY_PATH`, sessions under
`~/.zuno_sessions`, secrets in `config/.env` (git-ignored).

## 🩺 Troubleshooting

<details>
<summary><b>Start-up checks and common problems</b></summary>
<br>

| Symptom | Fix |
|---|---|
| `○ Anthropic API — ANTHROPIC_API_KEY not set` | Set `ANTHROPIC_API_KEY` in `config/.env` |
| `✗ AWS Bedrock (SSO)` | `aws sso login --profile <your-profile>`, and check `AWS_PROFILE` |
| `✗ Bedrock models — ... placeholder value` | Fill in `BEDROCK_ARN_PREFIX` and the profile IDs from `aws bedrock list-inference-profiles` |
| `✗ Jira — missing: ...` | Set `JIRA_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN`. A 401 usually means an expired token. |
| `✗ Code repos — none of the paths exist` | Use absolute paths in `GIT_REPOS_PATH` (no `~`) |
| `✗ Project context — file not found` | Check `PROJECT_CONTEXT_FILE`; relative paths resolve from the current folder, then the repo |
| The Slack bot answers twice | More than one bot process is running; stop all but one |
| `Investigation timed out (2 min)` in Slack | Ask something narrower, or use the CLI for deep dives |

</details>

## 🛠️ Development

```bash
pip install -e ".[dev]"
ruff check . && pytest
```

```
zuno/
├── agent.py             agent loop: streaming, parallel tool calls, the edit gate, history repair
├── llm.py               picks the provider from LLM_PROVIDER
├── anthropic_client.py  Anthropic API provider
├── bedrock_client.py    AWS Bedrock provider
├── prompts.py           system prompt and project context loading
├── memory.py            local JSON memory with TF-IDF search
├── cli.py               terminal UI (rich + prompt_toolkit)
├── slack_bot.py         Slack bot (Socket Mode)
├── auth.py              start-up health checks
└── tools/               Jira, local code, GitHub, Slack, Glean and memory tools
```

The demo GIF is recorded with [VHS](https://github.com/charmbracelet/vhs): `vhs demo/zuno.tape`.
See [demo/README.md](demo/README.md).

## 🗺️ Roadmap

- [x] Tool-calling agent with parallel tool calls and streaming
- [x] Local memory with TF-IDF recall and `/good` / `/wrong` feedback
- [x] Confidence levels with a self-challenge step
- [x] Diff proposals with a code-enforced approval gate
- [x] Terminal UI and Slack bot
- [x] Anthropic API and AWS Bedrock providers
- [x] Optional GitHub, Slack and Glean tools
- [x] A fake Jira and sample repo for trying it out
- [ ] Trackers beyond Jira: GitHub Issues, Linear
- [ ] Turn off code edits from Slack with one setting
- [ ] First release on PyPI

## 🙏 Thanks

- [Claude](https://www.anthropic.com/claude) does the investigating.
- [Rich](https://github.com/Textualize/rich) and [prompt_toolkit](https://github.com/prompt-toolkit/python-prompt-toolkit)
  power the terminal UI; [Bolt for Python](https://github.com/slackapi/bolt-python) powers the bot.
- [VHS](https://github.com/charmbracelet/vhs) by Charm records the demo, in the
  [Catppuccin](https://github.com/catppuccin/catppuccin) Mocha colours this README borrows.

## 📄 Licence

[MIT](LICENSE). Use it, change it, share it.
