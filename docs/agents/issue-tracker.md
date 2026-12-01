# Issue tracker

本仓在 Linear 的 `Dawn` 团队、`Delivery Pipeline` 项目跟踪 Issue，编号为 `DD-<n>`。GitHub `Dimon94/delivery-pipeline` 承载代码、PR 和 CI，仓库的 Issues 功能已关闭。

## 约定

- 发布 Issue 时在 Linear 选 `Dawn` 团队和 `Delivery Pipeline` 项目。已有父票时设置原生 Parent Issue。
- 按 `DD-<n>` 或 Linear URL 读取 Issue，连同评论、状态、标签和关系一起核对。写入后回读相应字段。
- 使用 Dawn 的工作流状态。开工置为 `In Progress`，待审置为 `In Review`，验收并合入后置为 `Done`。任务约定了验收状态时按任务执行。
- triage 标签见 [Triage Labels](triage-labels.md)。请求和进度留在 Linear Issue，分析和 repair 草案可放在 `.scratch/<feature>/`。

## 阻断与依赖

用 Linear 原生 `Blocked by` 关系登记依赖。查询 frontier 时读依赖票的状态。前提被证据推翻时，链接替代票并在原票评论写明作废原因，沿用 ADR-0011。

## Wayfinding 编排

- Map 是 Dawn Issue。工作项建为该 Map 的原生子票，打开 Map 即可查看归属和进度。
- 从 Map 的子票中找 frontier，排除已认领、已结束和仍被阻断的票。
- 开工时认领子票并置为 `In Progress`。收口时写结论评论、更新子票状态，再在 Map 的 Decisions-so-far 追加一条含子票链接的记录。
