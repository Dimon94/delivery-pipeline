#!/usr/bin/env python3
"""Herdr driver_run：fake dispatch.py 下验证派发执行器、静默退出码与交回。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from dispatch_check import FAKE_HERDR as DISPATCH_HERDR, GOOD_MAP, fixture_config

HERE = Path(__file__).resolve().parent
RUN = HERE / "driver_run.py"
sys.path.insert(0, str(HERE.parents[1] / "delivery-pipeline" / "scripts"))
import driver  # noqa: E402
import lane_registry  # noqa: E402

FAKE = '''import json, sys
args = sys.argv[1:]
v = lambda k: args[args.index(k) + 1]
assert "--config" not in args, f"map-local config reached dispatch: {args}"
open(v("--registry") + ".args", "w").write(json.dumps(args))
merges = f"merges: {v('--merges')}\\n" if "--merges" in args else ""
open(v("--registry"), "w").write("""<!-- wayfinder-lane-registry:v2 -->
```yaml
lane_id: %s
work_item: %s
role: %s
output_mode: %s
state: running
%s```
""" % (v("--lane"), v("--work-item"), v("--task"), v("--output-mode"), merges))
print(json.dumps({"lane_id": v("--lane"), "state": "running"}))
'''


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


FAKE_HERDR = '''#!/usr/bin/env python3
import json, os, sys
state = json.load(open(os.environ["FAKE_HERDR_STATE"]))
open(os.environ["FAKE_HERDR_STATE"] + ".log", "a").write(" ".join(sys.argv[1:]) + "\\n")
kind = sys.argv[1:3]
if kind == ["pane", "list"]:
    print(json.dumps({"result": {"panes": [{"pane_id": p} for p in state["panes"]]}}))
elif kind == ["agent", "list"]:
    print(json.dumps({"result": {"agents": [{"name": n, "pane_id": p} for p, n in state["agents"].items()]}}))
elif kind == ["pane", "close"]:
    print(json.dumps({"result": {}}))
'''


def check_closeout(root: Path):
    """lane 收口后 Driver 关掉它的 pane；pane 换了 agent 时不关。"""
    import driver_run
    bin_dir = root / "bin"
    bin_dir.mkdir()
    (bin_dir / "herdr").write_text(FAKE_HERDR)
    (bin_dir / "herdr").chmod(0o755)
    state_file = root / "herdr.json"
    os.environ["PATH"] = f"{bin_dir}:{os.environ['PATH']}"
    os.environ["FAKE_HERDR_STATE"] = str(state_file)
    driver_run.driver.exec_closeout = lambda *_: {"result": "closed"}
    row = {"lane_id": "T1", "herdr": json.dumps({"pane_id": "w:p2", "agent_name": "t1"})}
    state, action = {"lanes": {"T1": row}}, {"args": {"lane_id": "T1"}}

    def closeout(panes, agents):
        state_file.write_text(json.dumps({"panes": panes, "agents": agents}))
        log = Path(str(state_file) + ".log")
        log.unlink(missing_ok=True)
        receipt = driver_run.EXECUTORS["closeout"](root, state, action)
        return receipt, "pane close w:p2" in log.read_text()

    assert closeout(["w:p2"], {"w:p2": "t1"}) == ({"result": "closed"}, True)
    receipt, closed = closeout(["w:p2"], {"w:p2": "other"})
    assert receipt["result"] == "close_pending" and not closed, receipt
    assert closeout([], {}) == ({"result": "closed"}, False)  # 已不在：幂等


def fixture_herdr(root: Path) -> dict:
    coord = {"tabs": [{"tab_id": "w1:t1", "label": "coord", "pane_count": 1, "workspace_id": "w1"}],
             "panes": [{"pane_id": "w1:p1", "tab_id": "w1:t1", "workspace_id": "w1"}]}
    (root / "state.json").write_text(json.dumps(coord))
    (root / "calls.jsonl").write_text("")
    (root / "herdr").write_text(f"#!{sys.executable}\n" + DISPATCH_HERDR)
    (root / "watch").write_text("#!/bin/sh\nexit 0\n")
    for name in ("herdr", "watch"):
        (root / name).chmod(0o755)
    return {**os.environ, "HOME": str(root), "AGENTS_HOME": str(root / ".agents"), "TMPDIR": str(root),
            "PI_HOME": str(root / ".pi"), "CODEX_HOME": str(root / ".codex"), "CLAUDE_HOME": str(root / ".claude"),
            "PATH": f"{root}:{os.environ['PATH']}", "DP_DISPATCH": str(HERE / "dispatch.py"),
            "DP_LANE_WATCH": str(root / "watch"), "HERDR_ENV": "1", "HERDR_WORKSPACE_ID": "w1",
            "HERDR_TAB_ID": "w1:t1", "HERDR_PANE_ID": "w1:p1"}


def check_whole_change_dispatch(root: Path, integ: Path, base: dict, role: str):
    """DD-695 / DD-705：从 Driver 走真实 dispatch.py，捕获首次提示。"""
    md = root / f"map-{role}"
    md.mkdir()
    env = fixture_herdr(root)
    config, evidence = fixture_config(root)
    owner_name = "code-review" if role == "review" else "bdd"
    owner = root / ".agents" / "skills" / owner_name / "SKILL.md"
    owner.parent.mkdir(parents=True, exist_ok=True)
    owner.write_text(f"---\nname: {owner_name}\n---\n")
    if role == "review":
        document = json.loads(config.read_text())
        document["review"]["whole-change"]["spec"]["candidates"] = [
            {"agent": "pi", "model": "provider/model", "effort": "low"}]
        config.write_text(json.dumps(document))
    spec = md / "spec-readback.md"
    spec.write_text("## Solution\n\n场景说明。\n\n## Testing Decisions\n\n"
                    "- S1：运行 `python3 check.py --all`。\n"
                    "- S2：在真机上人工签核窗口截图。\n\n## Dependencies\n\n无。\n")
    testing_report = md / "testing-result.md"
    testing_report.write_text("S1 PASS\nS2 Unknown\n")
    driver.write_json(md / "driver.json", {
        **base, "dispatch": {"evidence": str(evidence)},
        "test_strategy": {"level": "focused"},
        "transport": {"herdr": {"worktrees_root": "whole-change-worktrees", "tab_prefix": "M1 整体检查"}},
    })
    map_registry = md / "registry.md"
    head = driver.run_git(str(integ), "rev-parse", "HEAD").stdout.strip()
    fixed = driver.run_git(str(integ), "rev-parse", "HEAD^").stdout.strip()
    lanes = [
        {"lane_id": "m1", "work_item": "m1", "role": "map", "state": "running", "output_mode": "none",
         "integration_worktree_path": str(integ), "integration_branch": "map",
         "base_commit": fixed, "_file": str(map_registry)},
        {"lane_id": "T1", "work_item": "T1", "role": "backend", "state": "closed", "output_mode": "commit",
         "map": "m1", "integrated_commit": head, "_file": str(md / "registry-T1.md")},
    ]
    if role == "review":
        lanes.append({"lane_id": "m1-testing", "work_item": "m1#testing", "role": "testing", "state": "closed",
                      "output_mode": "checks", "delivery": str(testing_report), "_file": None})
    driver.persist_lanes(md, lanes)
    map_registry.write_text(map_registry.read_text() + "\n## Coordinator Recovery\n" +
                            GOOD_MAP.split("## Coordinator Recovery\n", 1)[1])
    trace = root / "dispatch-result.json"
    proxy = root / "trace-dispatch.py"
    proxy.write_text(f"""import http.client, io, json, sys
