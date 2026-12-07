# Herdr Configured Role Dispatch Packet

派发与终态使用 `../../delivery-pipeline/references/lane-registry.md` §轻量交接的
固定模板。仅展开当前分支，输入省略不适用项；本壳只追加两个 transport 字段：

```text
Coordinator pane：<session/workspace/tab/pane>
Worker pane：<session/workspace/tab/pane>
```

coordinator 从 version 5 配置冻结 agent/model/effort、implementation mode/source 与阶段计划，
写入原 registry 后再启动。公共模板的输入引用冻结计划、实施前置证据；Review 时补 scope、
fixed point、两轴配置与 preflight 路径。用户在 pane 换模时记录实际证据，继续按交付验收。

## Worker 执行

从本节进入；公共合同只读 lane-registry 的 Worker 共同行为与终态行，完整 owner 另读。
commit 加载 gate-state-machine 的实施前置检查；Review 和设备分支在适用时再读。

1. 执行公共模板的 Worker 共同行为；只在已核验的 Execution Worktree 写入。
   JS commit 提交前运行 `pnpm install --frozen-lockfile`；assets 变更加对应 app 的 asset-inventory。
2. verdict lane 的双轴 review 由 worker 按 resolved code-review owner 执行；调用前读取
   `../../delivery-pipeline/references/code-review-evidence-preflight.md`，fixed point 为 map registry
   base；preflight bundle 完成前不派生 Standards/Spec 子审查。commit lane 不跑 review。
3. API 400/5xx/网络错误按原重试继续；402 额度错误停止，回传 blocked 与原错误工件。
   output_mode 不符停止写入；运行中 model/effort 变化记录来源，不替用户切换配置。
5. completed 或 blocked 都只输出 lane-registry §终态行；dispatch 挂的 watcher 据此唤醒 coordinator。

## Integration lane（merger）

merger lane 的输入只列待收口 lane_id。worker 在 Map Integration Worktree 按
`../../delivery-pipeline/references/frontier-lanes.md` §Terminal Fan-in 第 2 步逐条收口，
再输出 `LANE_DONE <lane_id> <integration HEAD>`。

## 整体评审修复

按原 FIX 报告与 Spec 在独立 Execution Worktree 修复并提交。反例、完整测试和项目 CI 检查通过后，
确认集成树干净且 HEAD 仍等于已审 SHA，再把修复提交 fast-forward 到指定 Map Integration Worktree。
读回集成 HEAD 并保存证据，输出 `LANE_DONE <lane_id> <integration HEAD>`。若无法关闭阻断项，或集成树
现场不符，保存诊断证据并输出 `LANE_DONE <lane_id> BLOCKED REVIEW_EXHAUSTED <原因与证据路径>`。
遵守原 Review Budget，本 lane 负责修复与复验。

## 设备与构建分支

设备/截图/构建 lane 的输入引用本节；其他 lane 不复制：截图、二进制和 dump 只落盘，视觉
对照交人检；逐页截图每 3–4 页保存 commit。大 JSON 定位修改；adb/logcat/构建输出截断到
200 行以内，构建用后台与轮询。每次 adb input 前核目标包在前台，抢占或不符停止并报告 STOLEN。
