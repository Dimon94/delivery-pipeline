# Orca dispatch 与本地 worker 合同

本文件是 Orca 入口的本地 worker 操作合同。它只适配原生 lifecycle，不复制共享 registry、worker policy、terminal lifecycle 或项目 fan-in 状态机。

## 操作顺序

1. 首次为 Map 派发前，按当前 native guide 回查并绑定唯一 Map Run。已有 `run_id` 则读回复用。
   缺 Run 且已确认无先前 intent 时，先记创建意图，以 `run-create --objective` 绑定 Map Issue 坐标，
   保存 native receipt／request ID，再经 `bind_map_run` 读回。结果不明时恢复原请求。
   `task-create` 与 `worker-start` 使用同一 `--run`。
2. coordinator 按当前 gate 读取 lane、owner 三字段、output mode、冻结配置、Integration HEAD 和权限。
   实施 lane 读已通过的 implementation gate 与 review fixed point。Epic 的 Spec／tickets 规划用
   `planning/artifact`，以已读回的 Map、该阶段输入和 Integration HEAD 为启动证据。
3. 沿 #121 的共享 overlay 先写 `task-create` intent；创建真实 Task 后写回 Task/Run readback。随后写 Dispatch intent，再执行原生 `orchestration worker-start`。无依赖 fan-out 允许 `worker-start --spec` 一次调用合并 Task 创建与 Dispatch 启动：overlay 落一次合并 intent，`--spec` receipt 返回后一次写回 Task/Run/Dispatch readback（bind_lane_task + bind_attempt）；有依赖的 planned fan-out 仍走 `task-create --deps` + `worker-start --task`。
4. `worker-start` 必须绑定 `--task`、冻结 Integration HEAD 的显式 base、明确 worker name/selector、共享 policy 的 agent 与 setup policy。Source Worktree 不切 branch。launch transport 按 agent 能力二选一（见下节）。

以上步骤描述一条 lane；多 lane 批的段级编排见「批级并发序列」。

## 批级并发序列

并发只跨 lane；lane 内仍按上方「操作顺序」逐步执行，每步的 readback 与隔离纪律不变。

1. **批级前置（唯一串行段）**：各 Map 当前 gate 的证据读回（上节步骤 2，同 Map 同阶段共用）与共享
   overlay 的全部写入（task-create intent、Task/Run readback 写回、Dispatch intent、
   settlement record）。overlay 单写者：同一时刻只进行一个 overlay 写入与 readback 往返。
2. **并发段 A（native 只读 readback）**：各 lane 的 receipt 解析、worker-show、terminal
   read 等只读 readback 跨 lane 并发执行。
3. **并发段 B（native mutation）**：各 lane 的 worker-start / worktree create / terminal
   操作跨 lane 并发。version-matched orchestration guide 的 canonical loop 即「先启完整
   wave 再等待」，该 guide 段落是并发 mutation 的 capability 证据（ADR-0009 纪律）；
   固定的 guide 不含 wave 范式时保持串行 mutation。并发启动后仍逐 lane 完成双 source
   readback，任一对不上即按单 lane 失败隔离处理。
4. **单 lane 失败隔离**：任一 lane 在并发段失败只写该 lane 的 `blocked` 证据并沿
   `orca-recovery.md` 处理；其余 lane 继续，不回滚整批。

依赖与波次：planned fan-out 用 `task-create --deps` 只编码真实依赖；每波 fan-in 后以 native
`task-list --ready --brief --json` 作为 ready frontier 的外置记忆决定下一波，coordinator 不凭
会话记忆重算。

## Launch transport

model/effort 的传递有两条原生链路，按目标 agent 的 launch-preference 能力选择；二者不得混用：

