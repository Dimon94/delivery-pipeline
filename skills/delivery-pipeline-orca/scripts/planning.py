"""规划 lane：把 Driver 的 invoke_owner 与 Epic 的 open_map 派给 Orca worker（ADR-0031）。

  invoke_owner gate=discovery  地图子票 frontier：按 Linear 子票与 blockedBy 关系并发派发，Linear 关闭即完成
  invoke_owner 其他 gate        一个 owner worker（to-spec / to-tickets / to-epic / publish），回 OWNER_DONE 回执
  open_map                     一个 map coordinator worker，回 MAP_DONE

每条规划 lane 一份 `<dir>/planning/<key>.json`：只记 key、kind、dispatch_id 与 running|done|rejected。
worker 存活归 Orca；Driver 状态只经 driver.record 写入；子票完成以 Linear 读回为准。
rejected 记录交回 coordinator；删除该记录文件即允许重新派发。
"""

from __future__ import annotations

import json
from pathlib import Path

import driver
from orca_cli import coordinator, freeze, orca, parallel, planning_task, start_worker, task_for

PACKET = Path(__file__).resolve().parent.parent / "assets" / "ORCA_PLANNING_PACKET.md"
CLOSED = {"completed", "canceled"}
HITL = {"grilling", "prototype"}


# ---------- 记录 ----------

def records(d: Path) -> dict[str, dict]:
    files = sorted((d / "planning").glob("*.json"))
    return {rec["key"]: rec for rec in (json.loads(f.read_text()) for f in files)}


def save(d: Path, rec: dict) -> None:
    path = d / "planning" / (rec["key"].replace(":", "_").replace("/", "_") + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rec, ensure_ascii=False, indent=2))


def reject(d: Path, rec: dict, reason: str) -> None:
    save(d, {**rec, "state": "rejected", "reason": reason})


def launch(d: Path, key: str, kind: str, task: str, facts: str, section: str, **extra) -> None:
    rec = {"key": key, "kind": kind, "task": task, **extra}
    packet = d / "planning" / (key.replace(":", "_").replace("/", "_") + ".md")
    packet.parent.mkdir(parents=True, exist_ok=True)
    packet.write_text(f"{facts}\n\n合同：{PACKET} §{section}\n")
    try:
        frozen = freeze(task, "artifact")
        receipt = start_worker(packet, f"{kind} {key}", frozen, "current", keep_open=True)
    except (RuntimeError, ValueError) as error:
        return reject(d, rec, f"启动失败：{error}")
    save(d, {**rec, **frozen, "state": "running", "dispatch_id": receipt["dispatchId"],
             "run_id": receipt.get("runId")})


# ---------- invoke_owner ----------

def exec_owner(map_dir: Path, state, action):
    if not coordinator():
        return None
    args = action["args"]
    if args["gate"] == "discovery":
        return discovery(map_dir, state["driver"]["map"])
    if action["id"] not in records(map_dir):
        facts = (f"# Owner `{args['owner']}`（gate {args['gate']}）\n\nmap：{state['driver']['map']}\n"
                 f"map 目录：{map_dir}\nAction：\n```json\n{json.dumps(action, ensure_ascii=False)}\n```")
        launch(map_dir, action["id"], "owner", planning_task(), facts, "Owner")
    return None  # 回执由 wake 交回 Driver


def child_kind(issue) -> str:
    kinds = [lab["name"].split(":", 1)[1] for lab in issue.get("labels", ()) if lab["name"].startswith("wayfinder:")]
    return kinds[0] if kinds else "task"


def is_closed(identifier: str, closed: set[str]) -> bool:
    if identifier in closed:
        return True
    return orca("linear", "issue", identifier)["issue"]["state"]["type"] in CLOSED


def ready(identifier: str, closed: set[str]) -> bool:
    relations = orca("linear", "issue", identifier, "--relations")["relations"] or []
    blockers = [r["relatedIssue"]["identifier"] for r in relations if r.get("relationship") == "blockedBy"]
    return all(is_closed(b, closed) for b in blockers)


def reconcile(map_dir: Path, recs: dict, closed: set[str]) -> None:
    """子票完成以 Linear 为准：worker 已收口但票未关闭即 rejected；人工关闭的票解除 rejected。"""
    for key, rec in recs.items():
        if rec["kind"] != "child":
            continue
        if key in closed and rec["state"] != "done":
            save(map_dir, {**rec, "state": "done"})
        elif key not in closed and rec["state"] == "done":
            reject(map_dir, rec, "worker 已收口，但 Linear 读回子票仍未关闭")


