# Changelog

## 0.3.1 (Python only)

- Rewrote the PyPI description in plain language. No code changes.
- Fixed the TypeScript/Python interop test on Windows (CRLF line endings).

## 0.3.0

Versioned agent state: Git-style checkpoints and rollback for what an agent is holding in its head.

- **`checkpoint(run, state, label=None, merge=False)`** saves a full JSON snapshot of the agent's working state at a point in the trace. `merge=True` changes only some keys (`None`/`null` removes one). Checkpoints are append-only, hashed with canonical JSON (the same hash in Python and TypeScript) and tied to the last span of the run.
- **`state(run)`** returns the current state. Forks inherit their parent's state as of the fork; rollbacks start from their checkpoint.
- **`rollback(run, to=None)`** starts a new run from an earlier checkpoint (id or label). Nothing is deleted: the failed attempt stays in the lineage, so `what_failed()` still sees it. With no target it picks the last checkpoint taken before the most recent error. `fork_run(..., from_checkpoint=)` does the same with fork naming.
- **`diff_state(a, b)`** compares two checkpoints or runs key by key, with dotted paths for nested objects.
- **`replay(run)`** returns the effective history across forks and rollbacks: every span and checkpoint on the path that led to this run, leaving out work abandoned by a rollback.
- `what_failed()` on a run now returns `rollback_to` and mentions it in the suggested next step.
- CLI: `checkpoint`, `state`, `checkpoints`, `rollback`, `diff`, `replay`. MCP tools: `checkpoint`, `get_state`, `rollback`, `diff_state`, `replay`. TypeScript: `checkpoint`, `state`, `checkpoints`, `getCheckpoint`, `rollback`, `diffState`, `replay`, `canonicalJson`.
- Migration 003 adds the `checkpoints` table and `runs.from_checkpoint_id`, and upgrades existing databases in place.
- New example: `examples/rollback_demo.py`.

## 0.2.0

Built from early user feedback.

- **Exact fix matching.** `remember(..., fixes=<failed span id>)` links a memory to the failure it solves and stores the error signature, tool and tool version. `what_failed()` matches fixes by signature first (same tool preferred; fixes still apply across tools) before falling back to full-text search. Each fix reports `match: "exact" | "text"`.
- **Stale-fix detection.** Memories are stamped with the git commit and dependency lockfile hashes when saved. `recall()` and `what_failed()` flag a fix as `stale` when a lockfile has changed since then; a new commit alone is reported in `env_changes` but not treated as stale. Set `RUNDB_FINGERPRINT=0` to disable.
- **Better repeat grouping.** Error signatures now fold UUIDs and runs of 8+ hex characters (commit SHAs, temp names) before digits.
- **Tool and version filters.** `log_span(..., version=)`, `search(tool=, version=)`, `what_failed(tool=, version=)` and `recall(tool=)`, plus matching CLI flags (`--tool`, `--tool-version`, `--fixes`) and MCP arguments.
- Migration 002 upgrades existing v0.1 databases in place.
- TypeScript package is published as `rundb-ai` on npm (same name as on PyPI).
- TypeScript: requires Node 22.16+ or 24+, since earlier `node:sqlite` builds ship without FTS5. Older versions now fail with a clear message instead of "no such module: fts5".
- "How `what_failed()` works" section in the README.

## 0.1.1

- Rewrote the PyPI page: badges, feature list, MCP setup, API table.
- Added Python version classifiers and project links.

## 0.1.0

- First release: the SQLite schema (7 tables, FTS5 search, append-only guards), the Python SDK, the `rundb` CLI, the stdio MCP server with tools plus `latest-failures` and `run` resources, the TypeScript SDK on `node:sqlite`, a coding-agent retry example and a benchmark.
