#!/usr/bin/env python3
"""Orca 壳的 Driver run 循环（ADR-0026、ADR-0030）。

Orca 原生拥有执行状态：Run/Task/Dispatch、worker 生命周期、重试链与自动释放。
本壳只做三件事：建 Execution Worktree 并按 frozen 模型 `worker-start`；把 worker_done 里的
LANE_DONE 行交回 Driver；lane 收口后幂等 `worker-release`。lane registry 只记业务状态与
`orca.dispatch_id` 一个坐标，不复制 Run/Task/Dispatch 状态。

命令：
  driver_run.py run <map_dir>    coordinator 每次唤醒调一次
  driver_run.py wake <map_dir>   Orca 用 worker_done 唤醒 coordinator 后调用：先交回终态行再 run
退出码：0 = 无需 LLM（wait 或已由程序执行完）；10 = 需要 coordinator 执行打印的 Action；1 = 错误。
"""

from __future__ import annotations

from datetime import datetime, timezone
import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "delivery-pipeline" / "scripts"))
sys.path.insert(0, str(HERE.parents[1] / "delivery-pipeline-setup" / "scripts"))
import driver  # noqa: E402
import lane_registry  # noqa: E402
import model_config  # noqa: E402

PACKET = HERE.parent / "assets" / "ORCA_ROLE_DISPATCH_PACKET.md"
DEFAULT_ORCA = "/Applications/Orca.app/Contents/Resources/bin/orca"


# ---------- Orca CLI：一个可执行文件，一个 JSON 信封 ----------

def orca(*args: str) -> dict:
    exe = os.environ.get("ORCA_CLI_COMMAND") or DEFAULT_ORCA
    out = subprocess.run([exe, *args, "--json"], capture_output=True, text=True)
    try:
        reply = json.loads(out.stdout)
    except json.JSONDecodeError:
        reply = {}
    if out.returncode != 0 or not reply.get("ok"):
        error = reply.get("error") or {}
        raise RuntimeError(f"orca {' '.join(args[:2])}: {error.get('code') or out.returncode}: "
                           f"{error.get('message') or out.stderr.strip()}")
    return reply["result"]


def coordinator() -> str | None:
    return os.environ.get("ORCA_TERMINAL_HANDLE")


# ---------- dispatch：建树 → 冻结模型 → registry 意图 → worker-start → 回执 ----------

def freeze(args: dict) -> dict:
    document = model_config.load_document(model_config.cli_config_path())
    task = args["task"]
    if task == "integration" and task not in model_config.normalize_work_entries(document):
        task = next(iter(model_config.normalize_work_entries(document)), task)
    plan = model_config.resolve_plan(document, task, ticket_mode=args.get("ticket_mode"),
                                     map_mode=args.get("map_mode"), output_mode=args["output_mode"])
    return model_config.freeze_overlay(plan)


def prepare_worktree(integration: str, lane: str, branch: str) -> tuple[Path, str]:
    """Execution Worktree 由 Orca 原生创建并登记；同分支已存在时复用（重跑幂等）。

    直接 `git worktree add` 的树 Orca 还没发现时，worker-start 会报 selector_not_found（2026-12-07 实测）。
    """
    base = driver.run_git(integration, "rev-parse", "HEAD").stdout.strip()
    try:
        tree = orca("worktree", "show", "--worktree", f"branch:{branch}")["worktree"]
    except RuntimeError:
        tree = orca("worktree", "create", "--repo", f"path:{integration}", "--name", lane, "--branch", branch,
                    "--base-branch", base, "--setup", "skip", "--parent-worktree", f"path:{integration}")["worktree"]
    return Path(tree["path"]), base


