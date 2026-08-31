# personal-os

A local-first personal technical curiosity assistant. Capture raw thoughts
instantly, triage them in batch into a lightweight idea pool, and promote only
the ideas you commit to into living project proposals; save URLs into a
technical reading library and ask it what to read next. Everything runs on your
machine: SQLite for storage, [Ollama](https://ollama.com) for all LLM
functionality. No paid APIs, no server, no cloud.

## The capture → triage → promote flow

`brain` is deliberately dumb and instant: it writes your dump to an inbox with
**zero LLM calls** (milliseconds, Ollama never loads). When *you* choose, `pos
triage` batch-processes the whole inbox with exactly **two** structured LLM
calls — one to split the dumps into distinct thoughts, one to decide where each
goes — while plain code does the searching and executing in between. Thoughts
land as lightweight **ideas** or as notes on existing projects; **triage never
creates projects**. Your project list only grows when you run `pos promote`.

## Architecture

```
brain (capture)  →  inbox (thoughts table)          # no LLM
pos triage       →  extract → search (FTS) → decide → ideas / project notes
pos promote      →  idea → project                  # no LLM, explicit
pos read         →  FTS search / random unread pick # no LLM
add-resource     →  metadata fetch → LLM enrichment → repository
```

The LLM (Ollama) is only involved in `pos triage` and `add-resource`
enrichment; everything else is instant, rule-based code.

- **`src/personal_os/cli.py`** — the `pos` command (plus standalone `brain` and
  `add-resource` scripts). Thin: gathers input, shows progress, prints results.
- **`agent/triage.py`** — the batched triage pipeline: two `structured` LLM
  calls with code (FTS search, action execution, id validation) in between. No
  tool schemas, no growing transcript, and a hard rule that no action can
  create a project.
- **`agent/agent.py`** — a plain tool-calling loop: send the conversation to
  the model, execute any tool calls it makes, feed results back, repeat until
  it answers in prose (with a max-iteration guard). No agent framework.
  Currently no CLI command uses it (`read` went rule-based); it is kept, with
  the tool registry, for a future conversational flow.
- **`agent/tools.py`** — the only actions the model can take:
  `search_projects`, `get_project`, `create_project`, `update_project`,
  `append_project_timeline`, `link_projects`, `search_resources`,
  `get_resource`, `add_resource`, `update_resource`, `recommend_resources`,
  `link_resource_to_project`. Each has a Pydantic argument schema; errors are
  returned to the model as JSON, never raised. **The LLM never sees SQL.**
- **`repository.py`** — the only layer that touches the database. CRUD plus
  full-text search (SQLite FTS5 virtual tables kept in sync by triggers, with a
  LIKE fallback). Meaningful project changes are auto-logged to the timeline.
- **`models.py` / `db.py`** — SQLAlchemy models (`thoughts`, `ideas`,
  `projects`, `timeline_entries`, `project_links`, `resources`,
  `project_resources`) and schema/FTS setup.
- **`llm/base.py`** — the `LLMProvider` protocol (`chat` with tools,
  `structured` with a Pydantic schema). The agent depends only on this, so a
  new backend (OpenAI-compatible server, llama.cpp, ...) is one small class in
  `llm/`; `llm/ollama_provider.py` is the only implementation today.
- **`ingest/metadata.py`** — best-effort URL metadata (HTML tags; GitHub API
  and YouTube oEmbed special cases, both free and keyless).

Data lives in `~/.personal-os/personal_os.db`.

## Setup

Requires Python ≥ 3.10 and a running Ollama with a tool-calling model pulled:

```sh
ollama pull qwen3:8b        # default model; any tool-capable model works

python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
source .venv/bin/activate   # or invoke .venv/bin/pos directly
```

## Configuration

Everything is configured via environment variables (all optional):

| Variable      | Default                          | Meaning                          |
|---------------|----------------------------------|----------------------------------|
| `POS_MODEL`   | `qwen3:8b`                       | Ollama model to use              |
| `OLLAMA_HOST` | `http://localhost:11434`         | Ollama server                    |
| `POS_DB_PATH` | `~/.personal-os/personal_os.db`  | SQLite database location         |
| `POS_THINK`   | off                              | `1` enables qwen3 thinking mode (slower, sometimes smarter) |
| `POS_NUM_CTX` | `16384`                          | Context window requested from Ollama |

## Usage

```sh
# capture a thought — instant, no LLM; it lands in the inbox
brain "I want to learn more about eBPF networking"
brain "Maybe I could use my FPGA board to build an order book"

# multi-line dump: run with no arguments and type away (Ctrl-D to finish),
# or pipe text in
brain
pbpaste | brain
brain --now "..."             # capture and triage immediately

# when you feel like it: file the whole inbox in one shot (2 LLM calls total).
# Thoughts merge into existing ideas, attach to existing projects as notes,
# or become new ideas — never new projects.
pos triage
pos inbox                     # what's waiting (--all includes processed)
pos ideas                     # the idea pool, with mention counts

# the only way an idea becomes a project: your explicit say-so
pos promote "internet archiving"
pos promote 3 --kind learning --status future
pos promote "weekly writing" --kind commitment --cadence weekly

# save a resource — metadata is fetched, the LLM classifies and tags it,
# and it is linked to related projects automatically
add-resource "https://example.com/paper"
add-resource "https://github.com/torvalds/linux" --notes "reference"

# ask your library for something to read — rule-based, instant, no LLM:
pos read fpga networking     # topic → closest matches (unread first)
pos read                     # wildcard → a random unread pick

# browse
pos projects                  # all projects/interests/commitments
pos projects --status active --kind project
pos project "FPGA Exchange Simulator"   # full living proposal + timeline
pos resources                 # reading library
pos resources --status unread --topic fpga
```

(`read` can't be a standalone command because it's a shell builtin — use
`pos read`, or `alias readme='pos read'` if you want something shorter.)

## Tests

No network or Ollama needed — the agent is tested against a scripted fake
provider, and metadata parsing against local HTML:

```sh
.venv/bin/pytest
```
