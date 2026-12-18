# 2026-12-14 Stitch Wave Pairwise Conflict Triage Plan

This document records the `git merge-tree --write-tree --name-only --no-messages` pairwise conflict audit and ordered triage decisions for the 2026-12-14 `origin/stitch/*` wave across `Dimon94/iCaCal`, `Dimon94/vpsforaiagents`, `Dimon94/folbi`, and `Dimon94/keyveil`.

> Guardrail: No pull requests are auto-closed and no remote branches are deleted without explicit maintainer confirmation.

## Execution Order Summary

1. **Phase 1 — Close or consolidate duplicate pairs first** (eliminates `add/add` and identical-file collisions before any rebases).
2. **Phase 2 — Merge zero-conflict clean branches early** (reduces open queue size immediately with zero rebase churn).
3. **Phase 3 — Merge small isolated pairs and low-fan-out leaf branches** (resolve targeted 1-to-1 file overlaps).
4. **Phase 4 — Rebase and merge high-fan-out hubs last** (avoids cascading rebase loops across 6–14 dependent PRs).

---

## Competing Clusters & Decisions (10 Clusters Across 4 Repositories)

### Phase 1: Duplicate / Competing Infrastructure Pairs (Close or Consolidate First)

| Cluster | Repository | Competing Branches | Conflict Type & Files | Decision |
| --- | --- | --- | --- | --- |
| **1** | `iCaCal` | `allow-dependabot-branches-jm0-40420ea1` vs `allow-dependabot-branches-and-action-pinning-jm0-271b2bc4` | `content` on `docs/agents/git-branching.md`, `tools/check-git.sh`, `tools/check-git.test.sh` | **Consolidate / Close duplicate**: Keep `allow-dependabot-branches-and-action-pinning` (superset with action pinning) and close `allow-dependabot-branches` after confirming no unique checks remain. |
| **2** | `iCaCal` | Core Data v6 / persistence cluster: `local-weight-store-ema-trend` (7 peers), `sqlite-custom-foods-barcode-tracking` (3 peers), `persist-micronutrients-goals-reports` (3 peers), `met-exercise-catalog-unified-burn` (3 peers) | `content` on shared Core Data model / persistence & `project.pbxproj` | **Consolidate schema bump order**: Merge `local-weight-store-ema-trend` first as the single model/schema anchor, then rebase `sqlite-custom-foods-barcode-tracking`, `persist-micronutrients-goals-reports`, and `met-exercise-catalog-unified-burn` sequentially onto `main`. |
| **3** | `vpsforaiagents` | `centralize-branch-audit-and-pruning-jm0-43f6c893` vs `automate-post-merge-branch-hygiene-jm0-a3d5855f` vs `enforce-prettier-ci-git-hooks-jm1-2c32ddbd` | `content` on `.github/workflows/stale-branch-audit.yml` (3 pairwise conflicts) | **Close duplicate & sequence**: Choose `centralize-branch-audit-and-pruning` (reusable workflow) over `automate-post-merge-branch-hygiene` (close or port unique rules to `delivery-pipeline`), then rebase `enforce-prettier-ci-git-hooks` onto `main` after `stale-branch-audit.yml` settles. |
| **4** | `folbi` | `add-versioned-git-hooks-installer-jm1-b7db1cb5` vs `fix-governance-and-add-hygiene-ci-jm0-53a2a88e` | `add/add` on `.githooks/pre-commit` | **Consolidate / Close duplicate**: Merge `fix-governance-and-add-hygiene-ci` first (includes governance fixes + hygiene CI + hooks), then close `add-versioned-git-hooks-installer` or cherry-pick only the hook installer script if not already covered. |
| **5** | `keyveil` | `add-versioned-git-hooks-installer-jm1-b7db1cb5` vs `fix-governance-and-add-hygiene-ci-jm0-53a2a88e` (+ `split-linux-tooling-and-macos-ci-jm0-e0b323fa`) | `add/add` on `.githooks/pre-commit`; `content` on `docs/adr/0002-delivery-inject-channel.md`, `docs/adr/0007-delivery-target-classification.md` | **Consolidate / Sequence**: Merge `fix-governance-and-add-hygiene-ci` first, consolidate or close `add-versioned-git-hooks-installer`, then merge `split-linux-tooling-and-macos-ci` (which no longer conflicts once ADR edits are resolved). |

### Phase 2: Zero-Conflict Branches (Merge Early)

- **`iCaCal` (8 clean branches)**:
  - `strict-git-fetch-report-skipped-prs-jm0-88b7eb86` (merge early — or supersede with this shared `pr-conflict-guard` rollout)
  - `liquid-glass-backport-contrast-tokens-jm0-3d4415c1`
  - `extract-basic-nutrition-factory-jm0-e1e78498`
  - `migrate-deprecated-apple-apis-jm0-616443c4`
  - `precompute-grouped-recent-foods-jm0-3e114aff`
  - `lazy-init-daily-food-list-viewmodel-jm1-e55b5df3`
  - `remove-manual-merge-observer-inline-save-timing-jm0-3f5d4163`
  - `fix-map-ai-usage-to-point-action-jm1-a43bc590`
