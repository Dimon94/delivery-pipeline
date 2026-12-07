#!/usr/bin/env python3
"""规划 lane：假 orca 下验证 discovery frontier、owner 回执与 Epic map coordinator。

独立预期：
- 地图子票只在 blockedBy 全部关闭后派发；HITL 子票（grilling/prototype）用 design 任务类型的模型。
- 子票完成以 Linear 读回为准：worker 报 CHILD_DONE 而票未关闭 → rejected，交回 coordinator。
- 子票全部关闭 → discovery gate 记为地图 URL，Driver 进入 to-spec，由 owner worker 执行。
- owner 的 OWNER_DONE 回执经 driver.record 写入；外来 Dispatch 的回执不算。
- Epic：被阻塞的 MMF 等前序 map 的 MAP_DONE 后才开 map coordinator。
"""
import json
from pathlib import Path
import sys
import tempfile

import driver_run_check as base
from driver_run_check import calls, run

driver, model_config = base.driver, base.model_config
URL = "https://linear.app/x/issue/"


def issue(ident, state="unstarted", label=None):
    labels = [{"name": f"wayfinder:{label}"}] if label else []
    return {"identifier": ident, "url": URL + ident, "state": {"type": state}, "labels": labels}


def linear(states: dict) -> dict:
    kids = [issue("C1", states.get("C1", "unstarted"), "research"),
            issue("C2", states.get("C2", "unstarted"), "grilling"), issue("C3", "completed", "task")]
    nodes = {"DD-1": {"issue": issue("DD-1", "started"), "children": kids}}
    for kid in kids:
        nodes[kid["identifier"]] = {"issue": kid, "relations": []}
    nodes["C2"]["relations"] = [{"relationship": "blockedBy", "relatedIssue": {"identifier": "C1"}}]
    return nodes


def flags(call) -> dict:
    return {call[i]: call[i + 1] for i in range(len(call) - 1) if call[i].startswith("--")}


def starts(state_file):
    return [flags(c) for c in calls(state_file) if c[1] == "worker-start"]


def fixture():
    """design 与 planning 用不同模型，HITL 选错任务类型时 --model 对不上。"""
    doc = model_config.valid_fixture()
    doc["work"]["design"] = {**doc["work"]["design"], "agent": "claude", "model": "provider/design"}
    return doc


def frozen(task):
    plan = model_config.resolve_plan(fixture(), task, output_mode="artifact")
    return model_config.freeze_overlay(plan)


def done(dispatch, body):
    return {"type": "worker_done", "payload": {"dispatchId": dispatch}, "body": body}


def setup(root: Path):
    _, md, state_file, env = base.setup(root)
    driver.write_json(md / "driver.json", {"version": 1, "map": "DD-1", "gates": {}})
    (root / ".config/delivery-pipeline/model-roles.json").write_text(json.dumps(fixture()))
    env["ORCA_TERMINAL_HANDLE"] = "term_coord"
    return md, state_file, env


def check_discovery(root: Path):
    md, state_file, env = setup(root)
    state_file.write_text(json.dumps({"linear": linear({})}))
    code, action, err = run(md, env)
    assert (code, action.get("id")) == (0, "owner:discovery"), (code, action, err)
    first = starts(state_file)
    assert len(first) == 1 and first[0]["--task-title"] == "child C1", first  # C2 被 C1 阻塞，C3 已关闭
    want = frozen("planning")  # fixture 没有 research 任务类型 → planning
    assert (first[0]["--agent"], first[0]["--model"], first[0]["--worktree"]) == (want["agent"], want["model"], "current")
    assert "§Wayfinder 子票" in Path(first[0]["--spec-file"]).read_text()

    # worker 报完成但 Linear 未关闭：rejected，交回 coordinator。
    state_file.write_text(json.dumps({"linear": linear({}), "messages": [done("ctx_1", "CHILD_DONE C1")]}))
    code, action, err = run(md, env, "wake")
    assert code == 10 and "C1" in " ".join(action.get("planning_blocked", [])), (code, action, err)

    # Linear 读回已关闭：解除 rejected，派发已解锁的 HITL 子票 C2（design 模型）。
    state_file.write_text(json.dumps({"linear": linear({"C1": "completed"})}))
    code, action, err = run(md, env)
    second = starts(state_file)[-1]
    assert code == 0 and second["--task-title"] == "child C2", (code, action, second)
    assert second["--agent"] == frozen("design")["agent"] and second["--model"] == frozen("design")["model"]

    # 全部关闭：discovery 记为地图 URL，Driver 进入 to-spec，派 owner worker。
    state_file.write_text(json.dumps({"linear": linear({"C1": "completed", "C2": "completed"})}))
    code, action, err = run(md, env)
    gates = json.loads((md / "driver.json").read_text())["gates"]
    assert gates["discovery"] == URL + "DD-1" and action.get("id") == "owner:spec" and code == 0, (gates, action, err)
    assert starts(state_file)[-1]["--task-title"] == "owner owner:spec"
    return md, state_file, env


def check_owner(md: Path, state_file: Path, env: dict):
    owner = "ctx_3"
    receipt = 'OWNER_DONE {"artifact": "spec-url", "next": "to-tickets"}'
    state_file.write_text(json.dumps({"messages": [done("ctx_9", receipt)]}))
    code, action, err = run(md, env, "wake")
    assert "spec" not in json.loads((md / "driver.json").read_text())["gates"], (action, err)  # 外来 Dispatch
    state_file.write_text(json.dumps({"messages": [done(owner, "规格写好了。\n" + receipt)]}))
    code, action, err = run(md, env, "wake")
    gates = json.loads((md / "driver.json").read_text())["gates"]
    assert gates["spec"] == "spec-url" and action.get("id") == "owner:tickets" and code == 0, (gates, action, err)
    assert ["orchestration", "worker-release", "--dispatch", owner] in calls(state_file)


def check_epic(root: Path):
    ed = root / "epic"
    ed.mkdir()
    (root / "env").mkdir()
    _, _, state_file, env = base.setup(root / "env")
    env["ORCA_TERMINAL_HANDLE"] = "term_coord"
    state_file.write_text(json.dumps({}))
    (ed / "epic.json").write_text(json.dumps({"epic": "E-1", "candidates": [
        {"mmf": "A"}, {"mmf": "B", "blocked_by": ["A"]}]}))
    code, action, err = run(ed, env)
    assert (code, action.get("action")) == (0, "wait") and [s["--task-title"] for s in starts(state_file)] == ["map open_map:A"], (code, action, err)
    state_file.write_text(json.dumps({"messages": [done("ctx_1", "MAP_DONE A")]}))
    code, action, err = run(ed, env, "wake")
    assert code == 0 and starts(state_file)[-1]["--task-title"] == "map open_map:B", (code, action, err)
    assert f"map 目录：{ed.resolve() / 'maps' / 'B'}" in Path(starts(state_file)[-1]["--spec-file"]).read_text()
    state_file.write_text(json.dumps({"messages": [done("ctx_2", "MAP_DONE B")]}))
    code, action, err = run(ed, env, "wake")
    assert action.get("action") == "done", (code, action, err)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        check_owner(*check_discovery(Path(tmp)))
    with tempfile.TemporaryDirectory() as tmp:
        check_epic(Path(tmp))
    print("orca planning check: pass")


if __name__ == "__main__":
    sys.exit(main())
