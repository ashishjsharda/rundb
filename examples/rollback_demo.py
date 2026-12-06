"""An agent breaks its own working state, then rolls back instead of patching it.

    python examples/rollback_demo.py

The agent plans a schema migration and saves its state with checkpoint() at each safe
point. Step 3 corrupts the state and the tests fail. what_failed() points at the last
checkpoint taken before the failure, the agent rolls back to the known-good one, and
replay() shows the path it actually took. Nothing is deleted: the broken attempt is
still in the lineage for diagnosis.

No LLM or network needed; the "tools" are simulated.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))  # run from a clone without installing

from rundb import connect

DB_PATH = "rollback-demo.db"


def main() -> None:
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(DB_PATH + suffix):
            os.remove(DB_PATH + suffix)
    db = connect(DB_PATH, fingerprint=False)

    run = db.start_run("billing-service", goal="add a currency column to invoices")
    db.log_span(run, "tool", "inspect_schema", output="invoices(id, amount)")
    db.checkpoint(run, {"schema": {"invoices": ["id", "amount"]}, "plan": ["add column", "backfill", "test"],
                        "done": []}, label="planned")

    db.log_span(run, "write", "alter_table", input="ALTER TABLE invoices ADD currency TEXT NOT NULL",
                output="ok")
    db.checkpoint(run, {"schema": {"invoices": ["id", "amount", "currency"]}, "done": ["add column"]},
                  merge=True)

    db.log_span(run, "write", "backfill", input="UPDATE invoices SET currency = NULL", output="0 rows")
    db.checkpoint(run, {"done": ["add column", "backfill"], "notes": "backfill skipped"}, merge=True)
    db.log_span(run, "tool", "pytest", error="IntegrityError: NOT NULL constraint failed: invoices.currency")

    report = db.what_failed(run)
    print("what_failed ->", report["suggested_next_step"], "\n")

    # The latest checkpoint already holds the broken state, so go back to the plan instead.
    retry = db.rollback(run, "planned", goal="add currency with a default")
    print("rolled back to 'planned'; state is now:", json.dumps(db.state(retry)), "\n")
    print("diff between the broken run and the retry:")
    for path, change in db.diff_state(run, retry)["changed"].items():
        print(f"  ~ {path}: {json.dumps(change['from'])} -> {json.dumps(change['to'])}")

    db.log_span(retry, "write", "alter_table", input="ALTER TABLE invoices ADD currency TEXT NOT NULL DEFAULT 'USD'",
                output="ok")
    db.checkpoint(retry, {"schema": {"invoices": ["id", "amount", "currency"]}, "done": ["add column", "backfill"]},
                  merge=True, label="migrated")
    db.log_span(retry, "tool", "pytest", output="48 passed")
    db.end_run(retry, "succeeded")

    print("\nreplay (the path that worked):")
    for s in db.replay(retry)["steps"]:
        if s["type"] == "checkpoint":
            print(f"  ◆ checkpoint {s['label'] or ''}")
        else:
            print(f"  {'✗' if s['error'] else '✓'} {s['name']}: {s['error'] or s['output']}")
    print(f"\nTry:  rundb --db {DB_PATH} replay {retry.id}")
    print(f"      rundb --db {DB_PATH} checkpoints {retry.id} --lineage")
    db.close()


if __name__ == "__main__":
    main()
