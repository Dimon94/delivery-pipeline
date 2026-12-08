#!/usr/bin/env python3
"""用 fake Herdr 复跑 dispatch.py：落位、启动、投递、watcher、registry 状态与失败收口。"""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "dispatch.py"

FAKE_HERDR = r'''import json, sys
from pathlib import Path
root = Path(__file__).parent
state = json.loads((root / "state.json").read_text())
args = sys.argv[1:]
with (root / "calls.jsonl").open("a") as s:
    s.write(json.dumps(args) + "\n")
def out(v): print(json.dumps({"result": v}))
def save(): (root / "state.json").write_text(json.dumps(state))
W = "w1"
if args[:2] == ["pane", "current"]:
    out({"pane": {"workspace_id": W, "tab_id": "w1:t1", "pane_id": "w1:p1"}})
elif args[:2] == ["tab", "list"]:
    out({"tabs": state["tabs"]})
elif args[:2] == ["pane", "list"]:
    out({"panes": state["panes"]})
elif args[:2] == ["pane", "split"]:
    anchor = next(p for p in state["panes"] if p["pane_id"] == args[3])
    pid = "w1:p%d" % (len(state["panes"]) + 1)
    state["panes"].append({"pane_id": pid, "tab_id": anchor["tab_id"], "workspace_id": W})
    for t in state["tabs"]:
        if t["tab_id"] == anchor["tab_id"]:
            t["pane_count"] += 1
    save(); out({"pane": {"pane_id": pid}})
elif args[:2] == ["tab", "create"]:
    tid = "w1:t%d" % (len(state["tabs"]) + 1)
    pid = "w1:p%d" % (len(state["panes"]) + 1)
    state["tabs"].append({"tab_id": tid, "label": args[args.index("--label") + 1], "pane_count": 1, "workspace_id": W})
    state["panes"].append({"pane_id": pid, "tab_id": tid, "workspace_id": W})
    save(); out({"tab": {"tab_id": tid}, "root_pane": {"pane_id": pid}})
elif args[:2] == ["pane", "get"]:
    out({"pane": next(p for p in state["panes"] if p["pane_id"] == args[2])})
elif args[:2] == ["pane", "read"]:
    assert args[2:] == ["w1:p2", "--source", "visible"], args
    if state.get("startup_prompt"):
        print("› Ask anything\nHooks need review\n1 hook is new or changed.\n  enter confirm · esc skip")
    else:
        print("» Ask anything\n  100% context left")
elif args[:2] == ["pane", "send-keys"]:
    assert args[2:] == ["w1:p2", "esc"], args
    state["startup_prompt"] = False
    save(); out({})
elif args[:2] == ["agent", "prompt"] and "accept_on" in state:
    state["attempts"] = state.get("attempts", 0) + 1
    if not state.get("startup_prompt") and state["attempts"] == state["accept_on"]:
        state["received"] = args[3]
    save(); out({})
elif args[:2] == ["agent", "get"]:
    out({"agent": {"name": args[2], "pane_id": "w1:p2", "agent": "codex", "agent_status": "idle"}})
elif args[:2] == ["agent", "start"] and state.get("native_blocked"):
    print('{"error":{"code":"agent_not_ready"}}', file=sys.stderr)
    raise SystemExit(1)
elif args[:2] == ["agent", "wait"]:
    if "accept_on" in state:
        assert args[3:] == ["--until", "working", "--timeout", "20000"], args
    working = bool(state.get("received")) if "accept_on" in state else state.get("working", True)
    if not working:
        print('{"error":{"code":"timeout"}}', file=sys.stderr)
    raise SystemExit(0 if working else 1)
elif args[:2] in (["agent", "start"], ["agent", "prompt"], ["pane", "rename"], ["pane", "close"], ["workspace", "rename"]):
    out({})
else:
    raise SystemExit(2)
'''


def fixture_config(root: Path) -> tuple[Path, Path]:
    spec = importlib.util.spec_from_file_location(
        "model_config", HERE.parents[1] / "delivery-pipeline-setup" / "scripts" / "model_config.py")
    mc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mc)
    config = root / ".config/delivery-pipeline/model-roles.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps(mc.valid_fixture()))
    evidence = root / "evidence.json"
    evidence.write_text(json.dumps({"pi": {"binary": True, "models": {"provider/model": ["high", "low"]}}}))
    return config, evidence


