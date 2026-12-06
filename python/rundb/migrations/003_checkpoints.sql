-- RunDB schema, migration 003 (v0.3.0): versioned agent state.
-- Canonical copy; python/ and ts/ copies must match.
--
-- A checkpoint is a full JSON snapshot of an agent's working state, taken at a point in a
-- run's trace. Checkpoints are append-only: rolling back never deletes anything, it starts
-- a new run from an earlier checkpoint (runs.from_checkpoint_id).

CREATE TABLE checkpoints (
  id          TEXT PRIMARY KEY,
  run_id      TEXT NOT NULL REFERENCES runs(id),
  span_id     TEXT REFERENCES spans(id),          -- last span of the run when taken (NULL: none yet)
  label       TEXT,
  state       TEXT NOT NULL CHECK (json_valid(state) AND json_type(state) = 'object'),
  sha256      TEXT NOT NULL,                      -- hash of the canonical state JSON
  created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
CREATE INDEX idx_checkpoints_run   ON checkpoints(run_id, created_at);
CREATE INDEX idx_checkpoints_label ON checkpoints(run_id, label);
CREATE INDEX idx_checkpoints_sha   ON checkpoints(sha256);

CREATE TRIGGER checkpoints_no_update BEFORE UPDATE ON checkpoints
BEGIN SELECT RAISE(ABORT, 'checkpoints are append-only'); END;
CREATE TRIGGER checkpoints_no_delete BEFORE DELETE ON checkpoints
BEGIN SELECT RAISE(ABORT, 'checkpoints are append-only'); END;

-- The checkpoint a run was started from (set by rollback / fork_run(from_checkpoint=...)).
ALTER TABLE runs ADD COLUMN from_checkpoint_id TEXT REFERENCES checkpoints(id);
CREATE INDEX idx_runs_checkpoint ON runs(from_checkpoint_id);

DROP TRIGGER runs_append_only;
CREATE TRIGGER runs_append_only
BEFORE UPDATE OF id, workspace_id, parent_run_id, branch_name, goal, model, started_at,
                 from_checkpoint_id ON runs
BEGIN
  SELECT RAISE(ABORT, 'runs are append-only: only status, ended_at and meta may change');
END;
