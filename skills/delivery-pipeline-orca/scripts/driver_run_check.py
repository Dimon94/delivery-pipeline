#!/usr/bin/env python3
"""Orca driver_run：假 orca 可执行文件下验证 dispatch / wake / closeout 三个执行器。

独立预期来自 Orca 1.4.294 实测（2026-12-07 冒烟）：worker-start 回执带 dispatchId；
worker_done 消息的 payload.dispatchId 指向派发它的 Dispatch，正文携带 LANE_DONE 行。
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
RUN = HERE / "driver_run.py"
sys.path.insert(0, str(HERE.parents[1] / "delivery-pipeline" / "scripts"))
sys.path.insert(0, str(HERE.parents[1] / "delivery-pipeline-setup" / "scripts"))
import driver  # noqa: E402
import lane_registry  # noqa: E402
import model_config  # noqa: E402

FAKE_ORCA = '''#!/usr/bin/env python3
import json, os, sys
state = json.load(open(os.environ["FAKE_ORCA_STATE"]))
args = [a for a in sys.argv[1:] if a != "--json"]
open(os.environ["FAKE_ORCA_STATE"] + ".log", "a").write(json.dumps(args) + "\\n")
verb = args[1]
fail = state.get("fail", {}).get(verb)
if fail:
    print(json.dumps({"ok": False, "error": {"code": fail, "message": fail}}))
    raise SystemExit(1)
if verb == "show":
    print(json.dumps({"ok": False, "error": {"code": "selector_not_found", "message": "selector_not_found"}}))
    raise SystemExit(1)
if verb == "create":
    import subprocess
    get = lambda k: args[args.index(k) + 1]
    path = os.path.join(os.path.dirname(os.environ["FAKE_ORCA_STATE"]), "orca-workspaces", get("--name"))
    subprocess.run(["git", "-C", get("--repo")[5:], "worktree", "add", "-q", "-b", get("--branch"), path,
                    get("--base-branch")], check=True)
    print(json.dumps({"ok": True, "result": {"worktree": {"path": path}}}))
    raise SystemExit(0)
if verb == "issue":
    node = dict(state["linear"][args[2]])
    node.setdefault("relations", [])
    print(json.dumps({"ok": True, "result": node}))
    raise SystemExit(0)
log = open(os.environ["FAKE_ORCA_STATE"] + ".log").read()
n = log.count('"worker-start"')
result = {"worker-start": {"dispatchId": f"ctx_{n}", "runId": f"run_{n}", "state": "ready"},
          "check": {"messages": state.get("messages", [])},
          "worker-release": {"released": True}}[verb]
print(json.dumps({"ok": True, "result": result}))
'''


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def calls(state_file: Path) -> list[list[str]]:
    log = Path(str(state_file) + ".log")
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def setup(root: Path):
    integ = root / "integ"
    integ.mkdir()
    git(integ, "init", "-q", "-b", "map")
    git(integ, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "base")
    config = root / ".config/delivery-pipeline/model-roles.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps(model_config.valid_fixture()))
    fake = root / "orca"
    fake.write_text(f"#!{sys.executable}\n" + FAKE_ORCA)
    fake.chmod(0o755)
    md = root / "map"
    md.mkdir()
    plan = {"tickets": [{"id": "T1", "wave": 1, "task": "backend", "deps": [],
                         "owner": {"name": "implement", "path": "/abs/SKILL.md", "label": "implement"}}]}
    contract = {"ticket": "T1", "slice_id": "all", "writable": ["a.txt"], "read_first": ["README.md"],
                "check": ["true"], "expected": "退出 0"}
    driver.write_json(md / "driver.json", {
        "version": 1, "map": "m1", "gates": {"discovery": 1, "spec": 1, "tickets": 1}, "plan": plan,
        "plan_check": "pass", "grant": {"plan_sha": driver.plan_sha(plan)}, "published": "p",
        "contracts": {"T1": contract}})
    driver.persist_lanes(md, [{"lane_id": "m1", "work_item": "m1", "role": "map", "output_mode": "none",
                               "state": "running", "integration_worktree_path": str(integ),
                               "integration_branch": "map", "_file": str(md / "registry.md")}])
    state_file = root / "orca.json"
    env = {**os.environ, "HOME": str(root), "ORCA_CLI_COMMAND": str(fake), "FAKE_ORCA_STATE": str(state_file)}
    env.pop("ORCA_TERMINAL_HANDLE", None)
    return integ, md, state_file, env


def run(md: Path, env: dict, verb="run"):
    out = subprocess.run([sys.executable, str(RUN), verb, str(md)], capture_output=True, text=True, env=env)
    return out.returncode, json.loads(out.stdout or "{}"), out.stderr


def check_dispatch(root: Path):
    integ, md, state_file, env = setup(root)
    state_file.write_text(json.dumps({}))
    # 不在 Orca 终端内：不派发，交回 coordinator。
    code, action, err = run(md, env)
    assert (code, action.get("id")) == (10, "dispatch:T1"), (code, action, err)
    assert not calls(state_file), "dispatch ran without a coordinator terminal"
    # worker-start 失败：registry 写 setup_blocked 并交回。
    env["ORCA_TERMINAL_HANDLE"] = "term_coord"
    state_file.write_text(json.dumps({"fail": {"worker-start": "agent_unavailable"}}))
    code, action, err = run(md, env)
    row, _ = lane_registry.read(md / "registry-T1.md", "T1")
    assert code == 10 and row["state"] == "setup_blocked" and "agent_unavailable" in row["startup_gap"], (code, row)
    return integ, md, state_file, env


def check_dispatch_success(root: Path):
    integ, md, state_file, env = setup(root)
    env["ORCA_TERMINAL_HANDLE"] = "term_coord"
    state_file.write_text(json.dumps({}))
    code, action, err = run(md, env)
    assert (code, action.get("action")) == (0, "wait"), (code, action, err)
    row, _ = lane_registry.read(md / "registry-T1.md", "T1")
    tree = root / "orca-workspaces" / "T1"
    assert row["state"] == "running" and row["orca"]["dispatch_id"] == "ctx_1" and Path(row["worktree"]) == tree, row
    start = next(c for c in calls(state_file) if c[1] == "worker-start")
    flag = lambda k: start[start.index(k) + 1]  # noqa: E731
    assert (flag("--from"), flag("--worktree")) == ("term_coord", f"path:{tree}"), start
    assert (flag("--agent"), flag("--model"), flag("--effort")) == (row["agent"], row["model"], row["effort"]), start
    packet = Path(flag("--spec-file")).read_text()
    assert "ORCA_ROLE_DISPATCH_PACKET.md" in packet and "范围：只改 a.txt" in packet, packet
    create = next(c for c in calls(state_file) if c[1] == "create")
    assert create[create.index("--branch") + 1] == "map--T1" and create[create.index("--repo") + 1] == f"path:{integ}", create
    assert tree.is_dir() and driver.run_git(str(tree), "branch", "--show-current").stdout.strip() == "map--T1"
    return md, state_file, env


def check_wake(md: Path, state_file: Path, env: dict):
    """只交回本 map 自己 Dispatch 的 LANE_DONE 行；外来 Dispatch 的行不算。"""
    foreign = {"type": "worker_done", "payload": {"dispatchId": "ctx_other"}, "body": "LANE_DONE T1 cafebabe"}
    own = {"type": "worker_done", "payload": {"dispatchId": "ctx_1"}, "body": "做完了。\nLANE_DONE T1 deadbeef"}
    state_file.write_text(json.dumps({"messages": [foreign]}))
    code, action, err = run(md, env, "wake")
    row, _ = lane_registry.read(md / "registry-T1.md", "T1")
    assert code == 0 and row["state"] == "running", (code, action, row, err)
    state_file.write_text(json.dumps({"messages": [foreign, own]}))
    code, action, err = run(md, env, "wake")
    # fake commit 非法 → 合同无法核对 → blocked → 验收诊断，需要 coordinator。
    assert (code, action.get("id")) == (10, "judge:diagnose:T1:1"), (code, action, err)
    checks = [c for c in calls(state_file) if c[1] == "check"]
    assert checks[-2][-1] == "--all" and "--all" not in checks[-1], checks  # 先只读交回，再消费


def check_closeout(root: Path):
    sys.path.insert(0, str(HERE))
    import driver_run
    fake = root / "orca"
    state_file = root / "orca.json"
    os.environ.update(ORCA_CLI_COMMAND=str(fake), FAKE_ORCA_STATE=str(state_file))
    driver_run.driver.exec_closeout = lambda *_: {"result": "closed"}
    state = {"lanes": {"T1": {"lane_id": "T1", "orca": {"dispatch_id": "ctx_1"}}, "H": {"lane_id": "H"}}}

    def closeout(lane, fail=None):
        state_file.write_text(json.dumps({"fail": {"worker-release": fail} if fail else {}}))
        Path(str(state_file) + ".log").unlink(missing_ok=True)
        return driver_run.EXECUTORS["closeout"](root, state, {"args": {"lane_id": lane}})

    assert closeout("T1") == {"result": "closed"}
    assert calls(state_file) == [["orchestration", "worker-release", "--dispatch", "ctx_1"]]
    assert closeout("T1", "release_unknown")["result"] == "close_pending"
    assert closeout("H") == {"result": "closed"} and not calls(state_file)  # 未经 Orca 派发：无 worker


def main():
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "a").mkdir()
        check_dispatch(Path(tmp) / "a")
    with tempfile.TemporaryDirectory() as tmp:
        md, state_file, env = check_dispatch_success(Path(tmp))
        check_wake(md, state_file, env)
        check_closeout(Path(tmp))
    print("orca driver_run check: pass")


if __name__ == "__main__":
    main()