GOOD_MAP = ("<!-- wayfinder-lane-registry:v2 -->\n```yaml\nlane_id: map-demo\nrole: map\n```\n\n"
            "## Coordinator Recovery\n\nMap/Spec：x\nRegistry：x\nGate/状态：x\n现场：x\n证据：x\n"
            "下一步：fan-in；合同入口: a.md§B\n")


TAB = "#1 实施"


def run(root: Path, lane: str, state: dict, *, env_extra=None, packet="packet", map_text=GOOD_MAP,
        extra=(), config_document=None, probe_evidence=None, task="backend", output_mode="commit"):
    (root / "state.json").write_text(json.dumps(state))
    (root / "calls.jsonl").write_text("")
    config, evidence = fixture_config(root)
    if config_document is not None:
        config.write_text(json.dumps(config_document))
    if probe_evidence is not None:
        evidence.write_text(json.dumps(probe_evidence))
    (root / "packet.md").write_text(packet)
    registry = root / f"registry-{lane}.md"
    map_registry = root / "registry-map-demo.md"
    map_registry.write_text(map_text)
    env = {**os.environ, "HOME": str(root), "TMPDIR": str(root), "PATH": f"{root}:{os.environ['PATH']}", "HERDR_ENV": "1",
           "HERDR_WORKSPACE_ID": "w1", "HERDR_TAB_ID": "w1:t1", "HERDR_PANE_ID": "w1:p1",
           "DP_LANE_WATCH": str(root / "watch"), **(env_extra or {})}
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--evidence", str(evidence),
         "--task", task, "--output-mode", output_mode, "--lane", lane, "--work-item", "https://x/1",
         "--title", "#1 演示", "--tab-prefix", TAB, "--worktree", str(root), "--branch", "b", "--base", "abc",
         "--packet", str(root / "packet.md"), "--registry", str(registry),
         "--map-registry", str(map_registry), *extra],
        env=env, capture_output=True, text=True)
    calls = [json.loads(line) for line in (root / "calls.jsonl").read_text().splitlines()]
    return result, registry, calls


