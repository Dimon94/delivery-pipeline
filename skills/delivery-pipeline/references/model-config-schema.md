# 模型配置 Schema（CLI version 11（兼容 6、7、8、9、10）/ App version 5）

本文件是 worker 模型配置的唯一定义点，核心链路与各 transport 壳共用同一份格式。
各 transport 的调度逻辑在其壳内实现，配置 schema 只有这一份。

## 配置实例

同一份 schema 可有多个文件实例，每个 runtime 一个。实例清单与写入职责由
`delivery-pipeline-setup` 维护；本文件不枚举实例路径。

skill 与 reference 不提供默认 agent/model/effort。缺必需项、未知 key、空值或 `Unknown`
一律阻塞对应 transport 的新分派；不静默回落。

## 顶层结构

```json
{
  "version": 11,
  "dispatch": {"parallel": 4, "max_turns": 100},
  "model_families": {},
  "groups": {},
  "work": {
    "planning": { "agent": "<agent>", "model": "<native-model-id>", "effort": "<native-effort>", "fallbacks": [], "label": "规划", "hint": "拆需求、定方案" },
    "backend":  { "agent": "<agent>", "model": "<native-model-id>", "effort": "<native-effort>", "fallbacks": [], "label": "后端开发", "hint": "写服务端代码" }
  },
  "modes": {
    "<name>": {
      "kind": "direct",
      "agents": {
        "<agent>": {
          "starting":  { "model": "<native-model-id>", "effort": "<native-effort>" },
          "execution": { "model": "<native-model-id>", "effort": "<native-effort>" },
          "direct":    { "model": "<native-model-id>", "effort": "<native-effort>" }
        }
      }
    }
  },
  "review": {
    "implementation": {
      "standards": { "agent": "<agent>", "model": "<native-model-id>", "effort": "<native-effort>", "candidates": [] },
      "spec":      { "agent": "<agent>", "model": "<native-model-id>", "effort": "<native-effort>", "candidates": [] }
    },
    "whole-change": {
      "standards": { "agent": "<agent>", "model": "<native-model-id>", "effort": "<native-effort>", "candidates": [] },
      "spec":      { "agent": "<agent>", "model": "<native-model-id>", "effort": "<native-effort>", "candidates": [] }
    }
  }
}
```

CLI v11 实例顶层 key 精确为 `dispatch`、`version`、`groups`、`work`、`modes`、`review`、`model_families`。App 实例额外必需
`default_mode`。CLI 只读 v6、v7 时使用并发 4 和每次 100 轮，只读 v6–v10 时在内存中规范化为最新视图。显式迁移输出 v11。App 保持 v5。

`dispatch` 仅含 `parallel` 与 `max_turns` 两个正整数。v8–v11 缺键或非法值会阻止派发。降低并发后，已有执行继续，新任务等到空出名额。每次启动时固定轮限。

## work：任务类型

配置按**任务类型**组织，不按角色。已知 key 精确为 12 个：

| 任务类型 | 覆盖工作 |
| --- | --- |
| `coordinator` | 当前协调会话的推荐观测值；只记录观测，不切换当前会话 |
| `research` | 独立调查、搜索 |
| `prototype` | design 原型 / HITL |
| `planning` | 地图沟通、规划、spec、issue 拆分；CLI 的 AFK discovery/research、spec、tickets gate lane 也读此项 |
| `design` / `frontend` / `backend` | implementation |
| `testing` | whole-change tests |
| `integration` | 逐票 Integration 辅助 |
| `assistance` | 内部辅助（检索、研究、有界实现） |
| `second-opinion` | 咨询子代理 |

每个 work 项必需 `{agent, model, effort}` 三字段，非空且不写 `Unknown`。`agent` 属于
`pi|codex|claude|antigravity|codex-app`：agent 值决定 worker kind，前四个由所选 CLI transport 壳（Herdr pane、T3Code task 或 Lody session）承载，
`codex-app` 经 App task。App 与非编辑 work 项精确为这三个字段；CLI 五 work 另必需 `fallbacks`，见 v6 条款。其他字段（含旧 `execution`）拒绝。
配置文件可以只定义已知 key 的子集；每个 transport 声明自己的必需集（见下文），缺必需项
阻塞该 transport，未消费的定义项不阻塞，未知 key 拒绝。