- **`vpsforaiagents` (2 clean branches)**:
  - `fix-radix-aschild-shared-components-jm1-80b209ac`
  - `add-icon-button-labeled-ui-primitives-jm1-fd6fd3e3`
- **`folbi` (2 clean branches)**:
  - `split-governance-macos-xcode-ci-jm1-6c1086dc`
  - `centralize-branch-audit-and-pruning-jm0-43f6c893`
- **`keyveil` (2 clean branches)**:
  - `centralize-branch-audit-and-pruning-jm0-43f6c893`
  - `precompile-rules-cache-ancestor-verdicts-jm0-764d345a`

### Phase 3: Focused Feature Pairs (Merge Before High-Fan-Out Hubs)

| Cluster | Repository | Competing Branches | Conflict Type & Files | Decision |
| --- | --- | --- | --- | --- |
| **6** | `iCaCal` | `offload-widget-writes-off-main-actor-jm0-2885597f` vs `non-blocking-foreground-orchestration-jm1-b31ea0c7` | `content` on `iCaCal/Common/Services/WidgetProjectionService.swift` | **Sequence**: Merge `offload-widget-writes-off-main-actor` first, then rebase `non-blocking-foreground-orchestration`. |
| **7** | `folbi` | `unify-surface-theme-and-inline-controls-jm1-24320c43` (2 peers) vs `liquid-glass-accessibility-theme-jm0-59c25b17` & `typed-external-document-state-jm0-e31e4a2d` | `content` on `Folbi/ContentView.swift`, `Folbi/FolderTreeView.swift`, `Folbi/SurfaceTheme.swift`, `FolbiTests/SurfaceThemeTests.swift` | **Sequence**: Merge `typed-external-document-state` first (touches only `ContentView.swift`), then `unify-surface-theme-and-inline-controls`, then rebase `liquid-glass-accessibility-theme` onto the unified `SurfaceTheme`. |
| **8** | `keyveil` | `unify-ssh-modal-recovery-and-ui-contracts-jm0-ce61e1fb` vs `brass-modal-shell-card-header-buttons-jm0-cb682ba0` | `content` on `Apps/KeyveilMyGo/ssh_ui.go` | **Sequence**: Merge `unify-ssh-modal-recovery-and-ui-contracts` first, then rebase `brass-modal-shell-card-header-buttons` onto `main`. |

### Phase 4: High-Fan-Out Hub Branches (Sequence Last or Rebase Leaves Onto Hub)

| Cluster | Repository | Hub Branch & Fan-Out | Key Conflict Types & Interactions | Decision |
| --- | --- | --- | --- | --- |
| **9** | `iCaCal` | `migrate-swiftui-modifiers-ci-guard-jm0-82dbc9f0` (**14 peers**) & `remove-unused-i18n-keys-and-ci-check-jm1-80b9c053` (**9 peers**) | Includes `modify/delete` against `delete-dead-code-extract-active-types` (`OnboardingOverlayView.swift`, `PermissionsView.swift`) and `remove-dead-dietary-report-code` (6 peers), plus `content` across SwiftUI views and `Localizable.strings`. | **Merge dead-code deletions first, then leaf feature PRs, then hubs last**: (1) Merge `delete-dead-code-extract-active-types` and `remove-dead-dietary-report-code` first so deleted files are gone before mechanical sweeps; (2) merge remaining 1–4 peer feature PRs (`fix-pro-report-entitlement-gating`, `fix-monthly-pro-ai-parity-points-recovery`, `fix-loading-indicator-timer-leak`, `centralize-sync-preference-gating`, `align-glass-surface-home-voice-paywall`, etc.); (3) rebase and merge `remove-unused-i18n-keys-and-ci-check` (9 peers) once all string changes have landed; (4) rebase and merge `migrate-swiftui-modifiers-ci-guard` (14 peers) last so its CI guard locks at `0`. |
| **10** | `vpsforaiagents` | `liquid-glass-control-migration-jm0-1ec87a23` (**6 peers**) + a11y/CSS cluster (`fix-scroll-padding-and-radix-sheet-menu`, `fix-layer-css-resets-input-contrast`, `fix-fumadocs-ui-a11y-focus-rings`, `normalize-landing-layout-and-theme-tokens`, `fix-tabs-wrap-and-plan-table-scroll`, `add-loading-button-live-status`, `add-reduced-motion-and-pause-primitives`, `scope-intl-messages-by-route-group`, `add-ci-cloudflare-build-job`) | 12 pairwise `content` conflicts across `header.tsx`, `global.css`, `theme.css`, `docs.css`, `button.tsx`, `tabs.tsx`, `plan-table.tsx`, `pnpm-lock.yaml`, and E2E specs. | **Merge targeted a11y/infra leaves first, hub last**: (1) Merge `add-ci-cloudflare-build-job` and `scope-intl-messages-by-route-group`, then rebase `fix-fumadocs-ui-a11y-focus-rings`; (2) merge `normalize-landing-layout-and-theme-tokens`, `fix-scroll-padding-and-radix-sheet-menu`, `fix-layer-css-resets-input-contrast`, `add-loading-button-live-status`, `fix-tabs-wrap-and-plan-table-scroll`, and `add-reduced-motion-and-pause-primitives`; (3) rebase and merge `liquid-glass-control-migration` (6 peers) last on top of the settled primitives and tokens. |
