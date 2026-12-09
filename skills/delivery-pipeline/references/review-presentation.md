# 审核页呈现（Plan Review / Merge Review）

`ask_human` 的 `kind` 为 `merge-review` 或 `plan-review` 时读取。审核页是人类决定“通过 / 退回”的唯一界面：先看懂变更，再看证据，再判合入危险，最后对照计划。

## 事实基线

Merge Review 的事实基线是 `args.baseline`（`merge-review.html`）。Plan Review 的事实基线仍是 `args.html`。内容是波次、变更文件树、审查与检查证据、风险、自动偏差、逐票计划对照、测试策略和回复指令。它只知道**流程**，画不出**系统改了什么**。保留原件，不覆盖，也不把它当审核页交给人。

## Merge Review：画变更图

给人看的只有同目录的 `show-me-merge-review.html`。`ask_human` 的 `args.html` 就是这个路径。该页缺失、旧于 `args.baseline` 或缺少[共用主题](#视觉与主题基线)时，`run` 返回 `render_present`。把最新审核页写到 `args.html`，同名旧页直接覆盖，再 `record` 这个 id，然后重新 `run`。如果最新页只缺图片预览，直接 `record`，Driver 会装配并保存。回复「通过」时，Driver 检查审核页是否就绪。审核页保留 `args.baseline` 的全部事实结论（验收证据、风险、偏差、计划对照、回复指令），数字照抄，缺失写 `Unknown`。

Merge Review 可回复「通过」或在开头写「通过」并附说明，例如「通过，保留原行为」。Driver 对两种回复执行同样的审核页校验。含否定、阻断条件或暂停要求的回复保留在当前评审门。

动手前先读 diff 和各票验收：基线取 `driver.json` 首票合同的 `base`，HEAD 取 `args.baseline` 上的集成 HEAD；两者对不上时以 `args.baseline` 为准，并在页头注明。然后回答一句话：**用户或调用方从此看到的哪个行为变了**。这句话是页面主标题；每张变更图另起小标题，说它画的是哪一面。

### 1. Summary：变更图

Summary 由一到三张**变更图**组成，每张配一两句领域说明。变更图画被改动的系统本身，用 Before → After 同框，标出新增、改动、删除。按变更形状选图：

| 变更形状 | 变更图 |
| --- | --- |
| 状态、阶段、门禁、生命周期 | 状态图：状态是读者能看到的处境，箭头是发生的事 |
| 调用链、执行顺序 | 调用树 diff |
| 跨模块交互、数据流 | 时序图或数据流图，新增的边高亮 |
| 规则、算法 | 伪代码 diff，或用一个真实示例画前后对照 |
| UI | 真实前后截图；拿不到就画线框对比 |
| 目录与职责重组 | 带一句职责注释的浅层文件树 diff |

画状态图和流程图沿用 statechart 的读者语言：

- 节点写读者关心的处境，如“缓存命中，等待刷新”；箭头写发生的事，如“用户点刷新”“请求超时”；只在部分条件下发生的箭头，把条件写进方括号，如 `重试 [60 秒内]`。函数名、变量名、票号放进图下的 `<details>`。
- 一张图约 20 条箭头以内。合并表现相同的状态，省掉读者不需要的细节；太挤就拆成两张。
- 颜色编码改动：新增绿、改动黄、删除红虚线、未动灰，并附图例。全新功能没有可画的 Before 时，画一个灰色前置状态（如“只显示本机数据”），用一条箭头接进 After。
- 风险落在图上：Merge Danger 里每条系统风险、验证缺口、非阻断 P2/P3 在图上找到对应节点或箭头，加编号角标，与 Merge Danger 列表互指。纯流程风险（并行、串行、关键路径）和自动偏差不进变更图，角标挂在 Plan vs Delivery 的波次图上。

渲染：写 Mermaid 源，用 `pele@1.9.0` 渲成 SVG 内联进页面（安装与调用见 statechart Skill 自带的 Pele 渲染说明，只借用法，不借它的颜色）；Pele 不可用时手写内联 SVG。Mermaid 源放进图下的 `<details>`。页面离线可读，图随宿主明暗主题变色。

Pele 已知限制：

- `stateDiagram` 的中文状态写成 `state "中文" as s1`，`class` 只挂英文 id。
- `flowchart` 边标签含 `[条件]` 时整段加引号。
- `classDef` 与 `linkStyle` 不接受 `var(--x)`。只在 Mermaid 里打类名（`added`、`changed`、`removed`），生成 SVG 后用页面 CSS 按类名或 `data-id` 着色，颜色取主题变量。

波次、票状态、文件计数是流程事实，放在 Plan vs Delivery，不进 Summary。

### 2. Evidence：证明跑通

把每条验收场景画成一行：场景 → Before → After → 证明它的检查。证据给出通过计数就写计数，只给退出码就写 `rc 0`，复用旧轮次就写“复用 rN”。读审查与检查的证据文件，抽出 Standards / Spec 两轴 P0–P3 计数和关键发现写进页面；证据文件坐标放进 `<details>`。

- 整体检查跑的 HEAD 不是待合入 HEAD 时，写明两个 SHA，并把未重跑的提交记成验证缺口。
- 审查结论是 FIX 但修复已按 ADR 关闭时，徽标照写 FIX，下方逐条列出关闭依据（修复提交、红绿证据）。
- UI 改动放真实对比截图，用 base64 内嵌；缺 Before 截图就只放 After，注明 Before `Unknown`。
- 截图用普通 `<img>`，提供说明用途的 `alt`。Driver 在 `render_present` 回执中为正文图片统一装配[图片预览](../scripts/merge_review_image_preview.html)。点击截图打开预览，滚轮按指针位置缩放，也可以点「−」和「+」。放大后按住图片拖动，随时可切回适应窗口或原始尺寸。关闭后回到截图。缺图格保留文字说明。
- 同一行有设计图和实际截图时，可点画面两侧箭头或按键盘 ←／→ 切换。「上下对比」把设计图放上方、实际截图放下方，联动缩放和拖动。

### 3. 设计对照：设计与实际（`args.design_compare` 为 true 时必做）

计划里有 `design` 或 `frontend` 票时，Driver 在 `render_present` 和 `ask_human` 带 `design_compare: true`。审核页在 Evidence 之后加一节“设计对照”，把链路上游的设计稿与实际 UI 并排给人看。

设计侧按下列顺序取，用第一个拿得到的：

1. Spec 的 `Preview: v<N> sha256:<hex>` 锁定版：`~/.cache/dverity/spec-preview/<repo>/<Spec 标识>/plan-v<N>.json`，用 smyw `serve.mjs` 打开锁定版，逐个改动项截图。
2. Spec 或票面链接的 Figma 帧、设计图、原型图、预览图：导出对应帧或下载原图。
3. discovery 原型或 smyw 对比页的截图。

**实际侧先重拍。** 在本轮待审的集成 HEAD 上运行应用，为每项状态重新截图。对齐设计侧的视口、主题和状态，记录每张实际图的 HEAD、取图时间和场景。发布或提交回执前复核 HEAD，变化后用新 HEAD 重新取证。旧图归历史对照。

- **先逐对核图，再写评审。** 列出需要对照的界面状态或改动项。每项都用图片查看工具打开设计原图与实际原图，放大到能读清控件、文案和状态。按同一界面与状态对照布局、内容和交互证据。链接、文件名、alt 和测试结果只用于定位证据。
- **每对留一条可复核的观察。** 记录画面位置、设计侧表现、实际侧表现和结论。每项一行，左设计、右实际，同尺寸并排，窄屏上下叠放。图题写改动项 id 或状态名，以及取图来源（锁定版 v<N>、Figma 帧名、实际截图 HEAD 等）。
- **证据决定结论。** 用 `match`、`deviation`、`missing` 或 `extra`，口径与 code-review Spec 轴一致。状态不同、裁切或读不清时，补同态原图。补不到就写 `Unknown`，注明哪些可见、还缺哪个状态。静态截图能证明控件可见，交互结果须有实测证据。偏差在实际图上加编号角标，同号条目进 Merge Danger。
- 截图用 base64 内嵌。设计侧找不到时，设计格写 `Unknown` 和已查过的来源。当前 HEAD 拍不到合格实际图时，实际格写 `Unknown` 和原因，记入验证缺口。
- 机器标记：整节包在 `<section data-design-compare>` 里，设计格用 `<figure data-side="design">`，实际格用 `<figure data-side="actual">`。同一项的两个 `figure` 直接放进同一个行容器。缺这三个标记时，Driver 拒收“通过”。

### 4. Merge Danger：合入危险

- **Door**：`two-way`（低成本回滚）或 `one-way`（破坏性迁移、持久 schema、外部合同、难逆操作），附一句理由。
- **Blast Radius**：画一张影响面图——改动模块居中，受影响的调用方、钩子、发布链、数据面围在外圈，边上写影响方式。剩余 `verification_gaps`、非阻断 P2/P3 和自动处理过的偏差列在图下，编号与变更图角标一致。

### 5. Plan vs Delivery：计划对照

保留 `args.baseline` 的波次图、逐票实际交付、测试策略和最终授权口令。逐票计划验收可以压缩成每票一两句，原文折进该票的 `<details>`。

### 完成标准

- Summary 至少一张变更图，标题是那句“哪个行为变了”。
- 读者只看图，能说出改了哪个行为、新增和删除了什么。
- 每条系统风险和缺口在变更图上有角标，每条流程风险在波次图上有角标，在 Merge Danger 有同号条目。
- `args.design_compare` 为 true 时，发布或提交 `render_present` 前逐行核对覆盖。每个改动状态都有当前 HEAD 的新截图和两侧原图的实看记录，或明确证据缺口。每行结论由其观察支持，汇总从逐行结论计算，偏差有角标。
- 页面无裸 JSON、无裸证据路径，`args.baseline` 的事实结论一条不少。

## Plan Review（旧 map）

保留 `args.html` 的波次、关键路径、逐票验收、测试策略与蜂巢预检（失败项醒目暴露）。模块边界或依赖关系难以从波次图读出时，生成 `show-me-plan-review.html`，补一张最小边界图。

## 视觉与主题基线

- 将 [review_html.py](../scripts/review_html.py) 中 `MERGE_REVIEW_THEME` 的整个 `<style>` 原样内联到 Merge Review 页 `</head>` 前，放在本页样式之后。它为浅色和深色同时提供实底和文字颜色。正文与 SVG 标签用 `--review-foreground`，次要文字用 `--review-muted`，链接用 `--review-link`。字体、圆角和装饰仍可用宿主变量。
- 保留共用主题设置的 `html` 和 `body` 画布实底。页面无外框、无顶部横幅、高度随内容。最外层容器居中限宽并使用自适应内边距（如 `max-width: 1040px; margin: 0 auto; padding: clamp(16px, 3vw, 28px) clamp(16px, 3.5vw, 32px) 48px`）。
- 参照 `show-me` 卡片分组：页头与 1–5 节各自包成独立卡片（`border-radius: 12px`，`padding: 16px–24px`，节间留白 ≥ `20px`），用空间而非横线分组。禁止在最外层容器设全局 `overflow-wrap: anywhere`（会把表格短列拆断，如 `PASS` 折行）；仅对 `code`/`pre` 断词，表头与结论列保持 `white-space: nowrap`。
- 宽图（`viewBox` 宽度 > 1400 的横向流程图）不要强压到窄容器宽度，按比例保留可读字号（约 `viewBox` 宽度的 65–75%），在自身 `.diagram` 容器内横向滚动。验证宽屏与窄屏（500px）时的图中文字和横向滚动。
- 用真实标签、真实提交短 SHA 与真实数据；长路径与原始 JSON 折进次级 `<details>`。

发布 Merge Review 后，用同一个交付链接分别打开浅色和深色模式，检查标题、正文、链接和图中标签。本地 HTML 预览用于发布前检查。