## modes：命名覆盖预设

一个 mode 是有名字的模型套餐：`kind` 只能为 `direct`（`staged` 已退役），`agents` 按 agent 给出
`starting` / `execution` / `direct` 三组 `{model, effort}`，三组都必填。

CLI 只跑 direct：CLI 实例的 mode `kind` 必须为 `direct`，lane 只消费 `direct` 组；`modes`
可以为空，只在 ticket 或 map **显式点名** mode 名时整体覆盖 work 项，`agents` key 属于
`pi|codex|claude|antigravity`。没有点名时 lane 直接用 work 项的 `{agent, model, effort}`。

App 实例的 `modes` 必须非空，`agents` key 精确为 `codex-app`，`kind` 同样必须为 `direct`
（App Prewalk 已退役，见 ADR-0007 修订）；App 的 implementation lane 计划只能来自 mode，解析顺序为 本票 → map → 配置 `default_mode`。`default_mode` 必须
命中 `modes` 的 key；它是 App-only 顶层 key，CLI 实例出现即拒绝。

旧票据遗留的 `staged`/`direct` 字面值不是合法 mode 名；遇到时阻塞并要求用户显式选择。

## review：双轴矩阵

`review` 精确为 `implementation` 与 `whole-change` 两个 scope，每个 scope 精确为
`standards` 与 `spec` 两轴，App 每轴为 `{agent, model, effort}`；CLI 另必需 `candidates`（M2 只保留）。CLI review lane 用
`standards` 轴的 `{agent, model, effort}` 启动 pane，packet 携带该 scope 的两轴配置交给
resolved code-review owner；App 由 coordinator 的 subagent 入口解析两轴模型传给 owner。
两轴独立性与 verdict 放行规则不变，模型配置不构成豁免。

## Transport 必需集

- **CLI 实例**：`work` 必需 `planning`、`design`、`frontend`、`backend`、`testing` 与完整
  `review` 矩阵；允许定义其余已知任务类型（当前调度不消费，为后续留口）；entry 与 review
  轴的 agent 属于 `pi|codex|claude|antigravity`；禁止 `default_mode`。两个实例都禁止已退役的 `legacy_execution`。
- **App 实例**：`work` 精确为 `coordinator`、`research`、`prototype`、`planning`、`testing`、
  `integration`、`assistance`、`second-opinion` 八项；所有 entry 与 review
  轴的 agent 必须等于 `codex-app`；必需 `default_mode`；`modes` 非空且 `agents` key 精确为
  `codex-app`。

## 迁移

`delivery-pipeline-setup/scripts/model_config.py migrate` 机械迁移旧配置并 readback：

- CLI v4/v3：implementation work 项对照旧默认计划；starting/direct 与 work 项不一致，或
  staged 的 `execution` 与 starting 不同（CLI 已不支持续接），均报错并要求重跑 setup。
  一致时删除 `default_mode`，`modes` 改为 `kind: direct` 保留作显式覆盖词汇（v3 为空对象），
  v3 roles → work、review role → 四格矩阵。
- CLI v2：五个 role triple 落入同名 work 项；`review` role
  triple 填入四格矩阵；`modes` 为空对象。
- App v4：仅版本号升为 5，其余原样（App 规则在 version 5 不变）。
- App v1：work/review 各项补 `agent: "codex-app"`；每个 mode 的 `phase_plan` 包入
  `agents: {"codex-app": ...}`；staged 的 starting 与 execution 不同则报错并要求重跑 setup，
  相同时改为 `kind: direct`；`default_mode` 原样保留，`legacy_execution` 丢弃；版本号升为 5。

迁移只改配置格式；已有 lane 沿 registry 恢复的老规则不变，不受配置版本影响。

## CLI v6 有序列表（DD-407 / DD-411 已确认 Spec）

