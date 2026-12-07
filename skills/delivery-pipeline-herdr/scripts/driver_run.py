#!/usr/bin/env python3
"""Herdr 壳的 Driver run 循环（ADR-0026 决策 1、4）。

在 core `driver.run` 上追加 Herdr 执行器。dispatch：建 Execution Worktree、按派发模板渲染
packet、调 `dispatch.py`。整体评审由派发入口采集本次请求的能力证据，FIX 由 judge 执行器派给修复 lane。
closeout：core 收口成功后关闭本 lane 的 pane。
缺派发配置或执行失败时交回 coordinator。

命令：
  driver_run.py run <map_dir>                 coordinator 每次唤醒调一次
  driver_run.py watch <map_dir> "<LANE_DONE 行>"  lane-watch.sh 调用：先交回终态行再 run
退出码：0 = 无需唤醒 LLM（wait 或已由程序执行完）；10 = 需要 coordinator 执行打印的 Action；1 = 错误。
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "delivery-pipeline" / "scripts"))
import driver  # noqa: E402

DISPATCH = Path(os.environ.get("DP_DISPATCH", HERE / "dispatch.py"))
PACKET = HERE.parent / "assets" / "HERDR_ROLE_DISPATCH_PACKET.md"
# 角色 lane 的中文短名固定；票 lane 的短名由 coordinator 写进 transport.herdr.labels。
ROLE_LABELS = {"integration": "合并", "testing": "测试", "review": "评审"}


def resolve_owner(name: str) -> dict | None:
    for env, default in (("PI_HOME", "~/.pi"), ("CODEX_HOME", "~/.codex"),
                         ("CLAUDE_HOME", "~/.claude"), ("AGENTS_HOME", "~/.agents")):
        home = Path(os.environ.get(env) or default).expanduser()
        skills = home / "agent" / "skills" if env == "PI_HOME" else home / "skills"
        path = skills / name / "SKILL.md"
        if path.is_file():
            frontmatter = path.read_text(encoding="utf-8").split("---", 2)
            if len(frontmatter) == 3 and not frontmatter[0] and f"name: {name}" in frontmatter[1].splitlines():
                return {"name": name, "path": str(path.resolve()), "label": "Herdr file-based owner invocation"}
    return None


def map_testing_inputs(map_dir, state):
    d = state["driver"]
    plan = d["plan"]
    spec_refs = [str(ref) for ref in (d.get("gates", {}).get("spec"), plan.get("spec")) if ref]
    sources = [f"Spec {spec_refs[0] if spec_refs else 'Unknown'}", f"冻结计划及逐票合同 {map_dir / driver.DRIVER_FILE}"]
    # 用已确认的本地 Spec 或 map 内的 tracker 读回；只有远端坐标时由 worker 读原文。
    local_specs = [Path(ref).expanduser() for ref in spec_refs]
    local_specs.extend([Path("spec-readback.md"), Path("spec.md")])
    decisions = None
    for ref in local_specs:
        path = map_dir / ref
        if path.suffix == ".md" and path.is_file():
            sources.append(f"本地 Spec {path.resolve()}")
            section = re.search(r"^##[ \t]+Testing Decisions[ \t]*\n(.*?)(?=^#{1,2}[ \t]|\Z)",
                                path.read_text(encoding="utf-8"), re.M | re.S)
            if section:
                decisions = section[1].strip()
            break

    checks = []
    for ticket in plan["tickets"]:
        item = ticket["id"]
        contract = d.get("contracts", {}).get(item)
        for brief in ticket.get("briefs") or ([contract] if contract else []):
            checks.append(f"- {item} {brief['slice_id']}：{shlex.join(brief['check'])}。预期：{brief['expected']}")
        if argv := ticket.get("scenario_check"):
            checks.append(f"- {item} 整票场景：{shlex.join(argv)}")
    if focus := plan.get("focused_checks"):
        checks.append(f"- Map 聚焦检查：{focus}")
    strategy = d.get("test_strategy") or plan.get("test_strategy") or {}
    acceptance = [f"沿用已确认测试策略 {strategy.get('level', 'Unknown')}，在本轮 HEAD 核对逐票门禁及 Spec Testing Decisions。",
                  *checks, "记录自动检查的命令、结果和场景映射，结束时工作树须干净。",
                  "真机/人工项逐项记 Unknown 并说明待核证据，不计为自动检查失败。"]
    return sources, acceptance, ["", "## Spec Testing Decisions", "", decisions] if decisions else []


def whole_change_packet(map_dir, state, owner, fixed, head, lane, review):
    sources, acceptance, spec_section = map_testing_inputs(map_dir, state)
    if review:
        map_id = state["driver"]["map"]
        testing = max((row for row in state["lanes"].values() if driver.is_whole_change_testing(row, map_id)),
                      key=lambda row: row["lane_id"])
        sources.extend(["仓库 AGENTS.md 及其规范引用", f"整体测试证据 {testing.get('delivery') or 'Unknown'}"])
        acceptance.extend(["对照本轮 HEAD 复用可核验的检查结果，补跑缺失的自动检查。",
                           "按 Review Budget 交回独立 Standards / Spec verdict，阻断 finding 须带可跑反例。"])
    report = map_dir / "evidence" / f"{lane}-{'verdict' if review else 'checks'}.md"
    acceptance.append(f"保存结果到 {report}，按 Worker 合同输出终态行。")
    fields = {"owner": owner, "scope": f"Map 整体变更 {fixed}..{head}；在只读范围内执行检查。",
              "acceptance": "\n".join(acceptance), "inputs": "；".join(sources)}
    return fields, spec_section


def exec_dispatch(map_dir: Path, state, action):
    cfg = state["driver"].get("dispatch") or {}
    herdr_cfg = (state["driver"].get("transport") or {}).get("herdr") or {}
    root = herdr_cfg.get("worktrees_root")
    mrow = driver.map_row(state["lanes"]) or {}
    integration = mrow.get("integration_worktree_path")
    a = dict(action["args"])
    repair = a.get("review_fix")
    title = (("审查修复" if repair else ROLE_LABELS.get(a["task"]))
             or ("测试" if str(a.get("work_item") or "").endswith("#testing") else None)
             or (herdr_cfg.get("labels") or {}).get(a["work_item"]))
    review = a["task"] == "review"
    testing = driver.is_whole_change_testing(a, state["driver"]["map"])
    if not ((review or cfg.get("evidence")) and root and integration and title and herdr_cfg.get("tab_prefix")):
        return None  # 缺配置或中文短名：交回 coordinator 按壳合同派发
    lane = a["lane_id"]
    base = driver.run_git(integration, "rev-parse", "HEAD").stdout.strip()
    if repair and base != a["base"]:
        return None  # FIX 只授权修已审 HEAD 上的 findings
    spec_section = a.get("spec_section", [])
    if review or testing:
        owner = resolve_owner("code-review" if review else "bdd")
        fixed = mrow.get("base_commit")
        if not (owner and fixed and base):
            return None
        fixed_point = driver.run_git(integration, "rev-parse", "--verify", f"{fixed}^{{commit}}")
        if fixed_point.returncode:
            return None
        fields, spec_section = whole_change_packet(map_dir, state, owner, fixed_point.stdout.strip(), base, lane, review)
        a.update(fields)
    worktree = (Path(integration) / Path(root).expanduser()).resolve() / lane
    branch = f"{mrow.get('integration_branch') or 'map'}--{lane}"
    if not worktree.exists():
        added = driver.run_git(integration, "worktree", "add", "-b", branch, str(worktree), base)
        if added.returncode != 0:
            return None
    elif (review or testing or repair) and driver.run_git(str(worktree), "rev-parse", "HEAD").stdout.strip() != base:
        return None
    registry = map_dir / f"registry-{lane}.md"
    a.update(worktree=str(worktree), branch=branch, base=base, registry=str(registry))
    packet = map_dir / "packets" / f"{lane}.md"
    packet.parent.mkdir(parents=True, exist_ok=True)
    worker_contract = [f"Worker 合同：{PACKET}，读取 Worker 执行节"]
    if repair:
        worker_contract.append(f"修复合同：{PACKET}，读取整体评审修复节")
    if review:
        ledger = map_dir / "review-budget" / f"{lane}.json"
        request_id = f"{lane}-{uuid4().hex}"
        probe = map_dir / "evidence" / f"probe-{request_id}.json"
        worker_contract.extend([f"Review fixed point：{mrow.get('base_commit')}", f"Review Budget：{ledger}",
                                f"Review 能力证据：{probe}"])
    packet.write_text(driver.render_packet(state, {**action, "args": a}, [*worker_contract, *spec_section]))
    cmd = [sys.executable, str(DISPATCH),
           "--task", a["task"], "--output-mode", a["output_mode"], "--lane", lane,
           "--work-item", a["work_item"], "--title", title, "--worktree", str(worktree),
           "--branch", branch, "--base", base, "--packet", str(packet),
           "--registry", str(registry), "--map-registry", mrow.get("_file") or "none",
           "--tab-prefix", str(herdr_cfg["tab_prefix"])]
    if review:
        cmd.extend(["--review-scope", "whole-change", "--required-axes", "standards", "spec",
                    "--request-id", request_id, "--review-head", base, "--review-ledger", str(ledger),
                    "--probe-review", str(probe)])
        contribution_files = {row["_file"] for row in state["lanes"].values() if row.get("integrated_commit")}
        contributions = [str(path) for path in driver.closeout.registry_files(map_dir)
                         if str(path) in contribution_files and str(path) != mrow.get("_file")]
        if contributions:
            cmd.extend(["--implementation-registry", *contributions])
    else:
        cmd.extend(["--evidence", cfg["evidence"]])
    if a.get("merges"):
        cmd.extend(["--merges", str(a["merges"])])
    if a.get("ticket_mode"):
        cmd.extend(["--ticket-mode", str(a["ticket_mode"])])
    if a.get("map_mode"):
        cmd.extend(["--map-mode", str(a["map_mode"])])
    if herdr_cfg.get("workspace_label"):
        cmd.extend(["--workspace-label", str(herdr_cfg["workspace_label"])])
    out = subprocess.run(cmd, capture_output=True, text=True)
    try:
        reply = json.loads((out.stdout.strip().splitlines() or ["{}"])[-1])
    except json.JSONDecodeError:
        reply = {}
    if out.returncode != 0 or reply.get("state") != "running":
        return None  # setup_blocked 已由 dispatch.py 写入；交回 coordinator 判断
    return {"lane": {"lane_id": lane, "work_item": a["work_item"]}, "persisted": True}


def exec_judge(map_dir: Path, state, action):
    """FIX 的结论已经冻结，本 Action 只需派发已确定的修复。"""
    if action["args"].get("kind") != "review-fix":
        return None
    review = state["lanes"][action["args"]["lane_id"]]
    review_id = review["lane_id"]
    round_no = int(review.get("round") or 1)
    lane = f"{review_id}-fix-{round_no}"
    work_item = f"{state['driver']['map']}#review-fix-{round_no}"
    report = map_dir / "evidence" / f"{lane}-checks.md"
    receipt = {"lane_id": lane, "checks_path": str(report)}
    if prior := state["lanes"].get(lane):
        if (prior.get("work_item") == work_item and prior.get("output_mode") == "integration"
                and prior.get("state") in driver.closeout.DONE):
            result = review_fix_result(state, prior, report)
            if result["state"] == "consumed":
                return receipt  # 恢复已完成的原启动，避免再次发 pane
        return None
    owner = resolve_owner("implement")
    verdict = review.get("verdict_path")
    current = state.get("integration_head")
    reviewed = (review.get("review_plan") or {}).get("round_context", {}).get("head") or review.get("base_commit")
    if not (owner and verdict and Path(verdict).is_file() and current and reviewed == current):
        return None

    sources, acceptance, spec_section = map_testing_inputs(map_dir, state)
    sources.insert(0, f"整体评审 FIX 报告 {verdict}")
    ledger = map_dir / "review-budget" / f"{review_id}.json"
    if ledger.is_file():
        sources.insert(1, f"原 Review Budget {ledger}")
    integration = driver.map_row(state["lanes"])
    acceptance = ["逐项记录归因与 P0/P1 的可跑反例，先红后绿，复用本轮确认的判据。",
                  "在修复候选上跑项目完整测试和 canonical CI 检查。", *acceptance,
                  f"把逐项红绿证据、命令与退出码、最终集成 SHA 写到 {report}。"]
    sources.extend([f"Map 集成树 {integration['integration_worktree_path']}", f"集成分支 {integration['integration_branch']}"])
    dispatch = driver.act("dispatch", action["id"], task="backend", output_mode="integration", lane_id=lane,
                          work_item=work_item, review_fix=review_id, base=current, owner=owner, spec_section=spec_section,
                          scope=f"以已审 HEAD {current} 为基线，只修复原整体评审的 P0/P1 与同类位置。",
                          acceptance="\n".join(acceptance), inputs="；".join(sources))
    return receipt if exec_dispatch(map_dir, state, dispatch) else None


def review_fix_result(state, row, report: Path):
    head = state.get("integration_head")
    if head and head == row.get("head_commit") and head != row.get("base_commit") and report.is_file():
        return {"state": "consumed", "integrated_commit": head, "evidence": str(report)}
    return {"state": "blocked", "blocked_reason": f"REVIEW_EXHAUSTED：修复未读回新集成 HEAD 或缺少检查证据 {report}"}


def exec_consume(map_dir: Path, state, action):
    row = state["lanes"][action["args"]["lane_id"]]
    if row.get("output_mode") == "integration":
        for key, receipt in state["driver"].get("receipts", {}).items():
            if key.startswith("judge:review_fix:") and receipt.get("lane_id") == row["lane_id"] and receipt.get("checks_path"):
                return review_fix_result(state, row, Path(receipt["checks_path"]))
    return driver.exec_consume(map_dir, state, action)


# ---------- closeout：core 删树删分支，壳释放本 lane pane ----------
# 合同：lane 收口后它的 pane 由本执行器关闭，不靠 merger 或 coordinator 自觉。
# 只关 registry `herdr.pane_id`；pane 上跑的不是 `herdr.agent_name` 时不关，回 close_pending。
# pane 已不在算已释放（幂等）。检查：driver_run_check.py 的 closeout 段。

def herdr_json(*args: str) -> dict:
    out = subprocess.run(["herdr", *args], capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(f"herdr {' '.join(args)} 失败：{(out.stderr or out.stdout).strip()}")
    return json.loads(out.stdout)["result"]


def release_pane(row) -> str | None:
    """关闭 lane 自己的 pane。返回 None 表示已释放，否则返回不能关的原因。"""
    owner = json.loads(row.get("herdr") or "null")
    if not owner:
        return None  # 没经 Herdr 派发（HITL、旧 map）：没有 pane
    pane, name = owner.get("pane_id"), owner.get("agent_name")
    if pane not in {p["pane_id"] for p in herdr_json("pane", "list")["panes"]}:
        return None
    holders = {a["name"] for a in herdr_json("agent", "list")["agents"] if a["pane_id"] == pane}
    if holders - {name}:
        return f"pane {pane} 已换成 {sorted(holders)}，不是 {name}，保留现场"
    herdr_json("pane", "close", pane)
    return None


def exec_closeout(map_dir: Path, state, action):
    receipt = driver.exec_closeout(map_dir, state, action)
    if receipt["result"] != "closed":
        return receipt
    try:
        reason = release_pane(state["lanes"][action["args"]["lane_id"]])
    except (RuntimeError, json.JSONDecodeError, KeyError) as error:
        reason = str(error)
    return {"result": "close_pending", "reason": reason} if reason else receipt


EXECUTORS = {"dispatch": exec_dispatch, "judge": exec_judge, "consume": exec_consume, "closeout": exec_closeout}


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] not in ("run", "watch"):
        print(__doc__)
        return 1
    map_dir = Path(argv[1]).resolve()
    try:
        with (map_dir / '.driver.lock').open('a') as guard:
            fcntl.flock(guard, fcntl.LOCK_EX)
            if argv[0] == 'watch':
                if len(argv) != 3:
                    raise ValueError('watch 需要一行终态信号')
                driver.signal(map_dir, argv[2])
            action = driver.run(map_dir, EXECUTORS)
    except (ValueError, RuntimeError, OSError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 1
    print(json.dumps(action, ensure_ascii=False))
    return 10 if driver.wakes_llm(action) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
