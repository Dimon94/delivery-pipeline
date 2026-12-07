---
name: delivery-pipeline-orca
description: 在 Orca 内由 bot 或终端会话当 coordinator，用 Orca 原生 worker 启动、唤醒与释放推进交付编排的 transport 壳。
disable-model-invocation: true
---

# Delivery Pipeline（Orca 壳）

本 skill 是 `../delivery-pipeline/SKILL.md` 核心链路的 transport 壳。先完整读取 canonical 主干的
Run 循环；本文件只声明哪些 Action 由本壳程序执行。执行状态（Run/Task/Dispatch、worker 存活、重试链、
自动释放）归 Orca；lane registry 只记业务状态和 `orca.dispatch_id`。

Epic 输入按 `../delivery-pipeline/references/epic-scheduling.md` 从 Issue 恢复各 MMF，使用本壳派发和等待终态。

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

完成标准：Driver 输出 `done`；Orca worker 已释放，Execution Worktree、registry 与 Integration branch 一致，
其余完成标准沿用 canonical 主干。

## References

- `scripts/driver_run.py`：Driver run 循环与 Orca dispatch / wake / closeout 执行器。
- `assets/ORCA_ROLE_DISPATCH_PACKET.md`：worker packet 模板。
