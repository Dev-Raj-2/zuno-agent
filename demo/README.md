# Demo: try Zuno without Jira or a real codebase

- `fake_jira.py`: a tiny, stdlib-only Jira stand-in with one fictional ticket, `SHOP-482`
  ("Discount applied twice on checkout"). It is read-only.
- `make_shoplite_repo.sh <dir>`: builds `<dir>/shoplite-api`, a small fictional git repo
  with a planted pricing bug and a short commit history.

## Try it with the real agent

```bash
python3 demo/fake_jira.py &                     # http://127.0.0.1:8766
bash demo/make_shoplite_repo.sh /tmp/zuno-demo
```

Then in `config/.env` set:

```bash
PROJECT_NAME=ShopLite
JIRA_URL=http://127.0.0.1:8766
JIRA_EMAIL=demo@example.com
JIRA_API_TOKEN=demo
GIT_REPOS_PATH=/tmp/zuno-demo/shoplite-api
ANTHROPIC_API_KEY=...                           # the agent itself needs an LLM
```

Run `zuno` and ask `check SHOP-482`.

## Re-record the GIF

Install [vhs](https://github.com/charmbracelet/vhs) and Zuno (`pip install -e .`), start
the fake Jira, then run `vhs demo/zuno.tape`, which writes `assets/demo.gif`.

`demo.py replay` calls Zuno's real tools live and then prints the answer Claude gave for
that output in a real session. The model's answer is replayed, so recording needs no API
key and the GIF is the same every time.
