# Orca Role Dispatch Packet

派发与终态使用 `../../delivery-pipeline/references/lane-registry.md` §轻量交接的固定模板。
`scripts/driver_run.py` 把渲染后的 packet 作为 `orchestration worker-start --spec-file` 交给 Orca worker；
模型、effort 与 worktree 由 Orca 原生启动参数承载，packet 不重复。

## Worker 执行

从本节进入；公共合同只读 lane-registry 的 Worker 共同行为与终态行，完整 owner 另读。
commit 加载 gate-state-machine 的实施前置检查。

1. 先对齐现场：`git branch --show-current` 等于 packet 的分支，HEAD 等于 base，worktree clean。任一不符即 blocked。
2. 本 lane 的工作由 worker 亲自完成；需要更多并行时在终态原因写明，由 coordinator 决定。
3. 只有用户能回答的问题，用 `orca orchestration ask` 提出并等待；不要猜。
4. API 400/5xx/网络错误按原重试继续；402 额度错误停止，回传 blocked 与原错误工件。output_mode 不符停止写入。
5. completed 或 blocked 都按 Orca 注入的 worker 说明发 `worker_done`（`orca orchestration send --type worker_done`），
   正文单独一行写 lane-registry §终态行（以 `LANE_DONE <lane_id> ` 开头）；Driver 只认这一行。
