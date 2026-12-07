---
name: delivery-pipeline-orca
description: 在 Orca 内由 bot 或终端会话当 coordinator，用 Orca 原生 worker 启动、唤醒与释放推进交付编排的 transport 壳。
disable-model-invocation: true
---

# Delivery Pipeline（Orca 壳）

本 skill 是 `../delivery-pipeline/SKILL.md` 核心链路的 transport 壳。先完整读取 canonical 主干的
Run 循环；本文件只声明哪些 Action 由本壳程序执行。执行状态（Run/Task/Dispatch、worker 存活、重试链、
自动释放）归 Orca；lane registry 只记业务状态和 `orca.dispatch_id`。

入口按票型选目录，之后都是同一个 run 循环：

- 地图（`wayfinder:map`）、Spec 或多 ticket 票：按 canonical 初始化 map 目录（`driver.py init <map 目录> <票号>`），
  Driver 从票面已具备的 gate 继续。
- Epic：按 `../delivery-pipeline/references/epic-scheduling.md` §建立或恢复 建候选表，写入 Epic 目录的
  `epic.json`（`{"epic": <票号>, "candidates": [{"mmf", "blocked_by"}]}`）；每个 MMF 由一个 map coordinator
  worker 在 `<Epic 目录>/maps/<MMF>` 推进。

模型与 harness 一律取 `delivery-pipeline-setup` 写的 `model-roles.json`：owner 与 map coordinator 用规划任务类型，
地图子票用与其标签同名的任务类型，未配置时 grilling/prototype 用 design、其余用规划任务类型。

## Run 循环

1. coordinator 是当前 Orca 终端或 Orca bot 会话，必须带 `ORCA_TERMINAL_HANDLE`。记录
   `coordinator_runtime: orca-terminal`、`dispatch_runtime: orca`。每次唤醒调
   `scripts/driver_run.py run <map 目录>`：退出 0 结束本轮；退出 10 执行打印的一行 Action，按 canonical
   用 `driver.py record` 交回后再调 run。
2. `dispatch` 由本壳程序执行（review 与 verdict lane 除外，交回 coordinator）：用 `orca worktree create`
   从 Integration HEAD 建 Execution Worktree（分支 `<integration_branch>--<lane>`，已存在则复用），按 `model-roles.json` 冻结 agent/model/effort，
   写 registry 意图，再 `orca orchestration worker-start --from <本终端> --worktree path:<树>`。启动失败写
   `setup_blocked` 并交回。packet 用 `assets/ORCA_ROLE_DISPATCH_PACKET.md`。
3. Orca 用 `worker_done` 唤醒 coordinator，不轮询。被唤醒后调 `scripts/driver_run.py wake <map 目录>`：
   程序按 `payload.dispatchId` 把消息里的 `LANE_DONE` 行交回 Driver，再继续 run。
4. Worker 提问走 `orca orchestration ask`；需要用户裁决的停顿用 `orca orchestration gate-create`。
   重试同一 Task 用 `worker-start --retry-of <dispatch>`；Orca 对同一重试链连续 3 次启动失败自动熔断。
   沉默或无法验证的 worker 不授权自动恢复，交用户。
5. `closeout` 由本壳执行：core 收口（删树删分支）成功后对该 lane 的 dispatch 调 `worker-release`；
   失败回 `close_pending`。
6. `invoke_owner` 由本壳执行，规划 worker 在本 coordinator 的工作区运行并保持打开，便于用户直接对话：
   - `discovery` gate：读地图子票与 blockedBy 关系，阻塞全部关闭的子票按 `dispatch.parallel` 并发派发；
     子票由 worker 自己写 resolution 并关闭，Linear 读回全部关闭后 gate 记为地图 URL。
   - 其他 gate：一个 owner worker 执行 owner skill，`OWNER_DONE` 回执经 wake 写入 Driver。
   - Epic 的 `open_map`：一个 map coordinator worker，`MAP_DONE` 后解锁被它阻塞的 MMF。
   规划 lane 状态在 `<目录>/planning/`。run 输出带 `planning_blocked` 时，逐条处理被拒的 lane（读 worker 输出、
   向用户确认），处理后删除对应记录文件即可重新派发。`handoff_epic` 与 review lane 仍交回 coordinator。

完成标准：Driver 输出 `done`（Epic 为每个 MMF 收到 `MAP_DONE`）；Orca worker 已释放，Execution Worktree、registry 与 Integration branch 一致，
其余完成标准沿用 canonical 主干。

## References

- `scripts/driver_run.py`：Driver run 循环与 Orca dispatch / wake / closeout 执行器。
- `scripts/planning.py`：规划 lane（owner、地图子票 frontier、Epic map coordinator）。
- `assets/ORCA_ROLE_DISPATCH_PACKET.md`：实施 worker packet 模板。
- `assets/ORCA_PLANNING_PACKET.md`：规划 worker 合同。
