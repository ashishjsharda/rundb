# RunDB

**The local-first database for AI agents.**
Every run, retry, fork, trace and lesson learned, in one SQLite file.

[![PyPI](https://img.shields.io/pypi/v/rundb-ai?color=blue&label=pypi)](https://pypi.org/project/rundb-ai/)
[![Downloads](https://img.shields.io/pepy/dt/rundb-ai?label=downloads)](https://pepy.tech/project/rundb-ai)
[![Monthly downloads](https://img.shields.io/pypi/dm/rundb-ai?label=downloads%2Fmonth)](https://pypistats.org/packages/rundb-ai)
[![Python](https://img.shields.io/pypi/pyversions/rundb-ai)](https://pypi.org/project/rundb-ai/)
[![CI](https://github.com/ashishjsharda/rundb/actions/workflows/ci.yml/badge.svg)](https://github.com/ashishjsharda/rundb/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-green)](https://github.com/ashishjsharda/rundb/blob/main/LICENSE)
[![GitHub stars](https://img.shields.io/github/stars/ashishjsharda/rundb?style=social)](https://github.com/ashishjsharda/rundb)

---

## What it is

Coding agents retry the same failing step, and the next agent starts from zero and
repeats it. RunDB records every run, retry, fork and fix in one SQLite file, so
an agent can ask what already failed, what fixed it, and roll its state back to a
known-good point.

- **One file, no server.** SQLite with full-text search. Works offline.
- **Runs, retries and forks**, each linked to the attempt it came from.
- **Search** over every step, error and memory. Hits return `run_id` and `span_id`.
- **`what_failed()`** returns recent errors, known fixes and a suggested next step.
- **Fixes linked to failures.** `remember(..., fixes=<span>)` is matched the next time
  the same error shows up, from any tool, and flagged as stale when your lockfiles change.
- **Checkpoints and rollback** (0.3). `checkpoint()` saves the agent's state;
  `rollback()` starts a new run from a known-good checkpoint. Nothing is deleted.
- **MCP server**, so Claude Code, Cursor and other agents can use it directly.
- **No dependencies.** Python standard library only.

## Install

```bash
pip install rundb-ai
```

This installs the `rundb` Python package and the `rundb` command.
Python 3.10+.

## Quickstart

```python
from rundb import connect

db = connect("agent.db")  # created on first use
run = db.start_run("my-repo", goal="make tests pass")

bad = db.log_span(run, "tool", "pytest",
                  error="ModuleNotFoundError: No module named 'requests'")
print(db.what_failed(run)["suggested_next_step"])

retry = db.fork_run(run, goal="install deps first")
db.remember("my-repo", "tests.setup",
            "pip install -r requirements.txt before pytest",
            kind="constraint", fixes=bad)
db.end_run(retry, "succeeded")

for hit in db.search("ModuleNotFoundError"):
    print(hit["source"], hit["run_id"], hit["snippet"])
```

## Use it from your coding agent (MCP)

**Claude Code**

```bash
claude mcp add rundb -- rundb mcp
```

**Cursor, Windsurf or any MCP client**

```json
{
  "mcpServers": {
    "rundb": { "command": "rundb", "args": ["mcp"] }
  }
}
```

Tools: `start_run`, `log_span`, `end_run`, `fork_run`, `what_failed`,
`remember`, `recall`, `search`, `list_runs`, `get_run`, `checkpoint`, `get_state`,
`rollback`, `diff_state`, `replay`, `sql` (read-only).

## CLI

```bash
rundb init                  # create agent.db
rundb runs                  # recent runs
rundb tail -f               # follow the latest run live
rundb search "timeout"      # full-text search
rundb failed my-repo        # errors plus a suggested next step
rundb rollback <run_id>     # new run from the last checkpoint before the error
rundb replay <run_id>       # the path that led to this run
rundb sql "select * from runs limit 5"
```

## API at a glance

| Call | Does |
|---|---|
| `connect(path)` | Open or create the database file |
| `start_run(workspace, goal)` | Start a run |
| `log_span(run, kind, name, ...)` | Record a step (`tool`, `thought`, ...) |
| `end_run(run, status)` | Finish with `succeeded`, `failed`, ... |
| `fork_run(run, goal)` | Retry on a linked branch |
| `remember(workspace, key, value, fixes=span)` | Save a durable fix |
| `search(query, **filters)` | Ranked full-text search |
| `what_failed(run or workspace)` | Errors, known fixes, next step |
| `checkpoint(run, state, label)` | Save the agent's state at this point |
| `rollback(run, to=label)` | New run starting from an earlier checkpoint |
| `state(run)`, `diff_state(a, b)`, `replay(run)` | Current state, what changed, how it got here |
| `sql(query, params)` | Plain SQL |

## Also available

- **TypeScript SDK:** `npm install rundb-ai`. It uses the same file format, so
  Python and Node agents can share one database.
- **Full docs, benchmarks and design notes:**
  [github.com/ashishjsharda/rundb](https://github.com/ashishjsharda/rundb)

If RunDB saves your agent a retry loop, a ⭐ on
[GitHub](https://github.com/ashishjsharda/rundb) helps others find it.

---

Apache-2.0 · Built by [Ashish Sharda](https://github.com/ashishjsharda)
