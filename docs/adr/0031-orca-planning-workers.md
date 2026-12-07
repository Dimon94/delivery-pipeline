# ADR-0031: Orca 壳把规划 gate 派给 Orca worker

**Status:** Accepted
**Date:** 2026-12-07
**Decider:** User (Dimon；会话要求 Orca 壳自动派发与调度 `wayfinder:map`、Epic、Spec、多 ticket 票)
**Extends:** ADR-0030

## Context

ADR-0030 的 Orca 壳只执行 `dispatch` 与 `closeout`。Driver 的规划 Action（`invoke_owner` 各 gate、Epic 的
`open_map`）全部交回 coordinator，由 coordinator 会话自己执行 owner skill。地图票（如 DD-706）有多张
互相阻塞的子票，Epic 有多个 MMF，串行在一个会话里跑既慢，也让 coordinator 的上下文承载全部规划细节。
模型选择本应来自 `delivery-pipeline-setup` 的 `model-roles.json`，但 coordinator 自己执行时用的是会话模型。

## Decision

1. `invoke_owner` 由壳执行（`scripts/planning.py`），worker 用 `worker-start --worktree current --keep-open`
   在 coordinator 工作区运行，保持打开以便用户直接参与 grilling、prototype 等 HITL 工作。
2. `discovery` gate 是程序化 frontier：读地图的 Linear 子票与 `blockedBy` 关系，阻塞全部关闭（completed /
   canceled）的子票按 `dispatch.parallel` 并发派发。子票 worker 自己写 resolution 评论并关闭票。
   完成以 Linear 读回为准：worker 报 `CHILD_DONE` 而票未关闭即 rejected。全部关闭时 gate 记为地图 URL。
   地图 gist 的汇总更新交给后续 to-spec owner，不在 frontier 里写。
3. 其他 gate（to-spec、to-tickets、to-epic、publish）各起一个 owner worker，回执用 `OWNER_DONE <JSON>`，
   wake 经 `driver.record` 写入，Driver 的回执校验不变。
4. Epic 用独立目录 `epic.json` 承载 coordinator 按 epic-scheduling 建好的候选表；`open_map` 为每个已解锁
   MMF 起一个 map coordinator worker，它在 `<Epic 目录>/maps/<MMF>` 跑同一个 run 循环，`MAP_DONE` 视为该
   map closed。`handoff_epic` 需要判断，仍交回 coordinator。
5. 模型：owner 与 map coordinator 用 `resolve_planning_task`；子票用与其 `wayfinder:` 标签同名的任务类型，
   未配置时 grilling/prototype 用 `design`、其余用规划任务类型。壳不带内置模型默认。
6. 每条规划 lane 一份 `<目录>/planning/<key>.json`，只记 key、kind、dispatch_id 与 running|done|rejected。
   rejected 交回 coordinator（run 输出 `planning_blocked`，退出 10）；删除记录文件即允许重新派发。
   worker 存活、重试链与释放仍归 Orca。

## Consequences

- 地图、Spec、多 ticket 与 Epic 票都从 run 循环推进；coordinator 只在 rejected、判断类 Action 与 review 时介入。
- review lane 仍交回 coordinator，留待后续切片。
- Unknown：Orca worker 内部再 `worker-start`（嵌套 map coordinator）的行为未经真实 Orca 验证；
  `planning_check.py` 只在假 orca 下覆盖调度与回执。真实地图票（DD-709 候选）E2E 待跑。
