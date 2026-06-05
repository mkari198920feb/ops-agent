# ops-agent

A Claude-powered SRE/DevOps assistant that can answer questions about your infra, analyze logs, and pull context from your own runbooks and docs.

Built for my own workflow — tired of switching tabs between Confluence, PagerDuty, and a dozen dashboards at 2am during an incident.

---

## What it does

- **RAG over your runbooks** — point it at a folder of markdown/text docs, it chunks, embeds, and lets you query them in natural language
- **Log analysis** — paste or pipe in logs and ask what's going wrong
- **SRE Q&A agent** — has tools for common SRE tasks: latency percentile math, SLO burn rate calculations, incident timeline summarization
- **Conversational** — remembers context within a session so you can follow up without re-explaining

## What it doesn't do (yet)

- Live infra querying (no kubectl exec, no cloud API calls) — that's v2 territory and I want to think through the blast radius more carefully
- Persistent memory across sessions
- Multi-user / auth

---

## Stack

| Layer | Choice | Why |
|---|---|---|
| LLM | Claude claude-opus-4-20250514 / claude-sonnet-4-20250514 | Best reasoning for technical content |
| Embeddings | `sentence-transformers` (local) | No vendor lock-in for embeddings |
| Vector store | ChromaDB (local, file-backed) | Simple, no infra to run |
| Agent framework | Custom (thin wrapper) | Langchain felt like overkill here |
| CLI | `click` + `rich` | Because life's too short for argparse |

---

## Quickstart

```bash
git clone https://github.com/yourusername/ops-agent.git
cd ops-agent
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# set your key
export ANTHROPIC_API_KEY=sk-ant-...

# index your runbooks (optional but useful)
ops-agent index ./docs/runbooks

# start chatting
ops-agent chat
```

## Indexing docs

```bash
# index a directory
ops-agent index ./my-runbooks

# check what's indexed
ops-agent index --list

# clear and re-index
ops-agent index ./my-runbooks --reset
```

## Running the agent

```bash
# interactive chat
ops-agent chat

# one-shot query
ops-agent ask "what's the SLO burn rate if error rate is 2% over 1hr window?"

# analyze a log file
ops-agent logs ./path/to/service.log

# pipe logs in
tail -n 500 /var/log/app.log | ops-agent logs -
```

---

## Project layout

```
ops-agent/
├── ops_agent/
│   ├── agent/
│   │   ├── __init__.py
│   │   ├── core.py          # main agent loop + tool dispatch
│   │   └── prompts.py       # system prompt, tool descriptions
│   ├── rag/
│   │   ├── __init__.py
│   │   ├── chunker.py       # doc chunking logic
│   │   ├── embedder.py      # sentence-transformer wrapper
│   │   └── store.py         # chromadb interface
│   ├── tools/
│   │   ├── __init__.py
│   │   ├── slo.py           # SLO/error budget calculations
│   │   ├── log_parser.py    # log analysis helpers
│   │   └── summarizer.py    # incident timeline summarizer
│   ├── cli.py               # click entrypoint
│   └── config.py            # env + settings
├── tests/
│   ├── test_rag.py
│   ├── test_tools.py
│   └── test_agent.py
├── docs/
│   └── sample-runbook.md
├── scripts/
│   └── setup_dev.sh
├── .github/
│   └── workflows/
│       └── ci.yml
├── pyproject.toml
├── requirements.txt
├── requirements-dev.txt
└── .env.example
```

---

## Config

Copy `.env.example` to `.env`:

```
ANTHROPIC_API_KEY=
ANTHROPIC_MODEL=claude-sonnet-4-20250514      # or claude-opus-4-20250514 for heavier tasks
CHROMA_PERSIST_DIR=~/.ops-agent/chroma
EMBED_MODEL=all-MiniLM-L6-v2
MAX_CONTEXT_CHUNKS=5
LOG_LEVEL=INFO
```

---

## Development

```bash
pip install -r requirements-dev.txt
pytest tests/ -v
```

There's a pre-commit config for ruff + black. Run `pre-commit install` after cloning if you want linting on commit.

---

## Notes / known issues

- First run with a large doc set is slow — embedding is CPU-bound. It persists to disk so subsequent runs are fast.
- The log analyzer works best with structured logs (JSON, logfmt). Free-form logs from legacy apps are hit or miss.
- `claude-opus-4-20250514` gives noticeably better answers for complex incident timelines but costs more. `claude-sonnet-4-20250514` is fine for most stuff.

---

## License

MIT