def discovery(map_dir: Path, map_id: str):
    tree = orca("linear", "issue", map_id, "--children", "--depth", "1")
    children = tree["children"] or []
    closed = {c["identifier"] for c in children if c["state"]["type"] in CLOSED}
    reconcile(map_dir, records(map_dir), closed)
    open_children = [c for c in children if c["identifier"] not in closed]
    if not open_children:
        return {"artifact": tree["issue"]["url"], "next": "to-spec"}
    recs = records(map_dir)
    slots = parallel() - sum(r["kind"] == "child" and r["state"] == "running" for r in recs.values())
    for child in open_children:
        if slots <= 0:
            break
        if child["identifier"] in recs or not ready(child["identifier"], closed):
            continue
        launch_child(map_dir, tree["issue"], child)
        slots -= 1
    return None


def launch_child(map_dir: Path, map_issue, child) -> None:
    kind = child_kind(child)
    task = task_for(kind, "design" if kind in HITL else planning_task())
    facts = (f"# Wayfinder 子票 {child['identifier']}（{kind}）\n\n子票：{child['url']}\n"
             f"地图：{map_issue['url']}")
    launch(map_dir, child["identifier"], "child", task, facts, "Wayfinder 子票", hitl=kind in HITL)


def waiting(d: Path, action) -> bool:
    """规划 worker 仍在跑：本轮交回的 Action 不需要 coordinator 介入。"""
    recs = records(d).values()
    if action["action"] == "invoke_owner" and action["args"]["gate"] == "discovery":
        return any(r["kind"] == "child" and r["state"] == "running" for r in recs)
    if action["action"] == "invoke_owner":
        return any(r["key"] == action["id"] and r["state"] == "running" for r in recs)
    return action["action"] == "wait" and any(r["kind"] == "map" and r["state"] == "running" for r in recs)


def blocked(d: Path) -> list[str]:
    return [f"{r['key']}: {r['reason']}" for r in records(d).values() if r["state"] == "rejected"]


# ---------- Epic：open_map → map coordinator worker ----------

def run_epic(epic_dir: Path) -> dict:
    epic = json.loads((epic_dir / "epic.json").read_text())
    while True:
        recs = records(epic_dir)
        maps = {}
        for cand in epic["candidates"]:
            rec = recs.get(f"open_map:{cand['mmf']}")
            if rec:
                cand["map"] = rec["map"]
                maps[rec["map"]] = "closed" if rec["state"] == "done" else rec["state"]
        action = driver.decide_epic({**epic, "maps": maps})
        if action["action"] != "open_map" or not coordinator():
            return action
        mmf = action["args"]["mmf"]
        map_dir = epic_dir / "maps" / mmf
        facts = (f"# Map coordinator：MMF {mmf}\n\nEpic：{epic['epic']}\nmap 目录：{map_dir}\n"
                 f"start：{action['args']['start']}")
        launch(epic_dir, action["id"], "map", planning_task(), facts, "Map coordinator",
               map=str(map_dir), mmf=mmf)


# ---------- wake：规划 worker 的 worker_done ----------

def terminal_line(body: str, *prefixes: str) -> str | None:
    lines = [line.strip() for line in str(body or "").splitlines() if line.strip().startswith(prefixes)]
    return lines[-1] if lines else None


def finish(d: Path, rec: dict, body: str) -> None:
    if rec["kind"] == "owner":
        line = terminal_line(body, "OWNER_DONE ")
        if not line:
            return reject(d, rec, "worker_done 没有 OWNER_DONE 行")
        try:
            driver.record(d, rec["key"], json.loads(line.split(" ", 1)[1]))
        except (ValueError, KeyError) as error:
            return reject(d, rec, f"Driver 拒收回执：{error}")
    else:
        tag = "CHILD" if rec["kind"] == "child" else "MAP"
        line = terminal_line(body, f"{tag}_DONE ", f"{tag}_BLOCKED ")
        if not line or line.startswith(f"{tag}_BLOCKED "):
            return reject(d, rec, line or f"worker_done 没有 {tag}_DONE 行")
    save(d, {**rec, "state": "done"})
    try:
        orca("orchestration", "worker-release", "--dispatch", rec["dispatch_id"])
    except RuntimeError as error:
        save(d, {**rec, "state": "done", "release_error": str(error)})


def consume(d: Path, messages) -> None:
    live = {r["dispatch_id"]: r for r in records(d).values() if r["state"] == "running"}
    for message in (m for m in messages if m.get("type") == "worker_done"):
        rec = live.pop((message.get("payload") or {}).get("dispatchId"), None)
        if rec:
            finish(d, rec, message.get("body"))
