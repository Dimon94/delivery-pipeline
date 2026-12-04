# T3Code Configured Role Dispatch Packet

派发与终态使用 `../../delivery-pipeline/references/lane-registry.md` §轻量交接的
固定模板。仅展开当前分支，输入省略不适用项；本壳只追加 transport 字段：

```text
Coordinator thread：<coordinator_thread_id>（<coordinator_provider>）
Worker target：<provider_instance_id> / <model> / <effort_option>=<effort_value>
Base：<base_sha>；分支 <prefix>issue-<coordinate> | detached
目标仓覆盖：<registry target_override> | none
```

packet 全文作为 `delegate_task` 的 `task`；Worker 合同指向本文件绝对路径，读取 §Worker 执行。
Review 时公共模板的输入补 scope、fixed point、两轴配置与 preflight 路径。

## Worker 执行

从本节进入；公共合同只读 lane-registry 的 Worker 共同行为与终态行，完整 owner 另读。
commit 加载 gate-state-machine 的实施前置检查；Review 分支在适用时再读。

0. `目标仓覆盖` 不是 `none` 时先读该小节：它列出的条目是用户授权，优先于目标仓库 AGENTS.md 的冲突条目；
   未列出的条目照目标仓库规则执行。
1. 先对齐 T3 给的 worktree，再执行 Worker 共同行为：
   - 记录 `git branch --show-current` 作为 T3 初始分支。
   - commit mode：`git switch -c <prefix>issue-<coordinate> <base_sha>`；其他 mode：
     `git switch --detach <base_sha>`。
   - 读回 HEAD 等于 `base_sha`、worktree clean、`git rev-parse --git-common-dir` 等于 Source repo。
     任一不符即 blocked。
2. verdict lane 的 required-axis review 由 worker 按 resolved code-review owner 执行；调用前读取
   `../../delivery-pipeline/references/code-review-evidence-preflight.md`，fixed point 为 map registry
   base；preflight bundle 完成前不派生 Standards/Spec 子审查。commit lane 不跑 review。子审查用宿主原生 subagent，本轮内同步完成、只读同一 bundle。
   本 lane 的其余工作由 worker 亲自完成；需要更多并行时在终态原因写明，由 coordinator 决定。
3. 只有用户能回答的问题，用宿主提问机制提出并等待；T3 会唤醒 coordinator 转交用户。
4. API 400/5xx/网络错误按原重试继续；402 额度错误停止，回传 blocked 与原错误工件。
   output_mode 不符停止写入。
5. completed 或 blocked 的最终回复是 lane-registry §终态行，其后一行 `现场：<T3 初始分支>`。coordinator 经 T3 完成唤醒读取该回复。


## Whole-change 冻结计划

正式 review 通过 `../scripts/review_dispatch.py` 与 `native_host.js::runReviewDispatch`。
输入 `review_packet.review_plan` 和 `owner_calls` 原样消费；resolved owner 只携带
name、absolute path、invocation_label。不得在 owner 内重读配置或重选模型。
只执行 required_axes；spec-only 的 standards 选择仅启动 lane，不执行 standards。
每轴保存完整 findings 与原生 thread_id/run_id，交 coordinator `fan_in` 独立读取
recentRuns。父线程 model、请求 options、lane receipt 均不是逐轴 executed 证据。
本机 schema 无 applied effort 字段，记录 Unknown；known 部分冲突也须 REVIEW_BLOCKED。
取消/响应丢失保留原 intent/receipt；不得换候选、补发或为了补身份重跑已完成轴。

coordinator 将 `fan_in` 返回的整体结论 `PASS`、`FIX` 或 `REVIEW_BLOCKED` 原样写作 verdict 文件的
首个非空行，报告正文写在其后，再用该文件路径向 Driver 交回 `LANE_DONE`。