- **`launch-preferences`**（Claude/Codex/Cursor）：`worker-start --worktree new-child --base-branch <Integration HEAD> --agent <id> --model <model> --effort <effort>`。receipt 的 `launch.requested` 与 worker-show 的 `startOptions.launch.effective` 均携带非空 agent/model/effort，必须分别与声明一致。
- **`agent-argv`**（pi 及任何被 `worker-start` 原生拒绝 launch-time model selection 的 agent，native 错误 `Agent <id> does not support launch-time model selection`）：`--terminal` 与 worktree creation flags 不兼容，顺序改为——
  1. `orca worktree create --name <worker> --base-branch <Integration HEAD>`（不带 `--agent`，setup policy 按共享 policy）；此时 Orca 物化一个兜底 shell tab；
  2. `terminal list` 确认该 tab 是 unused shell（唯一终端、无命令运行；repo default-terminal 配置可能物化其他 tab，非 unused shell 时改用 `terminal create --command` 另起终端），然后 `terminal send --enter` 直接复用它，把共享 model_config 的冻结 argv 打进去（pi 为 `pi --approve --model <model> --thinking <effort>`，与 Herdr 主干同一 argv，不引入第二套映射）；send 附 `--wait-submit` 取 durable request ID 提交证明（queued 语义不变，shell 未就绪也不丢输入，已实测），随后 `terminal wait --for tui-idle` 等 agent TUI 就绪，代替 poll `terminal read`；另起终端时必须当场 `terminal close --terminal <兜底 shell handle> --tab` 关闭未复用的兜底 shell——它不进 registry、不被 worker-release 覆盖，留着即成无主空 tab；
  3. `orca orchestration worker-start --task <task_id> --terminal <handle> --worktree <新 worktree>`。

  该路径 receipt/readback 的 `launch.requested`/`effective` 字段按设计全部为 `null`（Orca 未做 launch-time model selection），**不是缺口**；model/effort 的 effective 证据是 worker 终端的原生读回（`terminal read` 状态行，pi 形如 `glm-5.3-flash[low]` / `thinking low`）。声明的 requested=冻结计划、effective=终端读回，两者必须逐字段一致；`terminal_source` 必须绑定 Dispatch 的 terminal handle 且文本包含 effective model id 与 effort。
4. 原生 receipt/readback 缺任一 Run/Task/Dispatch、requested/effective launch、terminal、Execution Worktree path/branch/base/HEAD、selector 或 execution host 时，保持 blocked，不猜坐标、不重建资源。
5. 将完整 startup success/failure 与上述坐标沿 `registry_overlay.py` 写入同一 lane row；写前必须核对 lane Run/Task，首个与 retry attempt index 来自已持久身份并与 native `retryOfDispatchId` 相符。写后精确 readback，再把控制权交给 worker。worker_done 只作为唤醒，不是项目完成证据。

retry/startup 前先走 [`orca-recovery.md`](orca-recovery.md) 的 `recovery.py` 门禁，证明原 attempt
failed/stopped、旧 writer 已退出、原生 circuit-break 未触发；仍用同 Task，不以新 Run 绕过。
response lost 先 request-show，重启沿原 registry 身份；该门禁不替代下面的 startup readback。

## Receipt/readback 最小字段

```json
{
  "run_id": "<native Run>",
  "task_id": "<native Task>",
  "dispatch_id": "<native Dispatch>",
  "terminal_handle": "<native terminal>",
  "worktree_selector": "<native selector>",
  "execution_host": "<native host>",
  "previous_attempt": null,
  "source": {"path": "<absolute user worktree>", "branch": "<unchanged branch>", "head": "<unchanged HEAD>", "base": "<source base or explicit Unknown>", "selector": "<native source selector>", "host": "<native source host>", "dirty_fingerprint": "<unchanged>"},
  "integration_worktree": {"path": "<absolute map worktree>", "branch": "<map branch>", "head": "<Integration HEAD>", "base": "<Integration HEAD>", "selector": "<native integration selector>", "host": "<native integration host>", "dirty_fingerprint": "<integration readback>"},
  "execution_worktree": {"path": "<absolute child>", "branch": "<isolated branch>", "head": "<Integration HEAD>", "base": "<Integration HEAD>", "selector": "<native execution selector>", "host": "<native execution host>", "dirty_fingerprint": "<execution readback>"},
  "launch": {"transport": "launch-preferences | agent-argv", "requested": {"agent": "<shared policy>", "model": "<shared model>", "effort": "<shared effort>"}, "effective": {"agent": "<native readback>", "model": "<native readback>", "effort": "<native readback>"}, "terminal_source": "<agent-argv 专用：worker 终端 readback 绝对路径>"},
  "setup": {"requested": "<policy>", "effective": "<native readback>", "requested_source": "<worker-start receipt>", "effective_source": "<worker-show readback>"}
}
```