def main() -> int:
    failures = []
    base = {"tabs": [{"tab_id": "w1:t1", "label": "coord", "pane_count": 1, "workspace_id": "w1"}],
            "panes": [{"pane_id": "w1:p1", "tab_id": "w1:t1", "workspace_id": "w1"}]}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "herdr").write_text(f"#!{sys.executable}\n" + FAKE_HERDR)
        (root / "watch").write_text(
            f"#!/bin/sh\nprintf '%s\\n' \"$*\" > \"{root}/watch.args.tmp\" && mv \"{root}/watch.args.tmp\" \"{root}/watch.args\"\n"
        )
        for name in ("herdr", "watch"):
            (root / name).chmod(0o755)

        # 1. 无 worker tab → 新开 X tab；registry running；watcher 拿到 pane 坐标；stdout 单行 JSON。
        result, registry, calls = run(root, "lane-a", json.loads(json.dumps(base)))
        lines = result.stdout.strip().splitlines()
        out = json.loads(lines[-1]) if lines else {}
        if result.returncode != 0 or len(lines) != 1 or out.get("state") != "running":
            failures.append(f"happy path failed: {result.stdout} {result.stderr}")
        text = registry.read_text() if registry.exists() else ""
        sys.path.insert(0,str(HERE.parents[1]/"delivery-pipeline/scripts"))
        import lane_registry
        actual,_ = lane_registry.read(registry,"lane-a")
        if actual.get("state") != "running" or actual.get("herdr",{}).get("pane_id") != "w1:p2" or actual.get("agent") != "pi":
            failures.append("registry missing running state, herdr overlay or frozen plan")
        rev = subprocess.run(["git", "-C", str(HERE), "rev-parse", "HEAD"], capture_output=True,
                             text=True).stdout.strip() or "Unknown"  # 无 .git（如 pre-commit 导出树）
        if f"contract_rev: {rev}" not in text:
            failures.append("registry missing contract_rev = skill repo HEAD at dispatch")
        if "map: map-demo" not in text:
            failures.append("registry missing map = map registry lane_id")
        if not any(c[:2] == ["tab", "create"] and TAB in c for c in calls):
            failures.append("first lane did not open worker tab #1 实施")
        start = next((c for c in calls if c[:2] == ["agent", "start"]), [])
        if "--pane" not in start or start[start.index("--pane") + 1] != "w1:p2":
            failures.append("agent start not bound to placed pane")
        import time
        for _ in range(300):
            if (root / "watch.args").exists() and (root / "watch.args").read_text().strip():
                break
            time.sleep(0.05)
        if not (root / "watch.args").exists() or "w1:p2 w1:p1 lane-a" not in (root / "watch.args").read_text():
            failures.append("watcher not spawned with worker/coordinator pane")

        result, registry, calls = run(root, "lane-shadow", base, extra=("--config", str(root / "overlay.json")))
        if result.returncode == 0 or calls or registry.exists() or "requires the setup model-roles.json" not in result.stdout:
            failures.append("map-local work config was not rejected before herdr")

        # 2. 已有 active writer → 拒绝且不调用 herdr。
        result, _, calls = run(root, "lane-a", json.loads(json.dumps(base)))
        if result.returncode == 0 or calls:
            failures.append("active registry writer was not rejected before herdr")

        # 3. worker tab 未满 → split 进同一 tab，不开新 tab。
        state = json.loads(json.dumps(base))
        state["tabs"].append({"tab_id": "w1:t2", "label": TAB, "pane_count": 1, "workspace_id": "w1"})
        state["panes"].append({"pane_id": "w1:p2", "tab_id": "w1:t2", "workspace_id": "w1"})
        result, registry, calls = run(root, "lane-b", state)
        if result.returncode != 0 or any(c[:2] == ["tab", "create"] for c in calls) \
                or not any(c[:2] == ["pane", "split"] and "right" in c for c in calls):
            failures.append("non-full worker tab was not reused via right split")

        # 4. 满 tab → 开 <前缀>-2。
        state = json.loads(json.dumps(base))
        state["tabs"].append({"tab_id": "w1:t2", "label": TAB, "pane_count": 4, "workspace_id": "w1"})
        result, _, calls = run(root, "lane-c", state)
        if not any(c[:2] == ["tab", "create"] and f"{TAB}-2" in c for c in calls):
            failures.append("full worker tab did not overflow to <prefix>-2")

        # 5. agent 两次都未进入 working → 关 pane，registry setup_blocked，exit 1。
        state = json.loads(json.dumps(base))
        state["working"] = False
        result, registry, calls = run(root, "lane-d", state)
        prompts = [c for c in calls if c[:2] == ["agent", "prompt"]]
        if result.returncode == 0 or "state: setup_blocked" not in registry.read_text() \
                or len(prompts) != 2 or not any(c[:2] == ["pane", "close"] for c in calls):
            failures.append("non-working agent did not re-prompt once then close and block")

        # 6. 不在 Herdr 内 → 不写 registry。
        result, registry, calls = run(root, "lane-e", json.loads(json.dumps(base)), env_extra={"HERDR_ENV": ""})
        if result.returncode == 0 or registry.exists():
            failures.append("dispatch outside Herdr wrote registry or succeeded")

        # 7. lane 名超过 Herdr agent 名 32 字符上限 → herdr 调用前拒绝，不写 registry。
        long_lane = "refresh-dd-289-oauth-repair-tickets-r1"
        result, registry, calls = run(root, long_lane, json.loads(json.dumps(base)))
        if result.returncode == 0 or calls or registry.exists() or "32" not in result.stdout:
            failures.append("over-long lane name was not rejected before herdr")

        # 8. packet owner 已移出交付链路（ticket-sizing）→ 无 --off-chain-reason 时拒绝；
        #    给出理由时派发并把理由写入 registry。
        sizing = "Owner：ticket-sizing；/x/skills/ticket-sizing/SKILL.md；pi file-based owner invocation\n"
        result, registry, calls = run(root, "lane-f", json.loads(json.dumps(base)), packet=sizing)
        if result.returncode == 0 or calls or registry.exists():
            failures.append("off-chain owner dispatched without --off-chain-reason")
        result, registry, _ = run(root, "lane-g", json.loads(json.dumps(base)), packet=sizing,
                                  extra=("--off-chain-reason", "用户要求单独校准预算"))
        if result.returncode != 0 or "off_chain_reason: 用户要求单独校准预算" not in registry.read_text():
            failures.append("off-chain owner with reason was not dispatched/recorded")

        # 9. map registry 不合格（模板外章节）→ herdr 调用前拒绝并指向 recovery_record.py。
        bad_map = GOOD_MAP + "\n## 批次 01 结果\n\n- 长篇结果\n"
        result, registry, calls = run(root, "lane-h", json.loads(json.dumps(base)), map_text=bad_map)
        if result.returncode == 0 or calls or registry.exists() or "recovery_record.py" not in result.stdout:
            failures.append("non-conforming map registry did not block dispatch")

        # 10. Antigravity 经 Herdr --kind agy 派发并写入 herdr-agy-pane。
        spec = importlib.util.spec_from_file_location(
            "model_config", HERE.parents[1] / "delivery-pipeline-setup" / "scripts" / "model_config.py")
        mc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mc)
        ag_doc = mc.valid_fixture()
        ag_doc["work"]["backend"] = {"agent": "antigravity", "model": "gemini-4-neon", "effort": "xhigh", "fallbacks": []}
        ag_ev = {"antigravity": {"binary": True, "models": {"gemini-4-neon": ["low", "medium", "high", "xhigh"]}}}
        result, registry, calls = run(root, "lane-agy", json.loads(json.dumps(base)),
                                      config_document=ag_doc, probe_evidence=ag_ev)
        ag_start = next((c for c in calls if c[:2] == ["agent", "start"]), [])
        ag_row, _ = lane_registry.read(registry, "lane-agy") if registry.exists() else ({}, None)
        wt_real = os.path.realpath(str(root))
        expected_ag_settings = json.dumps({"trustedWorkspaces": [wt_real]}, ensure_ascii=False)
        if (result.returncode != 0 or ag_row.get("runtime") != "herdr-agy-pane" or ag_row.get("agent") != "antigravity"
                or ag_start != ["agent", "start", "lane-agy", "--kind", "agy", "--pane", "w1:p2", "--",
                                "--model", "gemini-4-neon", "--effort", "xhigh", "--dangerously-skip-permissions",
                                "--settings", expected_ag_settings]):
            failures.append(f"antigravity herdr dispatch failed: rc={result.returncode} row={ag_row} start={ag_start}")

        # 10b. Claude 派发预写 DP_CLAUDE_CONFIG_PATH 目录信任；Codex 派发注入 projects.<wt>.trust_level。
        cl_doc = mc.valid_fixture()
        cl_doc["work"]["backend"] = {"agent": "claude", "model": "claude-opus-5-5", "effort": "medium", "fallbacks": []}
        cl_ev = {"claude": {"binary": True, "models": {"claude-opus-5-5": ["low", "medium", "high"]}}}
        claude_cfg = root / "claude-trust.json"
        result, _, _ = run(root, "lane-cl", json.loads(json.dumps(base)),
                           config_document=cl_doc, probe_evidence=cl_ev,
                           env_extra={"DP_CLAUDE_CONFIG_PATH": str(claude_cfg)})
        cl_saved = json.loads(claude_cfg.read_text(encoding="utf-8")) if claude_cfg.exists() else {}
        if result.returncode != 0 or cl_saved.get("projects", {}).get(wt_real, {}).get("hasTrustDialogAccepted") is not True:
            failures.append(f"claude herdr dispatch did not pretrust worktree: rc={result.returncode} saved={cl_saved}")

        cx_doc = mc.valid_fixture()
        cx_doc["work"]["backend"] = {"agent": "codex", "model": "gpt-6.2-sol", "effort": "high", "fallbacks": []}
        cx_ev = {"codex": {"binary": True, "models": {"gpt-6.2-sol": ["low", "medium", "high"]}}}
        result, _, calls = run(root, "lane-cx", json.loads(json.dumps(base)),
                               config_document=cx_doc, probe_evidence=cx_ev)
        cx_start = next((c for c in calls if c[:2] == ["agent", "start"]), [])
        if result.returncode != 0 or f'projects.{json.dumps(wt_real)}.trust_level="trusted"' not in cx_start:
            failures.append(f"codex herdr dispatch omitted trust_level override: rc={result.returncode} start={cx_start}")

        for scenario, startup_prompt, accept_on, expected in (
            ("hook", True, 1, ["esc", "prompt"]),
            ("plain", False, 1, ["prompt"]),
            ("native-blocked", True, 1, ["esc", "prompt"]),
            ("retry", False, 2, ["prompt", "esc", "prompt"]),
            ("undelivered", False, None, ["prompt", "esc", "prompt"]),
        ):
            lane = f"dd696-{scenario}"
            state = {**base, "startup_prompt": startup_prompt, "accept_on": accept_on,
                     "native_blocked": scenario == "native-blocked"}
            result, registry, calls = run(root, lane, state,
                                          config_document=cx_doc, probe_evidence=cx_ev)
            row, _ = lane_registry.read(registry, lane)
            outcome = json.loads(result.stdout)
            received = json.loads((root / "state.json").read_text()).get("received")
            actions = ["esc" if c[:2] == ["pane", "send-keys"] else "prompt"
                       for c in calls if c[:2] in (["pane", "send-keys"], ["agent", "prompt"])]
            closed = any(c == ["pane", "close", "w1:p2"] for c in calls)
            if accept_on is None:
                ok = (result.returncode == 1 and row["state"] == "setup_blocked" and not received and closed
                      and outcome.get("error_code") == "codex_first_prompt_unconfirmed"
                      and "codex_first_prompt_unconfirmed" in row["blocker"] and "timeout" in row["blocker"])
            else:
                ok = (result.returncode == 0 and row["state"] == "running" and not closed
                      and received == f"完整读取 {root / 'packet.md'} 并严格按其中全部指令执行。")
            ok = ok and actions == expected and not any("--dangerously-bypass-hook-trust" in c for c in calls)
            summary = f"DD-696 {scenario}: state={row['state']} received={bool(received)} keys={','.join(actions)}"
            if ok:
                print(f"PASS {summary}")
            else:
                failures.append(summary)

        # 11. 可视化短命名：自动补齐 Linear Issue 号、同步 workspace rename、超宽在 herdr 调用前拒绝。
        result, registry, calls = run(
            root, "lane-vis", json.loads(json.dumps(base)),
            extra=(
                "--work-item", "https://linear.app/erplus/issue/JB-548/demo",
                "--title", "扩表Job",
                "--tab-prefix", "JB-512 实施",
                "--workspace-label", "JB-512 零停机 M3",
            ),
        )
        if (result.returncode != 0
                or not any(c == ["workspace", "rename", "w1", "JB-512 零停机 M3"] for c in calls)
                or not any(c[:2] == ["tab", "create"] and "JB-512 实施" in c for c in calls)
                or not any(c == ["pane", "rename", "w1:p2", "JB-548 扩表Job"] for c in calls)):
            failures.append(f"visual naming dispatch failed: rc={result.returncode} calls={calls}")
        result, registry, calls = run(
            root, "lane-wide", json.loads(json.dumps(base)),
            extra=("--workspace-label", "JB-512 生产分层零停机发布体系全量方案"),
        )
        if result.returncode == 0 or calls or registry.exists() or "exceeds limit 20" not in result.stdout:
            failures.append(f"over-wide workspace label not rejected before herdr: {result.stdout}")
        # 12. 只有编号、没有中文简写的 tab 前缀与 pane 标题，在 herdr 调用前拒绝。
        for lane, flags in (("lane-bare-tab", ("--tab-prefix", "DD-654")),
                            ("lane-bare-pane", ("--title", "dd-655"))):
            result, registry, calls = run(root, lane, json.loads(json.dumps(base)), extra=flags)
            if result.returncode == 0 or calls or registry.exists() or "中文简写" not in result.stdout:
                failures.append(f"label without CJK short name not rejected before herdr {flags}: {result.stdout}")

        # 13. DD-691：task=integration 且 work 未定义 integration 时回退到 backend；显式定义时仍用 integration。
        fb_doc = mc.valid_fixture()
        fb_doc["work"].pop("integration", None)
        result, registry, _ = run(
            root, "lane-int-fb", json.loads(json.dumps(base)),
            task="integration", output_mode="integration", config_document=fb_doc,
        )
        fb_row, _ = lane_registry.read(registry, "lane-int-fb") if registry.exists() else ({}, None)
        if (result.returncode != 0 or fb_row.get("state") != "running" or fb_row.get("role") != "integration"
                or fb_row.get("model") != fb_doc["work"]["backend"]["model"]
                or fb_row.get("effort") != fb_doc["work"]["backend"]["effort"]):
            failures.append(f"integration fallback to backend failed: rc={result.returncode} out={result.stdout} row={fb_row}")

        ex_doc = mc.valid_fixture()
        ex_doc["work"]["backend"] = {"agent": "pi", "model": "provider/model", "effort": "high", "fallbacks": []}
        ex_doc["work"]["integration"] = {"agent": "pi", "model": "provider/model", "effort": "low"}
        result, registry, _ = run(
            root, "lane-int-ex", json.loads(json.dumps(base)),
            task="integration", output_mode="integration", config_document=ex_doc,
        )
        ex_row, _ = lane_registry.read(registry, "lane-int-ex") if registry.exists() else ({}, None)
        if (result.returncode != 0 or ex_row.get("state") != "running" or ex_row.get("role") != "integration"
                or ex_row.get("effort") != "low"):
            failures.append(f"explicit integration config was not used: rc={result.returncode} out={result.stdout} row={ex_row}")

        # 14. DD-692：merger 派发接收 --merges 并写入 registry；非 merger 不写 merges。
        result, registry, _ = run(
            root, "lane-int-merges", json.loads(json.dumps(base)),
            task="integration", output_mode="integration", extra=("--merges", "T1"),
        )
        mg_row, _ = lane_registry.read(registry, "lane-int-merges") if registry.exists() else ({}, None)
        if (result.returncode != 0 or mg_row.get("state") != "running" or mg_row.get("role") != "integration"
                or mg_row.get("merges") != "T1" or "merges" in fb_row):
            failures.append(f"merger --merges registry write failed: rc={result.returncode} out={result.stdout} err={result.stderr} row={mg_row}")

        # 15. Core 后端（HC_TERMINAL_ID）派发：读回 coordinator 终端，经 hc run 启动并经 hc send 投递，写入 backend=core。
        core_root = root / "core-case"
        core_root.mkdir()
        core_bin = core_root / "bin"
        core_bin.mkdir()
        hc_log = core_root / "hc.log"
        fake_hc = f'''#!{sys.executable}
import json, sys
args = sys.argv[1:]
open({str(hc_log)!r}, "a").write(json.dumps(args) + "\\n")
cmd = args[0]
if cmd == "get":
    addr = args[-1]
    if addr == "t1":
        print(json.dumps({{"address": "t1", "state": "live", "labels": {{"herdr.space": "epic-dd-900", "herdr.tab": "tab-coord"}}}}))
    else:
        print(json.dumps({{"address": addr, "state": "live", "name": "core-lane", "status": {{"state": "working"}}}}))
elif cmd == "run":
    print(json.dumps({{"address": "t8", "state": "live"}}))
elif cmd in ("send", "kill", "rm"):
    print(json.dumps({{"ok": True}}))
else:
    raise SystemExit(2)
'''
        (core_bin / "hc").write_text(fake_hc)
        (core_bin / "hc").chmod(0o755)
        core_wt = core_root / "wt"
        core_wt.mkdir()
        core_pkt = core_root / "packet.md"
        core_pkt.write_text("# Packet\nOwner: implement\n")
        core_map = core_root / "map.md"
        core_map.write_text(GOOD_MAP)
        _, core_ev = fixture_config(core_root)
        core_reg = core_root / "registry-core-lane.md"
        core_env = {k: v for k, v in os.environ.items() if not k.startswith("HERDR_")}
        core_env.update({
            "HOME": str(core_root),
            "PATH": f"{core_bin}:{os.environ['PATH']}",
            "HC_TERMINAL_ID": "t1",
            "DP_WATCHER": "/usr/bin/true",
            "TMPDIR": str(core_root),
        })
        core_res = subprocess.run([
            sys.executable, str(HERE / "dispatch.py"),
            "--evidence", str(core_ev), "--task", "backend", "--output-mode", "commit",
            "--lane", "core-lane", "--work-item", "DD-901", "--title", "核心派发",
            "--tab-prefix", "核心实施", "--worktree", str(core_wt), "--branch", "feat/core",
            "--base", "deadbeef", "--packet", str(core_pkt), "--registry", str(core_reg),
            "--map-registry", str(core_map),
        ], capture_output=True, text=True, env=core_env)
        core_row, _ = lane_registry.read(core_reg, "core-lane") if core_reg.exists() else ({}, None)
        core_meta = core_row.get("herdr") or {}
        if isinstance(core_meta, str):
            core_meta = json.loads(core_meta)
        if (core_res.returncode != 0 or core_row.get("state") != "running"
                or core_meta.get("backend") != "core" or core_meta.get("pane_id") != "t8"
                or core_meta.get("workspace_id") != "epic-dd-900"):
            failures.append(f"core backend dispatch failed: rc={core_res.returncode} out={core_res.stdout} err={core_res.stderr} row={core_row}")

    for failure in failures:
        print(f"FAIL {failure}")
    print("dispatch_check: " + ("fail" if failures else "pass"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
