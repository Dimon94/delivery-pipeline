# Delivery Pipeline

[中文说明](README.zh-CN.md)

A resumable, configuration-driven multi-runtime delivery chain:

```text
idea/map -> discovery -> spec -> implementation tickets
  -> configured CLI/worktree dispatch -> integration -> testing -> review -> summary PR/MR
```

`skills/delivery-pipeline` is the single canonical core chain, installed unchanged for pi,
Codex CLI, and Claude CLI, and read by five peer transport shells. The calling session is the
coordinator; worker agent/model/effort comes from user configuration. CLI/Herdr delivery enters
through `delivery-pipeline-herdr` with all Herdr-specific packets and references co-located in
that shell. T3 Code delivery enters through `delivery-pipeline-t3code`: workers are native
`delegate_task` children in T3-managed worktrees, with T3-specific dispatch and lifecycle co-located
in that shell. Lody delivery enters through `delivery-pipeline-lody`: workers are Lody sessions with
Lody-managed worktrees, and their final replies return as Operation results. Codex App native tasks/worktrees remain an explicit transport exception,
exposed by `delivery-pipeline-codex-app` with all App-specific packets and references co-located
inside that shell. `delivery-pipeline-orca` is a thin Orca transport: an Orca terminal or bot is the
coordinator, and Orca's native workers do the work. It never falls back to Herdr or Codex App.

## Worker Configuration

Before the first CLI dispatch, run `delivery-pipeline-setup`. It probes each installed CLI for available models and effort sources, then has you explicitly choose `agent + model + effort` for each required task type and the review matrix:

```text
planning  design  frontend  backend  testing  review(implementation/whole-change × standards/spec)
```

Configuration lives at `~/.config/delivery-pipeline/model-roles.json` (version 4); the schema is
defined once in `skills/delivery-pipeline/references/model-config-schema.md` and shared with the Codex App
shell's `config/models.json`. CLI lanes run direct in one pass; named `modes` presets carry model/effort pairs per agent (App is direct-only too); new
implementation lanes freeze their mode selection and existing lanes recover from their registry. Skills
contain no default models: missing, unknown, or invalid configuration blocks dispatch and re-enters setup.
The coordinator is not configured — whichever agent/model invoked the skill remains coordinator. Per-agent
lane kinds and runtime mapping are owned by
`skills/delivery-pipeline-herdr/references/dispatch-runtime-routing.md`.

## Dependencies

- At least one of pi, Codex CLI, or Claude CLI as coordinator; every worker CLI named in config must exist.
- Herdr CLI as the canonical core's terminal multiplexer.
- T3 Code for the `delivery-pipeline-t3code` shell; the coordinator runs in a T3 thread whose project
  root is this repo's Source Worktree.
- Lody for the `delivery-pipeline-lody` shell; the coordinator runs in a Lody session whose local project
  is a Git repository (`isGit: true`) rooted at this repo's Source Worktree.
- Orca 1.4+ for `delivery-pipeline-orca`; the coordinator must run inside an Orca terminal or bot.
- Owner skills: the machine-readable list is `skill-bundle.json` (`requires`); the installer diagnoses
  owners and all four CLIs without blocking installation.

## Install

```bash
./scripts/install.sh --target all
```

The installer symlinks the same `skills/delivery-pipeline` directory into Codex (`~/.agents/skills`), Claude, and pi
skill homes, installs setup, `delivery-pipeline-herdr`, `delivery-pipeline-t3code`, and `delivery-pipeline-lody` in all three, and exposes `delivery-pipeline-orca` in those same native
skill discovery directories. Codex additionally receives `delivery-pipeline-codex-app`. The pre-commit validator is installed by default; pass `--no-hooks`
to skip it.

Before first use in a project repo, also run `setup-matt-pocock-skills` for tracker, triage, and
domain-doc configuration. That is separate from `delivery-pipeline-setup` worker routing.

## Use

### pi / Codex CLI / Claude CLI

Initialize once:

```text
Use delivery-pipeline-setup to initialize or reconfigure worker routing.
```

Then invoke `delivery-pipeline-herdr` with an Epic, Map, Spec, or ticket issue. It reconstructs the
chain from tracker relationships and dispatches planning/design/frontend/backend/testing/review
lanes according to the frozen configuration. New Herdr lanes stay in the
coordinator's current workspace by default; a new workspace is created only when the user explicitly
requests one.

#### CLI / Herdr version-3 development flow