五个必需 work 项精确为 `{agent, model, effort, fallbacks}`，fallbacks 为不限长、允许重复的精确 `{agent, model, effort}` 列表。按位置保存，不排序、去重或截断。非编辑 work 仍精确三字段。
review 四格精确为 `{agent, model, effort, candidates}`，candidates 同形列表；M2 桌面只保留，不编辑或消费。
AI setup 显式 migrate 将 CLI v5 升 v6，仅补空列表；更旧版本先沿既有转换，同一事务保存。重复迁移零写入。App 不使用 CLI 迁移。
新增或改值以及增加重复次数需本次精确能力证据；未改值排序和删除可保留 Unknown 原值。桌面与 setup 共用原有锁/hash/replace/readback 事务。列表消费由后续票实现。

## v7：有序 review 候选与厂商手动覆盖

显式 v6→v7 仅增加空 `model_families` 并更新版本；show/probe 不迁移。v6 空 candidates 的单模型路径继续有效。App 保持 v5，不增加字段。
四格 candidates 保持 ModelTriple 有序列表，允许重复；新增或增加重复次数、改值须当前精确能力，排序/删除/仅声明变更无需构造新能力。删除候选不删除声明。
`model_families` 为 `{agent: {native_model: {family, source: "user_declared"}}}`。family 使用小写 ASCII slug（字母数字段以单个连字符连接）。默认按内置厂商对照表判断，手动声明覆盖：覆盖只按精确 agent/native model 检索，不看 effort；未声明时取模型代号最后一段、去掉 `@` 后缀、转小写后按前缀查表，未命中为 Unknown。仅影响有候选的整体交付检查选择。声明由 AI 助手维护，仅为用户证据，不是外部认证。候选与声明共用 canonical apply/configure 原子事务。

新声明必须对应当前 work/review（含 fallback/candidate）引用的精确身份；已有声明可在删除候选后继续保留和维护，不接受新清单外身份注入。

`preview-review --candidate <file> --evidence <file>` 只读预览当前草稿。证据沿用 `probe` 的
`request_id`、`observed_at`、`sources`、`capabilities`；缺完整核对证据时报错。
仅返回整体交付检查中有候选的轴，每轴含 `selected`、`selected_index`、`outcome`、`unrecognized`。
`outcome` 为 `different`、`no_different_family`、`unrecognized` 或 `none_runnable`；
无可运行模型时选择与索引均为 null。预览按当前配置全部工作主模型推算，运行时则按实际执行了 `commit` 票的 worker 身份计算，
所以预览可能与实际执行或备用接替后的结果不同。预览与运行时共用同一选择规则。

## v10：纯文本任务类型目录与解耦派发

CLI v10 彻底移除 `purpose` 枚举与必需用途删除锁，`work` 退化为纯文本提示词驱动的任务路由目录，交付方式（`output_mode`）与选型交由协调器 Agent 自主决定：

- **标识规则**：id 必须为小写 ASCII slug（`[a-z0-9]+(?:-[a-z0-9]+)*`），禁止保留词 `review`、`map`、`all`。
- **条目结构**：每项精确定义 `{agent, model, effort, fallbacks, label, hint}` 六个字段，缺字段或多字段均拒绝。`label` 为非空且非 `Unknown` 的字符串；`hint` 为非 `Unknown` 字符串（给 Agent 看的选用提示 / 适用场景描述）。
- **底线规则**：仅要求 `work` 至少保留 1 个任务类型（非空对象），默认模板中的任意类型均可自由增删改。
- **内置 5 项默认元信息**（用于 v6–v8 内存规范化与升级到 v10）：
  - `planning`：显示名 `规划`，选用提示 `拆需求、定方案`
  - `design`：显示名 `设计`，选用提示 `界面与交互`
  - `frontend`：显示名 `前端开发`，选用提示 `写页面代码`
  - `backend`：显示名 `后端开发`，选用提示 `写服务端代码`
  - `testing`：显示名 `测试`，选用提示 `写测试并验证`