from pathlib import Path
from contextlib import redirect_stdout
sys.path.insert(0, {str(HERE)!r})
import dispatch
import native_review_preflight
mc = dispatch.load_model_config()
dispatch.load_model_config = lambda: mc
mc.collect_harnesses = lambda *args: {{"pi": {{"binary": True, "route": "gateway", "models": [
    {{"native_id": "provider/model", "gateway_id": "provider/model", "efforts": ["high", "low"]}}]}}}}
class Gateway:
    def __init__(self, host, port, **kwargs):
        assert (host, port) == ("127.0.0.1", 3425), (host, port)
    def request(self, method, path):
        assert (method, path) == ("GET", "/v1/models"), (method, path)
    def getresponse(self):
        response = io.BytesIO(json.dumps({{"data": [{{"id": "provider/model", "supported_reasoning_levels": [
            {{"effort": "high"}}, {{"effort": "low"}}]}}]}}).encode())
        response.status = 200
        return response
    def close(self):
        pass
http.client.HTTPConnection = Gateway
native_review_preflight.preflight_review_candidates = lambda pools, request_id: {{"capabilities": {{
    axis: [{{"identity": item, "status": "runnable", "evidence_id": request_id}} for item in pool]
    for axis, pool in pools.items()}}}}
with Path({str(trace)!r}).open("w") as output, redirect_stdout(output):
    rc = dispatch.main()