`requested` 必须解析自 `worker-start` receipt，`effective` 必须解析自另一份 `worker-show` readback；launch 与 setup 两组 requested/effective 都必须分别核对独立 native 字段，两者提供不同的可读绝对证据路径，helper 同时核对 Run/Task/Dispatch、native mutation request ID 与 retry previous attempt chain。参数回显或 caller 重复声明不能充当实际 model/effort/setup 证据。identity mismatch、Unknown、missing native capability 或 execution host 不匹配均 fail closed。

`launch-preferences` 下 helper 额外核对 receipt/worker-show 的 native launch 字段与声明逐字段一致；`agent-argv` 下 native launch 字段必须全部为 null（证明 Orca 未做 launch-time model selection），并额外要求 `terminal_source`：原生 `terminal read` readback，其 handle 绑定 Dispatch terminal、文本包含 effective model id 与 effort（pi 状态行 `[effort]` 或 `thinking <effort>`）。这是 ADR-0009 证据纪律在 pi launch 上的具体化，不是放宽。

## FIFO wait/ack 与 settlement

使用 version-matched orchestration reference 的：

```bash
orca orchestration check --run <run_id> --wait --types 'worker_done,escalation,question' --timeout-ms <bounded> --json
```

**唤醒责任在发送方**：当前 runtime 不会把到达的 orchestration 消息注入 coordinator 终端，`check --wait`
只是有界等待、回合结束即失效（iCaCal map 实证：5 条 worker_done 在 inbox 躺了 1-2 小时无人结算，直到
用户手动戳 coordinator）。因此 worker packet 必须携带 `coordinator_terminal_handle`，且 worker 每次向
coordinator `orchestration send`（worker_done/escalation/question/reply）后必须紧跟一次
`orca terminal send --terminal <coordinator_terminal_handle> --enter --text '<lane_id> <信号类型>，请结算'`。
nudge 只负责唤醒，事实仍以 orchestration 消息与 registry 为准；nudge 发送失败不撤回已入 inbox 的消息，
worker 须在汇报中注明失败。多个 worker 的重复 nudge 在 coordinator 侧天然去重（一次回合处理完整 inbox）。

空 wait（`check --wait` 超时返回空 batch）是 checkpoint 不是失败。连续 3 次空 wait 后用 native
`worker-list --include-remote --json` 枚举，按每行 `projection.attention` 与 `projection.nextAction`
字面 argv 行动；`nextAction` 为 `none` 时读 `liveness.reason` 并继续 `check --wait`。liveness
判定分层：`worker-list` 的 `projection.liveness` 是 fleet verdict，`worker-show` 的
`observation.status` 只是 PTY liveness；`exited` 等正面退出证据才允许沿 `orca-recovery.md` 走
stop/abandon/retry，`unverifiable` 一律视为缺席、保留现场。单 lane 的处理不阻塞其余 lane 的
wait/ack。

`check` 的 `deliveryId` 标识整批 Delivery，`messages` 才是其中有序的完整 batch；不能把每条 message 伪建模成一个 Delivery。完整 batch 可以包含多个 worker 的消息，因此 caller 必须提供当前 Run 内由 native `worker-list` 读回的 Task/Dispatch/terminal bindings；每条 message 按 sender terminal 或原生 `dispatch:<id>` 唯一绑定对应 Dispatch，`worker_done` payload 还须精确匹配该 Task/Dispatch。每次返回先按顺序处理完整 batch：

- 通过共享 overlay 的通用 `mutation`/`observation` 字段记录本次 Delivery/完整 message IDs、Task/Dispatch、fan-in、terminal ownership 与下一步决策的 repo 外 readback 引用；完整细节保留在原生 JSON artifact，不扩展第二套 registry schema；
- question message 的 readback 口径是持久化 + overlay 标记 `awaiting_human` + 移交人工；人工答复在 FIFO 之外到达，等待答复不阻塞同批其他 message 的 readback 与整批 ack；
- 精确 readback 写入成功后，才 `check --ack <delivery_id>`；未 ack 消息不可跳过、不可伪消费；
- ack 后解析 ack receipt 的 `acknowledged` 与 native mutation request ID，再用 `worker-list --run <run_id> --json` 的独立 JSON readback 核验 worker/dispatch/terminal/resource 状态；PTY observation 只能补充，不能覆盖 fleet verdict；
- 明确下一步 `reuse`、`retain` 或 `release`。settled/reclaimable 不直接写成 project lane integrated/closed；该结果仅保留在 settlement readback，等待项目 fan-in。

