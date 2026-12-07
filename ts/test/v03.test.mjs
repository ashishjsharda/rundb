import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";
import { RunDB, RunDBError, canonicalJson } from "../dist/index.js";

const here = dirname(fileURLToPath(import.meta.url));
const tmp = () => join(mkdtempSync(join(tmpdir(), "rundb-")), "agent.db");
const open = (p = tmp()) => new RunDB(p, { fingerprint: false });

test("checkpoint, merge and state", () => {
  const db = open();
  const run = db.startRun("app", "refactor");
  assert.deepEqual(db.state(run), {});
  db.logSpan(run, "tool", "read", { output: "ok" });
  const c1 = db.checkpoint(run, { plan: ["a", "b"], files: { "x.py": "v1" } }, "planned");
  db.checkpoint(run, { step: 1, plan: null }, null, { merge: true });
  assert.deepEqual(db.state(run), { files: { "x.py": "v1" }, step: 1 });
  const cps = db.checkpoints(run);
  assert.deepEqual(cps.map((c) => c.label), ["planned", null]);
  assert.equal(cps[0].span_id, db.spans(run)[0].id);
  assert.equal(db.getCheckpoint("planned", { run }).id, c1);
  assert.throws(() => db.checkpoint(run, ["x"]), RunDBError);
  assert.throws(() => db.sql("DELETE FROM checkpoints"), /append-only/);
});

test("rollback, diff and replay", () => {
  const db = open();
  const run = db.startRun("app", "migrate");
  const s1 = db.logSpan(run, "tool", "plan", { output: "ok" });
  const cp = db.checkpoint(run, { schema: "v1", cfg: { port: 80 } }, "safe");
  db.logSpan(run, "tool", "migrate", { output: "ok" });
  db.checkpoint(run, { schema: "v2", cfg: { port: 8080, tls: true } }, "after");
  const bad = db.logSpan(run, "tool", "pytest", { error: "IntegrityError" });

  const report = db.whatFailed(run);
  assert.equal(report.rollback_to.label, "after");
  assert.match(report.suggested_next_step, /rollback\(\)/);

  const retry = db.rollback(run, "safe", { goal: "again" });
  assert.equal(retry.from_checkpoint_id, cp);
  assert.equal(retry.branch_name, "rollback-1");
  assert.equal(db.getRun(run).status, "forked");
  assert.deepEqual(db.state(retry), { schema: "v1", cfg: { port: 80 } });
  assert.equal(db.whatFailed(retry).errors[0].span_id, bad);

  const d = db.diffState(cp, run);
  assert.deepEqual(d.changed, { "cfg.port": { from: 80, to: 8080 }, schema: { from: "v1", to: "v2" } });
  assert.deepEqual(d.added, { "cfg.tls": true });
  assert.equal(db.diffState(cp, retry).equal, true);

  const s4 = db.logSpan(retry, "tool", "migrate", { output: "with defaults" });
  assert.deepEqual(db.replay(retry).steps.map((s) => s.id), [s1, cp, s4]);
  assert.throws(() => db.rollback(db.startRun("app")), /no checkpoint/);
});

test("canonical JSON matches Python, and Python reads TS checkpoints", (t) => {
  const PY = ["python3", "python"].find((c) => spawnSync(c, ["--version"]).status === 0);
  if (!PY) return t.skip("python not available");
  const p = tmp();
  const db = open(p);
  const run = db.startRun("shared");
  const state = { b: 1, a: [1, { y: "é", x: null }], c: { z: 2.5, d: true } };
  const cp = db.checkpoint(run, state, "ts");
  const sha = db.checkpoints(run)[0].sha256;
  db.close();
  const pyPath = join(here, "..", "..", "python");
  const out = spawnSync(PY, ["-c", `
import sys, json, hashlib; sys.path.insert(0, ${JSON.stringify(pyPath)})
from rundb import connect
from rundb.client import canonical_json
db = connect(${JSON.stringify(p)}, fingerprint=False)
state = json.loads(${JSON.stringify(JSON.stringify(state))})
print(hashlib.sha256(canonical_json(state).encode()).hexdigest())
print(json.dumps(db.state(${JSON.stringify(run.id)}), sort_keys=True))
print(db.rollback(${JSON.stringify(run.id)}, "ts").from_checkpoint_id)`], { encoding: "utf8" });
  assert.equal(out.status, 0, out.stderr);
  const [pySha, pyState, fromCp] = out.stdout.trim().split(/\r?\n/);
  assert.equal(pySha, sha);
  assert.deepEqual(JSON.parse(pyState), state);
  assert.equal(fromCp, cp);
  assert.equal(canonicalJson({ b: 1, a: "é" }), '{"a":"é","b":1}');
});