def exec_dispatch(map_dir: Path, state, action):
    a = dict(action["args"])
    mrow = driver.map_row(state["lanes"]) or {}
    integration = mrow.get("integration_worktree_path")
    handle = coordinator()
    if a["task"] == "review" or a["output_mode"] == "verdict" or not (integration and handle):
        return None  # review 与无 Orca 终端的会话交回 coordinator
    lane = a["lane_id"]
    branch = f"{mrow.get('integration_branch') or 'map'}--{lane}"
    try:
        worktree, base = prepare_worktree(integration, lane, branch)
    except RuntimeError:
        return None  # Orca 建树失败：未写 registry，交回 coordinator
    frozen = freeze(a)
    registry = map_dir / f"registry-{lane}.md"
    a.update(worktree=str(worktree), branch=branch, base=base, registry=str(registry))
    packet = map_dir / "packets" / f"{lane}.md"
    packet.parent.mkdir(parents=True, exist_ok=True)
    packet.write_text(driver.render_packet(state, {**action, "args": a},
                                           [f"Worker 合同：{PACKET}，读取 Worker 执行节"]))
    row = {"lane_id": lane, "work_item": a["work_item"], "role": a["task"], "output_mode": a["output_mode"],
           "runtime": "orca", "dispatch_runtime": "orca",
           "coordinator_runtime": "orca-terminal", "state": "created", **frozen, "worktree": str(worktree),
           "branch": branch, "base_commit": base, "map": mrow.get("lane_id"),
           "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if a.get("merges"):
        row["merges"] = a["merges"]
    lane_registry.write(registry, row, create=True)
    try:
        receipt = orca("orchestration", "worker-start", "--from", handle, "--spec-file", str(packet),
                       "--task-title", f"{mrow.get('lane_id')} {a['task']} {a['work_item']}",
                       "--worktree", f"path:{worktree}", "--agent", frozen["agent"],
                       "--model", frozen["model"], "--effort", frozen["effort"])
    except RuntimeError as error:
        lane_registry.write(registry, {**row, "state": "setup_blocked", "startup_gap": str(error)})
        return None
    orca_slot = {"dispatch_id": receipt["dispatchId"], "run_id": receipt.get("runId")}
    lane_registry.write(registry, {**row, "state": "running", "orca": orca_slot})
    return {"lane": {"lane_id": lane, "work_item": a["work_item"]}, "persisted": True}


# ---------- wake：worker_done 的 LANE_DONE 行交回 Driver ----------
# 不消费就先交回：--all 只读，按 payload.dispatchId 对上 registry 的 orca.dispatch_id；
# Driver 只接受 running lane 的终态行，重复 wake 幂等。交回完成后再消费一次清未读。

def orca_slot(row) -> dict:
    slot = row.get("orca") or {}
    return json.loads(slot) if isinstance(slot, str) else slot


def lane_done_lines(messages, lanes) -> list[str]:
    owners = {orca_slot(row).get("dispatch_id"): lane for lane, row in lanes.items()}
    lines = []
    for message in messages:
        lane = owners.get((message.get("payload") or {}).get("dispatchId"))
        if message.get("type") != "worker_done" or not lane or lanes[lane].get("state") != "running":
            continue
        lines += [line.strip() for line in str(message.get("body") or "").splitlines()
                  if line.strip().startswith(f"LANE_DONE {lane} ")]
    return lines


def wake(map_dir: Path) -> None:
    handle = coordinator()
    if not handle:
        raise RuntimeError("wake 需要在 Orca 终端内运行（ORCA_TERMINAL_HANDLE 缺失）")
    messages = orca("orchestration", "check", "--terminal", handle, "--all")["messages"]
    for line in lane_done_lines(messages, driver.closeout.latest_rows(map_dir)):
        driver.signal(map_dir, line)
    orca("orchestration", "check", "--terminal", handle)


# ---------- closeout：core 删树删分支，壳释放本 lane 的 Orca worker ----------

def exec_closeout(map_dir: Path, state, action):
    receipt = driver.exec_closeout(map_dir, state, action)
    slot = orca_slot(state["lanes"][action["args"]["lane_id"]])
    if receipt["result"] != "closed" or not slot:
        return receipt
    try:
        orca("orchestration", "worker-release", "--dispatch", slot["dispatch_id"])
    except RuntimeError as error:
        return {"result": "close_pending", "reason": str(error)}
    return receipt


EXECUTORS = {"dispatch": exec_dispatch, "closeout": exec_closeout}


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("run", "wake"):
        print(__doc__)
        return 1
    map_dir = Path(argv[1]).resolve()
    try:
        with (map_dir / ".driver.lock").open("a") as guard:
            fcntl.flock(guard, fcntl.LOCK_EX)
            if argv[0] == "wake":
                wake(map_dir)
            action = driver.run(map_dir, EXECUTORS)
    except (ValueError, RuntimeError, OSError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 1
    print(json.dumps(action, ensure_ascii=False))
    return 10 if driver.wakes_llm(action) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