startup 任一失败也必须先完整 readback 后交接；Unknown 保留现场。重复 Delivery 或 coordinator 重启时，先 readback 稳定身份和既有 overlay；fan-in 按每条 worker_done 的 Task/Dispatch 独立去重，即使新 Delivery 重复报告已 fan-in attempt 也不能再次进入 Integration，但完整持久化 readback 后仍 ack 当前 Delivery；禁止新建 active writer。

## Execution Worktree 与 cleanup

Execution Worktree 只能从冻结的 Integration HEAD 建立。成功后需分别回读 Source Worktree 前后快照、Map Integration Worktree path/branch/HEAD，以及 Execution Worktree path/branch/base/HEAD/selector/host；Source Worktree 保持原 branch、HEAD 与 dirty 状态不变，三者不得混作同一坐标。

项目 integration/testing/review 和 output-mode gate 完成后，按顺序执行 native `worker-release`、archive/ownership readback、`worktree rm`。`worker-release` 只释放 registry 登记的 Dispatch terminal；它永远不会关
user-taken-over / 无自有 terminal 的 Dispatch（返回 `retained`，这是 runtime 的保留设计，不是失败）——settlement 已核验时
`retained` 不阻塞 cleanup：记录 release receipt 后由 coordinator 显式 `terminal close --terminal <handle> --tab` 关闭该 worker terminal
（settlement 核验通过后 coordinator 拥有关闭权），并在 cleanup 请求的 `release.terminal_closed=True` 回填；只有 `release_unknown`、
身份冲突或 Unknown 才走 `close_pending`。release 后按 worktree selector `terminal list` 读回该 worktree 全部 terminal，残留者（含未复用的兜底 shell）逐一
`terminal close --terminal <handle> --tab` 并读回为空，再 `worktree rm`。任一 dirty、未集成、Unknown 或 cleanup failure 都保留
worktree 与恢复坐标并标记 `close_pending`；Orca release 不等于项目 lane closeout。

## 项目侧 fan-in / cleanup readback

`scripts/project_lifecycle.py` 是本壳唯一的项目侧（project-side）机械门禁。它接收 `worker_lifecycle.py` 的 settlement
readback（Run/Task/Dispatch、`worker_done`、`worker-list` fleet verdict、FIFO ack），并要求项目侧
review/Git/Integration evidence 后才返回可供既有 gate 消费的结果；返回始终是 `authority: false`、
`project_lane_transition: unchanged`，不把 `worker_done` 或 settled 直接变成 `integrated`、`consumed`
或 `closed`。

output mode 按共享合同处理：`commit` 必须绑定 Execution Base review、串行 cherry-pick 与 focused checks
的通过 readback；`artifact`、`checks`、`verdict` 必须 clean 且不携带 cherry-pick，成功目标为
`consumed`。Integration conflict 或 focused checks 失败保留现场，不回滚已经 integrated/consumed 的
结果。

integrated/consumed 不是 Orca worker 的停靠状态：同一次 fan-in 内立即发起 cleanup request。关闭 tracker
child、写 map 完成或派发下一 ready lane 前，必须已完成 cleanup readback（worker、worktree、branch 均不存在），
或已持久化 `close_pending` 与失败证据；不得静默留下已验收的 live worker。

lane `state` 只允许写 `lane-registry.md` 枚举内的值；自造状态（如 `delivered`）是 schema 违规，会让所有按枚举
触发的 cleanup 规则失效。写 map 完成、关闭 tracker child 或向用户报告交付前，必跑
`python3 scripts/lane_cleanup_audit.py --registry-dir <registry 目录>`：红（任何残留或非 canonical state）
即阻塞，沿 cleanup 顺序处理后重跑至全绿。该审计只读，是 cleanup 是否真实发生的最终判据。

cleanup request 的顺序必须精确为：项目 cleanup gate → `worker-release`（`retained(user_takeover/no_owned_resource)` 时
紧跟 coordinator 显式 `terminal close --tab` 并回填 `terminal_closed`）→ archive/output readback →
`worktree rm` → Git branch readback。任何 dirty、未集成、active writer、archive 不全、branch 残留、
身份冲突或 Unknown 都只返回可恢复的 `close_pending`；retry 只沿已完成步骤前缀继续，成功后仍须由
coordinator 在清理 readback 后经 `registry_overlay.py` 的 `record_state` 落写项目 resolution 与 `closed`（绕过
record_state 手写 state 视为违规），并完成 git branch readback。重复 closed cleanup 只返回
`deduplicated`，不重做 mutation。

