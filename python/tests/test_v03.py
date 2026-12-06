"""v0.3.0: versioned agent state (checkpoints, state, rollback, diff_state, replay)."""

import sqlite3

import pytest

from rundb import RunDBError, connect
from rundb.client import canonical_json


@pytest.fixture
def db(tmp_path):
    d = connect(tmp_path / "agent.db", fingerprint=False)
    yield d
    d.close()


def test_checkpoint_and_state(db):
    run = db.start_run("app", "refactor")
    assert db.state(run) == {}
    db.log_span(run, "tool", "read", output="ok")
    c1 = db.checkpoint(run, {"plan": ["a", "b"], "files": {"x.py": "v1"}}, "planned")
    assert db.state(run) == {"plan": ["a", "b"], "files": {"x.py": "v1"}}
    db.checkpoint(run, {"step": 1, "plan": None}, merge=True)
    assert db.state(run) == {"files": {"x.py": "v1"}, "step": 1}
    cps = db.checkpoints(run)
    assert [c["label"] for c in cps] == ["planned", None]
    assert cps[0]["id"] == c1 and cps[0]["span_id"] == db.spans(run)[0]["id"]
    assert db.get_checkpoint("planned", run=run)["id"] == c1


def test_checkpoint_validation_and_append_only(db):
    run = db.start_run("app")
    with pytest.raises(RunDBError):
        db.checkpoint(run, ["not", "a", "dict"])
    with pytest.raises(RunDBError):
        db.checkpoint(run)
    cid = db.checkpoint(run, {"a": 1})
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        db.sql("UPDATE checkpoints SET label = 'x' WHERE id = ?", (cid,))
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        db.sql("DELETE FROM checkpoints")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        db.sql("UPDATE runs SET from_checkpoint_id = ? WHERE id = ?", (cid, run.id))
    db.end_run(run, "failed")
    with pytest.raises(RunDBError, match="fork it"):
        db.checkpoint(run, {"a": 2})


def test_canonical_hash_is_order_and_float_independent(db):
    run = db.start_run("app")
    a = db.checkpoint(run, {"b": 1.0, "a": [1, {"y": 2, "x": 3}]})
    b = db.checkpoint(run, {"a": [1, {"x": 3, "y": 2}], "b": 1})
    cps = {c["id"]: c for c in db.checkpoints(run)}
    assert cps[a]["sha256"] == cps[b]["sha256"]
    assert canonical_json({"b": 1.0, "a": "é"}) == '{"a":"é","b":1}'


def test_fork_inherits_state_at_fork_time(db):
    run = db.start_run("app")
    db.checkpoint(run, {"v": 1})
    child = db.fork_run(run)
    assert db.state(child) == {"v": 1}
    db.checkpoint(child, {"v": 2})
    assert db.state(child) == {"v": 2}
    assert db.state(run) == {"v": 1}
    grandchild = db.fork_run(child)
    assert db.state(grandchild) == {"v": 2}


def test_rollback_defaults_to_last_checkpoint_before_failure(db):
    run = db.start_run("app", "migrate db")
    db.log_span(run, "tool", "plan", output="3 steps")
    good = db.checkpoint(run, {"step": 1, "schema": "v1"}, "before-migration")
    db.log_span(run, "tool", "migrate", output="ok")
    db.checkpoint(run, {"step": 2, "schema": "v2-broken"}, "after-migration")
    bad = db.log_span(run, "tool", "pytest", error="IntegrityError: NOT NULL constraint failed")

    report = db.what_failed(run)
    assert report["rollback_to"]["id"] != good  # latest checkpoint before the error wins
    assert report["rollback_to"]["label"] == "after-migration"
    assert "rollback()" in report["suggested_next_step"]

    retry = db.rollback(run, "before-migration", goal="migrate with defaults")
    assert retry.from_checkpoint_id == good
    assert retry.parent_run_id == run.id and retry.branch_name == "rollback-1"
    assert db.get_run(run).status == "forked"
    assert db.state(retry) == {"step": 1, "schema": "v1"}
    # failure history is kept for diagnosis
    assert db.what_failed(retry)["errors"][0]["span_id"] == bad


def test_rollback_without_target_and_errors(db):
    run = db.start_run("app")
    with pytest.raises(RunDBError, match="no checkpoint"):
        db.rollback(run)
    cid = db.checkpoint(run, {"a": 1})
    assert db.rollback(run).from_checkpoint_id == cid
    other = db.start_run("app")
    foreign = db.checkpoint(other, {"z": 1})
    with pytest.raises(RunDBError, match="lineage"):
        db.rollback(db.start_run("app"), foreign)
    with pytest.raises(RunDBError, match="not found"):
        db.rollback(run, "nope")


