# Examples

- `coding_agent_retry.py`: an agent retries a failing `pytest` 5 times, asks `what_failed`, forks, fixes it and remembers the fix. A second agent reads that memory and passes on its first try. It runs from a clone without installing anything.
- `rollback_demo.py`: an agent checkpoints its state during a schema migration, breaks it, rolls back to the known-good checkpoint, diffs the two states and replays the path that worked.