## Whole-change review 候选与执行证据（M3）

沿本入口的 Map Integration → testing → whole-change review 操作，先运行
`scripts/review_dispatch.py prepare <request.json>`，通过后由 Root 使用同一请求执行
`freeze`。两者不启动 Task/Dispatch/session；freeze 仅在唯一 Registry 用
`reserve_review` 占原 request 并将同一 ReviewPlan/owner_calls 写进既有 packet。
Root 核验原生 provenance 后，才沿上方既有 `task-create`/`worker-start` 和
`registry_overlay.record_mutation` 写 intent、执行一次、保存原 receipt；不得从
preflight-ready 推出原生已执行。响应丢失、失败或取消后只运行 `recover`，保留
原 Task/Dispatch/intent/receipt，Unknown 不重发，不自动下一候选。

request 字段：`config`/`evidence` 绝对文件路径、`implementation_registries` 完整贡献
Registry 路径数组、`fixed_point`（Map base）、`base`/`head`（已验证 fixed point）、
`round`、`request_id`、`required_axes`、`registry`、`lane`、`work_item`、`worktree`、
`branch`、`map`、`packet`（既有 packet 绝对路径）、`preflight`（本壳原有完整请求）。
后轮增加原 `ledger`，可选 `previous_review_registry` 和真实 diff 导出的
`interface_changed`/`dependencies_changed`。所选 lane 的 agent_readback 随原 preflight
请求核验；owner 必须是 resolved code-review 的 name/absolute SKILL.md/invocation label。
不读 implementation review 格，不启用逐票 review。prepare_round 决定 required axes，
spec-only 仍选 standards lane，但 owner_calls 只派 spec。

候选采集调用固定 Orca 安装内原生 `checkAgentLaunchModelPreferences` 与精确 catalog
成员检查，保留每个模块 hash；只证明静态参数兼容，还须当前 ProbeEvidence 与本壳原生
runtime preflight。缺 binary、模块、精确 catalog 成员或未知 launch transport 是 Unknown，
不能作为 unavailable 跳过；原生精确参数拒绝才是正面 unavailable。

Pi `agent-argv` 不钉 Orca 或 Pi 版本号（Harness 会持续升级）：固定 executable 的版本必须与
Info.plist 一致（同源核对）；同一 CLI 的完整 guide 与 worktree create / terminal send / worker-start
help 必须有既有 terminal/worktree 链合同，App 原生 TUI 配置必须明确 Pi 的 argv transport。
再调用 setup 共用的当前安装 Pi 纯 parser/model resolution/thinking clamp 采集，精确请求
必须原值通过；模型 metadata 单独不放行。共用 owner 不含 Herdr transport 判断。
缺工具、模块、原生接口、精确模型或 transport 来源仍为 Unknown；clamp/remap 为 unavailable。
保存当前来源 hash、原生命令、request、完整有序池与位置的 evidence id；来源采集中变化拒绝。
这仅是静态兼容，完整 host/runtime/terminal/owner preflight 仍由原入口执行；启动、auth、
network、quota、执行和实际身份均 Unknown。其他 agent-argv 不扩展，不借 DD418、旧 Task/Run、
Herdr 或 Codex App 成功文件授权。

resolved code-review owner 只消费冻结 `owner_calls`，各轴独立保存完整 findings。
`review_dispatch.py execution <request.json>` 输入为 `{ledger, data}`；data 沿 canonical
review_gate 的 round/axes/p2_issues/review_packet/native_readbacks 合同。逐轴 executed
必须来自该轴原生 readback，applied_effort 单独读回；没有则 null。启动 requested、
effective 参数或静态 preflight 不能复制为 executed。known 部分冲突也 REVIEW_BLOCKED，
完整 findings 保留，不换模型重跑；Review Budget 原样。恢复请求为
`{registry, lane, request_id, ledger?}`，只读返回原计划、orca intent/receipt 和原账本结果。

将 `execution` 返回的 JSON 字符串值 `PASS`、`FIX` 或 `REVIEW_BLOCKED` 原样写作 verdict 文件的
首个非空行，报告正文写在其后，再用该文件路径交回 `LANE_DONE`。