def test_diff_state(db):
    run = db.start_run("app")
    a = db.checkpoint(run, {"plan": ["a"], "cfg": {"port": 80, "host": "x"}, "old": True})
    b = db.checkpoint(run, {"plan": ["a", "b"], "cfg": {"port": 8080, "host": "x", "tls": True}, "n": 1.0})
    d = db.diff_state(a, b)
    assert d["equal"] is False
    assert d["added"] == {"cfg.tls": True, "n": 1.0}
    assert d["removed"] == {"old": True}
    assert d["changed"] == {"cfg.port": {"from": 80, "to": 8080}, "plan": {"from": ["a"], "to": ["a", "b"]}}
    assert db.diff_state(b, run)["equal"] is True  # a run id means its current state
    with pytest.raises(RunDBError):
        db.diff_state(a, "missing")


def test_replay_follows_effective_path(db):
    run = db.start_run("app", "ship")
    s1 = db.log_span(run, "tool", "plan", output="ok")
    cp = db.checkpoint(run, {"p": 1}, "planned")
    s2 = db.log_span(run, "tool", "edit", output="ok")
    s3 = db.log_span(run, "tool", "pytest", error="boom")
    retry = db.rollback(run, cp)
    s4 = db.log_span(retry, "tool", "edit", output="better")
    cp2 = db.checkpoint(retry, {"p": 2})

    r = db.replay(retry)
    ids = [s["id"] for s in r["steps"]]
    assert ids == [s1, cp, s4, cp2]          # s2/s3 were abandoned by the rollback
    assert [p["run_id"] for p in r["path"]] == [run.id, retry.id]
    assert r["path"][0]["until"] == {"checkpoint_id": cp}
    full = [s["id"] for s in db.replay(run)["steps"]]
    assert full == [s1, cp, s2, s3]

    # plain fork keeps everything the parent did before the fork
    fork = db.fork_run(retry)
    s5 = db.log_span(fork, "tool", "deploy", output="ok")
    assert [s["id"] for s in db.replay(fork)["steps"]] == [s1, cp, s4, cp2, s5]


def test_rollback_of_a_rollback(db):
    run = db.start_run("app")
    c1 = db.checkpoint(run, {"v": 1}, "one")
    db.log_span(run, "tool", "x", error="e1")
    r1 = db.rollback(run)
    assert r1.from_checkpoint_id == c1
    db.checkpoint(r1, {"v": 2}, "two")
    db.log_span(r1, "tool", "x", error="e2")
    r2 = db.rollback(r1, "one")             # label resolves anywhere in the lineage
    assert db.state(r2) == {"v": 1}
    assert db.get_checkpoint("two", run=r2)["state"] == {"v": 2}


# ---------------------------------------------------------------- CLI and MCP

def test_cli_state_commands(tmp_path, capsys):
    import json

    from rundb.cli import main

    def cli(*args):
        code = main(["--db", str(tmp_path / "cli.db"), *args])
        return code, capsys.readouterr().out.strip()

    _, run_id = cli("start", "ship")
    _, c1 = cli("checkpoint", run_id, '{"step": 1}', "--label", "start")
    cli("span", run_id, "--name", "pytest", "--error", "boom")
    _, c2 = cli("checkpoint", run_id, '{"step": 2, "x": true}', "--merge")
    assert json.loads(cli("state", run_id)[1]) == {"step": 2, "x": True}
    assert "start" in cli("checkpoints", run_id)[1]
    _, diff = cli("diff", c1, c2)
    assert "+ x = true" in diff and "~ step: 1 -> 2" in diff
    _, new_run = cli("rollback", run_id, "start")
    assert json.loads(cli("state", new_run)[1]) == {"step": 1}
    _, replay = cli("replay", new_run)
    assert "checkpoint start" in replay and "pytest" not in replay
    code, out = cli("--json", "replay", run_id)
    assert code == 0 and len(json.loads(out)["steps"]) == 3


def test_mcp_state_tools(tmp_path):
    import json

    from rundb.mcp_server import TOOLS, Server

    s = Server(connect(tmp_path / "mcp.db", fingerprint=False))

    def tool(_name, **args):
        resp = s.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                         "params": {"name": _name, "arguments": args}})["result"]
        assert not resp.get("isError"), resp
        return json.loads(resp["content"][0]["text"])

    names = {t["name"] for t in TOOLS}
    assert {"checkpoint", "get_state", "rollback", "diff_state", "replay"} <= names
    run = tool("start_run", goal="g")["id"]
    cp = tool("checkpoint", run_id=run, state={"a": 1}, label="safe")["checkpoint_id"]
    tool("checkpoint", run_id=run, state={"b": 2}, merge=True)
    tool("log_span", run_id=run, kind="tool", name="x", error="bad")
    st = tool("get_state", run_id=run)
    assert st["state"] == {"a": 1, "b": 2} and len(st["checkpoints"]) == 2
    new = tool("rollback", run_id=run, to="safe")
    assert new["from_checkpoint_id"] == cp
    assert tool("diff_state", a=run, b=new["id"])["removed"] == {"b": 2}
    assert [x["type"] for x in tool("replay", run_id=new["id"])["steps"]] == ["checkpoint"]