sys.stdout.write(Path({str(trace)!r}).read_text())
raise SystemExit(rc)
""")
    env["DP_DISPATCH"] = str(proxy)
    out = subprocess.run([sys.executable, str(RUN), "run", md.name], cwd=root, capture_output=True, text=True, env=env)
    result = json.loads(out.stdout)
    dispatched = json.loads(trace.read_text()) if trace.exists() else {}
    assert (out.returncode, result["action"], dispatched.get("state")) == (0, "wait", "running"), (
        f"DD-705 {role}: Driver exit={out.returncode}, action={result['id']}; dispatch={dispatched}")
    lane = f"m1-{role}"
    row, _ = lane_registry.read(md / f"registry-{lane}.md", lane)
    assert row["state"] == "running" and Path(row["worktree"]) == integ.resolve() / "whole-change-worktrees" / lane, row
    calls = [json.loads(line) for line in (root / "calls.jsonl").read_text().splitlines()]
    assert sum(call[:2] == ["agent", "start"] for call in calls) == 1, calls
    packet = md / "packets" / f"{lane}.md"
    assert [c[3] for c in calls if c[:2] == ["agent", "prompt"]] == [f"完整读取 {packet} 并严格按其中全部指令执行。"]
    task = packet.read_text()
    expected = [f"Owner：{owner_name}; {owner.resolve()};", f"{fixed}..{head}", "只读", "验收：",
                "T1", "python3 check.py --ticket", "Testing Decisions", "python3 check.py --all",
                "S2：在真机上人工签核窗口截图", "真机/人工项逐项记 Unknown", "不计为自动检查失败", str(spec)]
    if role == "review":
        assert [item["lane_id"] for item in row["review_plan"]["implementations"]] == ["T1"], row
        context = row["review_plan"]["round_context"]
        assert (context["base"], context["head"]) == (fixed, head), row
        request_id = row["review_plan"]["request_id"]
        probe_path = md / "evidence" / f"probe-{request_id}.json"
        probe = json.loads(probe_path.read_text())
        assert probe["request_id"] == request_id and probe["sources"]["pi"]["status"] == "ok", probe
        assert row["review_plan"]["axes"]["spec"]["probe_evidence_id"] == request_id, row
        expected.extend([str(testing_report), str(probe_path), "Standards", "Spec", "review_execution.py"])
    missing = [item for item in expected if item not in task]
    assert not missing and not any(f"{key}：Unknown" in task for key in ("范围", "验收", "输入")), (
        f"DD-705 {role}: packet 缺 {missing}\n{task}")
    print(f"DD-705 {role}: 首条提示带完整任务包，Herdr agent start=1")


def check_review_fix_dispatch(root: Path, integ: Path, base: dict, integrated: bool):
    """DD-705：整体审查的 FIX 终态由公开 watcher 入口派给一个修复 lane。"""
    md = root / ("map-review-fix" if integrated else "map-review-fix-blocked")
    md.mkdir()
    env = fixture_herdr(root)
    _, evidence = fixture_config(root)
    # #113 的 map 仍指向带 envelope 的 Setup probe。
    evidence.write_text(json.dumps({"request_id": "review-fixture", "capabilities": json.loads(evidence.read_text())}))
    owner = root / ".agents" / "skills" / "implement" / "SKILL.md"
    owner.parent.mkdir(parents=True, exist_ok=True)
    owner.write_text("---\nname: implement\n---\n")
    head = driver.run_git(str(integ), "rev-parse", "HEAD").stdout.strip()
    fixed = driver.run_git(str(integ), "rev-parse", "HEAD^").stdout.strip()
    verdict = md / "verdict.md"
    verdict.write_text("FIX\n\nP1 S1: python3 check.py --repro\n")
    spec = md / "spec-readback.md"
    spec.write_text("## Testing Decisions\n\n- S1: python3 check.py --all\n")
    ledger = md / "review-budget" / "m1-review.json"
    ledger.parent.mkdir()
    ledger.write_text(json.dumps({"rounds": [{"round": 1, "outcome": "FIX"}]}))
    driver.write_json(md / "driver.json", {
        **base, "dispatch": {"evidence": str(evidence)}, "test_strategy": {"level": "focused"},
        "transport": {"herdr": {"worktrees_root": "review-fix-worktrees", "tab_prefix": "M1 整体检查"}},
    })
    registry = md / "registry.md"
    driver.persist_lanes(md, [
        {"lane_id": "m1", "work_item": "m1", "role": "map", "state": "running", "output_mode": "none",
         "integration_worktree_path": str(integ), "integration_branch": "map", "base_commit": fixed,
         "_file": str(registry)},
        {"lane_id": "T1", "work_item": "T1", "role": "backend", "state": "closed", "output_mode": "commit",
         "map": "m1", "integrated_commit": head, "_file": str(md / "registry-T1.md")},
        {"lane_id": "m1-testing", "work_item": "m1#testing", "role": "testing", "state": "closed",
         "output_mode": "checks", "_file": None},
        {"lane_id": "m1-review", "work_item": "m1#review", "role": "review", "output_mode": "verdict",
         "base_commit": head, "state": "running", "_file": str(md / "registry-m1-review.md")},
    ])
    registry.write_text(registry.read_text() + "\n## Coordinator Recovery\n" +
                        GOOD_MAP.split("## Coordinator Recovery\n", 1)[1])

    def watch(*args):
        out = subprocess.run([sys.executable, str(RUN), *args], cwd=root, capture_output=True, text=True, env=env)
        return out.returncode, json.loads(out.stdout)

    lane = "m1-review-fix-1"
    signal = f"LANE_DONE m1-review {verdict}"
    code, action = watch("watch", md.name, signal)
    assert (code, action["action"]) == (0, "wait"), ("FIX 须自动派修复 lane", code, action)
    rows = driver.closeout.latest_rows(md)
    assert rows["m1-review"]["fix_lane"] == lane and rows["m1-review"]["verdict"] == "FIX", rows["m1-review"]
    fix = rows[lane]
    assert (fix["state"], fix["role"], fix["output_mode"], fix["base_commit"]) == ("running", "backend", "integration", head), fix
    packet = md / "packets" / f"{lane}.md"
    for expected in (f"Owner：implement; {owner.resolve()};", str(verdict), str(ledger), str(spec), head,
                     "P0/P1", "先红后绿", "python3 check.py --ticket", "python3 check.py --all", "完整测试"):
        assert expected in packet.read_text(), (expected, packet.read_text())
    assert watch("watch", md.name, signal)[0] == 0
    calls = [json.loads(line) for line in (root / "calls.jsonl").read_text().splitlines()]
    assert sum(call[:2] == ["agent", "start"] for call in calls) == 1, calls
    assert [c[3] for c in calls if c[:2] == ["agent", "prompt"]] == [f"完整读取 {packet} 并严格按其中全部指令执行。"]

    worktree = Path(fix["worktree"])
    (worktree / "repair.txt").write_text(md.name + "\n")
    git(worktree, "add", "repair.txt")
    git(worktree, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "fix")
    repaired = driver.run_git(str(worktree), "rev-parse", "HEAD").stdout.strip()
    budget = ledger.read_bytes()
    if integrated:
        git(integ, "merge", "--ff-only", repaired)
        report = md / "evidence" / f"{lane}-checks.md"
        report.parent.mkdir()
        report.write_text(f"S1 红转绿，完整检查退出 0，集成 HEAD {repaired}\n")
    code, action = watch("watch", md.name, f"LANE_DONE {lane} {repaired}")
    assert code == 10, action
    rows = driver.closeout.latest_rows(md)
    assert ledger.read_bytes() == budget and rows["m1-review"]["verdict"] == "FIX"
    if integrated:
        assert action["args"]["kind"] == "merge-review", action
        assert rows[lane]["state"] == "closed" and rows[lane]["integrated_commit"] == repaired and not worktree.exists()
    else:
        assert action["id"] == f"halt:review_exhausted:{lane}" and rows[lane]["state"] == "blocked", (action, rows[lane])
    print(f"DD-705 review FIX：只派一次，终态进入 {action['args']['kind']}")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        integ = root / "integ"
        integ.mkdir()
        git(integ, "init", "-q", "-b", "map")
        git(integ, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "base")
        md = root / "map"
        md.mkdir()
        plan = {"tickets": [{"id": "T1", "wave": 1, "task": "backend", "deps": [],
                             "owner": {"name": "implement", "path": "/abs/SKILL.md", "label": "implement"}}]}
        sha = driver.plan_sha(plan)
        contract = {"ticket": "T1", "slice_id": "all", "writable": ["a.txt"], "read_first": ["README.md"],
                    "check": ["true"], "expected": "退出 0"}
        base = {"version": 1, "map": "m1", "gates": {"discovery": 1, "spec": 1, "tickets": 1}, "plan": plan,
                "plan_check": "pass", "grant": {"plan_sha": sha}, "published": "p"}
        driver.write_json(md / "driver.json", base)
        driver.persist_lanes(md, [{"lane_id": "m1", "work_item": "m1", "role": "map", "output_mode": "none",
                                   "state": "running", "integration_worktree_path": str(integ),
                                   "integration_branch": "map", "_file": str(md / "registry.md")}])
        # 没有派发合同：先要合同，不派发（ADR-0028）
        out = subprocess.run([sys.executable, str(RUN), "run", str(md)], capture_output=True, text=True)
        assert out.returncode == 10 and json.loads(out.stdout)["id"] == "contract:T1", (out.returncode, out.stdout, out.stderr)
        base["contracts"] = {"T1": contract}
        driver.write_json(md / "driver.json", base)
        fake = root / "dispatch.py"
        fake.write_text(FAKE)
        env = {**os.environ, "DP_DISPATCH": str(fake)}
        # 缺 dispatch / transport.herdr：交回 coordinator，退出 10
        out = subprocess.run([sys.executable, str(RUN), "run", str(md)], capture_output=True, text=True, env=env)
        action = json.loads(out.stdout)
        assert out.returncode == 10 and action["id"] == "dispatch:T1", (out.returncode, out.stdout, out.stderr)
        # transport 没给这张票的中文短名：不拿 lane 编号凑名字，交回 coordinator。
        dispatch_cfg = {"config": "/map-local.json", "evidence": "/e.json"}
        herdr_cfg = {"worktrees_root": str(root / "wt"), "tab_prefix": "M1 实施"}
        driver.write_json(md / "driver.json", {**base, "dispatch": dispatch_cfg, "transport": {"herdr": herdr_cfg}})
        out = subprocess.run([sys.executable, str(RUN), "run", str(md)], capture_output=True, text=True, env=env)
        assert out.returncode == 10 and json.loads(out.stdout)["id"] == "dispatch:T1", (out.returncode, out.stdout, out.stderr)
        assert not (md / "registry-T1.md.args").exists(), "dispatch ran without a 中文短名"
        # 旧 map 带自选配置路径时，程序只传 evidence，结果 wait；pane 标题取 transport.herdr.labels。
        herdr_cfg["labels"] = {"T1": "上传接口"}
        driver.write_json(md / "driver.json", {**base, "dispatch": dispatch_cfg, "transport": {"herdr": herdr_cfg}})
        out = subprocess.run([sys.executable, str(RUN), "run", str(md)], capture_output=True, text=True, env=env)
        assert out.returncode == 0 and json.loads(out.stdout)["action"] == "wait", (out.returncode, out.stdout, out.stderr)
        sent = json.loads((md / "registry-T1.md.args").read_text())
        assert sent[sent.index("--title") + 1] == "上传接口" and sent[sent.index("--tab-prefix") + 1] == "M1 实施", sent
        packet = (md / "packets" / "T1.md").read_text()
        assert "Owner：implement; /abs/SKILL.md; implement" in packet and "HERDR_ROLE_DISPATCH_PACKET.md" in packet, packet
        assert "范围：只改 a.txt" in packet and "输入：先读 README.md" in packet, packet  # packet 由合同生成
        assert (root / "wt" / "T1").is_dir()
        # watch：终态行交回后 Driver 自己 fan_in（fake commit 非法 → 合同无法核对 → blocked → 验收诊断，需唤醒）
        out = subprocess.run([sys.executable, str(RUN), "watch", str(md), "LANE_DONE T1 deadbeef"],
                             capture_output=True, text=True, env={**env, "DP_DISPATCH": "/nonexistent"})
        action = json.loads(out.stdout)
        assert out.returncode == 10 and action["id"] == "judge:diagnose:T1:1", (out.returncode, out.stdout, out.stderr)
        # DD-692：integration_conflict 派发 merger 时透传 --merges，单次派发后转入 wait，不重复派发。
        md2 = root / "map-merger"
        md2.mkdir()
        driver.write_json(md2 / "driver.json", {**base, "dispatch": dispatch_cfg, "transport": {"herdr": herdr_cfg}})
        driver.persist_lanes(md2, [
            {"lane_id": "m1", "work_item": "m1", "role": "map", "output_mode": "none", "state": "running",
             "integration_worktree_path": str(integ), "integration_branch": "map", "_file": str(md2 / "registry.md")},
            {"lane_id": "T1", "work_item": "T1", "role": "backend", "output_mode": "commit",
             "state": "integration_conflict", "_file": str(md2 / "registry-T1.md")},
        ])
        out = subprocess.run([sys.executable, str(RUN), "run", str(md2)], capture_output=True, text=True, env=env)
        assert out.returncode == 0 and json.loads(out.stdout)["action"] == "wait", (out.returncode, out.stdout, out.stderr)
        msent = json.loads((md2 / "registry-T1-merger.md.args").read_text())
        assert "--merges" in msent and msent[msent.index("--merges") + 1] == "T1", msent
        git(integ, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "integrated")
        whole_change = {**base, "contracts": {"T1": {**contract, "check": ["python3", "check.py", "--ticket"]}}}
        for role in (sys.argv[1:] or ("testing", "review", "review-fix", "review-fix-blocked")):
            if role in ("review-fix", "review-fix-blocked"):
                check_review_fix_dispatch(root, integ, whole_change, integrated=role == "review-fix")
            else:
                check_whole_change_dispatch(root, integ, whole_change, role)
        check_closeout(root)
    print("driver_run check: pass")


if __name__ == "__main__":
    main()