- **只读兼容与原子升级**：CLI v6–v9 仍通过 `validate_document`，内存经 `normalize_work_entries` 统一为 v10 六字段视图（v9 剥离 `purpose`）；`show` 只读不改字节与 hash，`catalog` 子命令导出 `[{id, label, hint}]` 供协调器 Agent 按文本自主路由；`migrate` 与 `apply` 经同一 sidecar 锁/hash/replace/readback 原子事务升级到 v10，重复迁移返回 `changed: false` 且零写入。App 配置保持 v5 不变。
- **保存增删改与能力证据放行**：v10 `apply` 允许自由维护整个 `work` 目录（至少保留 1 项），`modes` 仍为只读区，修改即拒且磁盘原字节不变。能力证据按三元组变更放行：原模型能力不可用且三元组及 `fallbacks` 计数未增改时，仅改 `label`/`hint` 或删除其他类型不要求新能力证据即可 `applied`；新增任务类型、修改三元组或增加 `fallbacks` 计数必须提供本次 `request_id` 的精确能力证据。
- **解耦解析与派发**：`resolve_plan` 仅按任务类型 id 解析，不带 `purpose` 字段；任意任务类型在 `output_mode == "commit"` 且显式指定 `ticket_mode` / `map_mode` 时均可套用 `modes` 预设，非 `commit` 直接使用该任务类型的主三元组与 `fallbacks`。配置删除某任务类型后，`resolve_plan`、CLI `resolve`/`start` 与 Driver 均报 `task type not defined in config: <task>` 且不回落；已冻结 `recovery_plan` 的 lane 仍按原冻结计划恢复。
- **Driver 与 Transport 行为**：Driver 不再按 `purpose` 推导 `output_mode`，未显式填写默认 `commit`（需派发合同），显式填 `artifact` / `checks` 则按票面走；whole-change testing 优先取 `plan.testing_task`，未填则查配置是否存在同名 `testing`，缺失时 `halt` 交回 Agent 指定。T3Code `WorkDispatch` 直接按 `output_mode` 映射原生 `role`（`commit`/`integration -> implementation`、`artifact -> research`、`checks -> test`）；Herdr 与 T3 merger 在配置未定义 `integration` 键时回退至首个可用 work 项。

## v11：可复用模型组与路由策略

CLI v11 在顶层新增 `groups`（可为空对象），并支持 `work.<id>` 直接绑定模型组：

- **模型组结构**：每个 `groups.<id>` 的 id 为小写 ASCII slug（禁止保留词 `review`、`map`、`all`），精确定义 `{label, routing, members, off}`：
  - `label`：非空且非 `Unknown` 的显示名。
  - `routing`：`order`（按顺序兜底）、`rotate`（按独立运行态文件 `~/.config/delivery-pipeline/route-state.json` 轮换主选，不修改配置文件）或 `different_family`（优先选与上游实现不同厂商的成员，否则按顺位回退）。
  - `members`：非空有序列表，每项为 `{agent, model, effort}` 或嵌套组引用 `{"group": "<other-group-id>"}`；校验执行 DFS 防环，拒绝循环引用。
  - `off`：成员 0-based 停用索引列表（去重、不越界）；若展开后全部成员均停用，派发直接报错阻断。
- **工作项双模式**：`work.<id>` 可继续内联 `{agent, model, effort, fallbacks, label, hint}`，也可使用 `{group, label, hint}` 引用已有模型组。`resolve_plan` 展开模型组并按 `routing` 选定本次 `primary` 与有序 `fallbacks`，照常冻结为 `recovery_plan` 写入 lane registry（不破坏 ADR-0023 与可恢复性）。
- **执行转发（可选 `executor`）**：任一 `work.<id>` 可加 `"executor": "<另一个 work id>"`，表示该工作模型只负责上下文、计划、验收与集成，产品文件修改一律经 worker-dispatch 交给被引用工作类型的模型执行；缺省表示自己执行。目标必须已存在、不能指向自己、且自身不能再带 `executor`（禁止链式转发）。`catalog` 输出该字段供调度方严格遵循；只改 `executor` 不改三元组，桌面保存无需新能力证据；被引用的工作类型不能删除。
- **原子事务与能力放行**：桌面 `apply` 与 `migrate` 经同一共享事务将 v6–v10 升级到 v11；仅切换成员 `off`、排序、删除、改名或将工作绑定到已有组无需新能力证据，新增或增加组成员三元组计数须提供本次 `request_id` 的精确能力证据。