The flow below shows version-3 configuration and capability evidence, ticket → map → user-config mode
selection, direct execution, terminal fan-in,
and whole-change closeout.

[![Delivery Pipeline CLI / Herdr version-3 development flow](docs/images/delivery-pipeline-cli-v3-flow.en.svg)](docs/images/delivery-pipeline-cli-v3-flow.en.svg)

### Codex App

```text
Use $delivery-pipeline-codex-app with <Epic, Map, Spec, or ticket issue>.
```

The App shell uses native tasks and App-managed Execution Worktrees and does not read the CLI worker
role configuration. To use Herdr from a Codex App session, exit the App shell and invoke canonical
`delivery-pipeline`.

All App model selections live in
[config/models.json](skills/delivery-pipeline-codex-app/config/models.json), read from the skill realpath
(including symlink installations); no project `.codex/config.toml` copy is needed. New lanes freeze their
plans; configuration changes do not alter running lanes. Work entry, overrides, and recovery: [App
development contract](skills/delivery-pipeline-codex-app/references/development-mode.md).

#### Codex App development flow

The flow below shows gate recovery, configured implementation modes (direct only),
terminal fan-in, separate whole-change testing, scope-aware dual-axis review, and Integration closeout.

[![Delivery Pipeline Codex App development flow](docs/images/delivery-pipeline-codex-app-flow.en.svg)](docs/images/delivery-pipeline-codex-app-flow.en.svg)

### T3 Code

```text
Use $delivery-pipeline-t3code with <Epic, Map, Spec, or ticket issue>.
```

Run it in a T3 Code thread on this repo's Source Worktree. The shell reuses the version 5 CLI worker
configuration, maps each work entry to a T3 provider target, and verifies model ids and effort values
against `orchestrator_capabilities` before every batch. Workers are `delegate_task` children with their
own T3 worktrees, aligned to the packet's base commit; T3 completion wakes the coordinator. Contracts live in
`skills/delivery-pipeline-t3code/references/`.

### Lody

```text
Use $delivery-pipeline-lody with <Epic, Map, Spec, or ticket issue>.
```

Run it in a Lody session on this repo's Source Worktree. The shell reuses the version 5 CLI worker
configuration, maps each work entry to a Lody agent config, and verifies model ids and effort values
against that config's `runConfig` before every batch. Workers are `lody_session_create` sessions with
Lody-managed worktrees, aligned to the packet's base commit; each worker's final reply is delivered to the
coordinator as an Operation result.
Contracts live in `skills/delivery-pipeline-lody/references/`.

### Orca

```text
Use $delivery-pipeline-orca with <Epic, Map, Spec, or ticket issue>.
```

The coordinator runs inside Orca (terminal or bot, with `ORCA_TERMINAL_HANDLE`). `scripts/driver_run.py`
creates each Execution Worktree with `orca worktree create`, starts the worker with the frozen
agent/model/effort through `orca orchestration worker-start`, hands the `LANE_DONE` line from Orca's
`worker_done` wake back to the Driver, and releases the worker at closeout. Orca owns Run/Task/Dispatch
state; the lane registry keeps only business state and `orca.dispatch_id`. Planning runs on Orca workers too:
the discovery gate dispatches ready `wayfinder:map` children in parallel and treats Linear closure as done;
spec, tickets, and publish gates each start one owner worker; an Epic directory with `epic.json` starts one
map coordinator worker per unblocked MMF. Every worker's harness and model come from `model-roles.json`.
See ADR-0030 and ADR-0031.

### Epic scheduling

Give the Herdr, T3 Code, Lody, Codex App, or Orca entrypoint an Epic Issue URL. The coordinator advances
independent MMFs in parallel and checks release dependencies at the relevant gate. The Epic and Spec Issues
hold the plan and dependencies. Use the same link to resume. The standalone Multica skill advances the same
frontier through its native Issue queue.

## Invariants

- The coordinator pane remains a control plane; isolated worktrees carry branch and file changes.
- One Execution Worktree, lane, and active writer per work item.
- Ordinary repository path overlap is an Integration risk, not an implicit dispatch dependency.
- Same-batch startup readback completes before Dispatch Handoff; long workers do not occupy coordinator time.
- Terminal fan-in trusts Git, tracker, artifacts, and registry evidence.
- Push/main/PR/MR/merge/final publication requires separate remote authority.

## Verify

```bash
python3 scripts/validate.py
```

The same validator is enforced by the pre-commit hook and CI (`.github/workflows/validate.yml`).
