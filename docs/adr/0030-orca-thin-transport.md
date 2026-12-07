# ADR-0030: Orca 壳改为薄 transport，执行状态归 Orca 原生

**Status:** Accepted
**Date:** 2026-12-07
**Decider:** User (Dimon；会话确认「按推荐执行」)
**Supersedes:** ADR-0009 决策 2、5、6 中的 preflight 与分阶段原生实现部分

## Context

旧 `delivery-pipeline-orca` 约 9k 行 Python，自己实现了 Orca 1.4 已原生提供的 Run/Task/Dispatch、
worker 生命周期、恢复与释放。483 份 lane registry 的 `orca` 槽全部为空，#124–#126 试点均阻塞，
入口从未完成一次真实交付。Orca 1.4.294 提供 `worker-start`、`worker_done` 唤醒、`ask`、
`gate-create`、`--retry-of` 重试链熔断和完成后自动释放。

## Decision

1. coordinator 是 Orca 终端或 Orca bot 会话；Orca 负责调度 harness（codex、claude 等）执行。
   本壳不复制 Run/Task/Dispatch 状态；lane registry 只记业务状态和 `orca.dispatch_id`。
2. 壳只有 `scripts/driver_run.py` 一个执行器入口，对接 ADR-0026 Driver：
   `dispatch` 用 `orca worktree create` 建 Execution Worktree，再 `worker-start`；
   `wake` 按 `payload.dispatchId` 把 `worker_done` 的 `LANE_DONE` 行交回 Driver；
   `closeout` 在 core 收口后 `worker-release`。review / verdict lane 交回 coordinator。
3. 删除 preflight、自建恢复、provider mutation、remote publication、browser gate 与 native replacement
   代码。沉默或无法验证的 worker 不自动恢复，交用户；重试走 Orca 原生 `--retry-of`。
4. Execution Worktree 必须由 Orca 创建：直接 `git worktree add` 的树在 Orca 发现前
   `worker-start` 返回 `selector_not_found`（2026-12-07 实测）。
5. `herdr-autopilot` 不退役。它服务 T3 Code 这类没有原生调度的平台；只有 Orca 做本次深度改造。

## Consequences

- 2026-12-07 在 scratch 仓用 Orca 1.4.294 真机跑通：实现 lane 的 BLOCKED 与成功两条路径、fan-in
  cherry-pick、closeout，以及 testing lane 的 Orca 建树、consumed 与收口。review lane 与真实 Linear
  ticket 未在本次验证，状态 Unknown。
- `scripts/driver_run_check.py` 用假 orca 固定三个执行器的行为；消融 dispatch 过滤或 `--from` 会失败。
- Orca 升级改变 CLI 回执字段时，本壳失败即停（fail-close），不回落 Herdr。
