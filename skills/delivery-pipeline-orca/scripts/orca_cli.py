"""Orca CLI 边界：一个可执行文件、一个 JSON 信封、一种 worker 启动方式（ADR-0030）。

dispatch lane 与规划 lane 共用这里的 `orca` / `start_worker` / `freeze`。模型与 harness
只从 `model-roles.json` 解析，本模块不带内置默认。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "delivery-pipeline-setup" / "scripts"))
import model_config  # noqa: E402

DEFAULT_ORCA = "/Applications/Orca.app/Contents/Resources/bin/orca"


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


# ---------- 模型：任务类型 → 冻结的 agent/model/effort ----------

def config() -> dict:
    return model_config.load_document(model_config.cli_config_path())


def freeze(task: str, output_mode: str, **modes) -> dict:
    plan = model_config.resolve_plan(config(), task, output_mode=output_mode, **modes)
    return model_config.freeze_overlay(plan)


def planning_task() -> str:
    return model_config.resolve_planning_task(config())


def task_for(kind: str, fallback: str) -> str:
    """配置里有同名任务类型就用它（如 research），否则用 fallback 任务类型。"""
    return kind if kind in model_config.normalize_work_entries(config()) else fallback


def parallel() -> int:
    return model_config.read_limits(config())["parallel"]


# ---------- worker ----------

def start_worker(packet: Path, title: str, frozen: dict, worktree: str, keep_open: bool = False) -> dict:
    """从当前 coordinator 终端启动一个 Orca worker；回执带 dispatchId 与 runId。"""
    args = ["orchestration", "worker-start", "--from", coordinator(), "--spec-file", str(packet),
            "--task-title", title, "--worktree", worktree, "--agent", frozen["agent"],
            "--model", frozen["model"], "--effort", frozen["effort"]]
    return orca(*args, *(["--keep-open"] if keep_open else []))
