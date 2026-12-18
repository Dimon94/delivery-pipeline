#!/usr/bin/env python3
from collections import Counter
import copy
import argparse
import fcntl
import hashlib
from contextlib import contextmanager
from typing import TypedDict, Literal, Callable, Mapping
import json
import os
import re
import sys
import tempfile
from pathlib import Path

_V9_TASK_PURPOSES: tuple[str, ...] = ("planning", "code", "artifact", "checks", "advisory")
_V9_REQUIRED_PURPOSES: tuple[str, ...] = ("planning", "code", "checks")
GROUP_ROUTINGS: tuple[str, ...] = ("order", "rotate", "different_family")
RESERVED_TASK_IDS = {"review", "map", "all"}
TASK_ID_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*", re.ASCII)
DEFAULT_TASK_META: dict[str, dict[str, str]] = {
    "planning": {"label": "规划", "hint": "拆需求、定方案"},
    "design": {"label": "设计", "hint": "界面与交互"},
    "frontend": {"label": "前端开发", "hint": "写页面代码"},
    "backend": {"label": "后端开发", "hint": "写服务端代码"},
    "testing": {"label": "测试", "hint": "写测试并验证"},
}
_LEGACY_OPTIONAL_TASK_META: dict[str, dict[str, str]] = {
    "coordinator": {"label": "协调", "hint": "当前协调会话的推荐观测值"},
    "research": {"label": "调研", "hint": "独立调查与搜索"},
    "prototype": {"label": "原型", "hint": "设计原型与交互探索"},
    "integration": {"label": "集成", "hint": "逐票集成辅助"},
    "assistance": {"label": "协助", "hint": "内部辅助检索与实现"},
    "second-opinion": {"label": "第二意见", "hint": "咨询子代理"},
}

TASK_TYPES = {
    "coordinator",
    "research",
    "prototype",
    "planning",
    "design",
    "frontend",
    "backend",
    "testing",
    "integration",
    "assistance",
    "second-opinion",
}
CLI_REQUIRED_WORK = {"planning", "design", "frontend", "backend", "testing"}
APP_REQUIRED_WORK = {
    "coordinator",
    "research",
    "prototype",
    "planning",
    "testing",
    "integration",
    "assistance",
    "second-opinion",
}
LEGACY_CLI_AGENTS = {"pi", "codex", "claude"}
CLI_AGENTS = LEGACY_CLI_AGENTS | {"antigravity"}
LEGACY_ROLES = {"planning", "design", "frontend", "backend", "testing", "review"}
IMPLEMENTATION_TASKS = {"design", "frontend", "backend"}
KINDS = {"staged", "direct"}
STAGES = ("starting", "execution", "direct")
REVIEW_SCOPES = ("implementation", "whole-change")
REVIEW_AXES = ("standards", "spec")
LEGACY_EXECUTION_KEYS = {"astra-luna", "astra-sol"}


def _pair_errors(prefix: str, value: object) -> list[str]:
    if not isinstance(value, dict) or set(value) != {"model", "effort"}:
        return [f"{prefix} must define exactly model and effort"]
    errors = []
    for field, candidate in value.items():
        if (
            not isinstance(candidate, str)
            or not candidate.strip()
            or candidate.strip().lower() == "unknown"
        ):
            errors.append(f"{prefix}.{field} must be a known non-empty string")
    return errors


def _entry_errors(prefix: str, value: object, agents: set[str]) -> list[str]:
    if not isinstance(value, dict) or set(value) != {"agent", "model", "effort"}:
        return [f"{prefix} must define exactly agent, model, effort"]
    errors = _pair_errors(prefix, {k: value[k] for k in ("model", "effort")})
    if value.get("agent") not in agents:
        errors.append(f"{prefix}.agent must be one of {sorted(agents)}")
    return errors


class ModelTriple(TypedDict):
    agent: Literal["pi", "codex", "claude", "antigravity"]
    model: str
    effort: str


class TaskTypeEntry(TypedDict):
    agent: Literal["pi", "codex", "claude", "antigravity"]
    model: str
    effort: str
    fallbacks: list[ModelTriple]
    label: str
    hint: str


def triple(value: dict) -> ModelTriple:
    return {k: value[k] for k in ("agent", "model", "effort")}


def _v9_work_errors(work: object, agents: set[str]) -> list[str]:
    if not isinstance(work, dict) or not work:
        return ["v9 work must be a non-empty object"]
    errors: list[str] = []
    purposes: set[str] = set()
    expected_fields = {"agent", "model", "effort", "fallbacks", "label", "hint", "purpose"}
    for task, entry in work.items():
        if not isinstance(task, str) or not TASK_ID_RE.fullmatch(task):
            errors.append(f"work.{task} id must be a lowercase ASCII slug")
        elif task in RESERVED_TASK_IDS:
            errors.append(f"work.{task} id is reserved: {task}")
        prefix = f"work.{task}"
        if not isinstance(entry, dict) or set(entry) != expected_fields:
            errors.append(f"{prefix} must define exactly {sorted(expected_fields)}")
            continue
        errors.extend(
            _cell_errors(
                prefix,
                {k: entry[k] for k in ("agent", "model", "effort", "fallbacks")},
                agents,
                "fallbacks",
            )
        )
        label = entry.get("label")
        if not isinstance(label, str) or not label.strip() or label.strip().lower() == "unknown":
            errors.append(f"{prefix}.label must be a known non-empty string")
        hint = entry.get("hint")
        if not isinstance(hint, str) or hint.strip().lower() == "unknown":
            errors.append(f"{prefix}.hint must be a known string")
        purpose = entry.get("purpose")
        if purpose not in _V9_TASK_PURPOSES:
            errors.append(f"{prefix}.purpose must be one of {list(_V9_TASK_PURPOSES)}")
        else:
            purposes.add(purpose)
    for required in _V9_REQUIRED_PURPOSES:
        if required not in purposes:
            errors.append(f"v9 work must define at least one {required} task type")
    return errors


def _v10_work_errors(work: object, agents: set[str]) -> list[str]:
    if not isinstance(work, dict) or not work:
        return ["v10 work must be a non-empty object"]
    errors: list[str] = []
    expected_fields = {"agent", "model", "effort", "fallbacks", "label", "hint"}
    for task, entry in work.items():
        if not isinstance(task, str) or not TASK_ID_RE.fullmatch(task):
            errors.append(f"work.{task} id must be a lowercase ASCII slug")
        elif task in RESERVED_TASK_IDS:
            errors.append(f"work.{task} id is reserved: {task}")
        prefix = f"work.{task}"
        if not isinstance(entry, dict) or set(entry) != expected_fields:
            errors.append(f"{prefix} must define exactly {sorted(expected_fields)}")
            continue
        errors.extend(
            _cell_errors(
                prefix,
                {k: entry[k] for k in ("agent", "model", "effort", "fallbacks")},
                agents,
                "fallbacks",
            )
        )
        label = entry.get("label")
        if not isinstance(label, str) or not label.strip() or label.strip().lower() == "unknown":
            errors.append(f"{prefix}.label must be a known non-empty string")
        hint = entry.get("hint")
        if not isinstance(hint, str) or hint.strip().lower() == "unknown":
            errors.append(f"{prefix}.hint must be a known string")
    return errors


def _v11_groups_errors(groups: object, agents: set[str]) -> list[str]:
    if not isinstance(groups, dict):
        return ["groups must be an object"]
    errors: list[str] = []
    expected_fields = {"label", "routing", "members", "off"}
    for gid, entry in groups.items():
        if not isinstance(gid, str) or not TASK_ID_RE.fullmatch(gid):
            errors.append(f"groups.{gid} id must be a lowercase ASCII slug")
        elif gid in RESERVED_TASK_IDS:
            errors.append(f"groups.{gid} id is reserved: {gid}")
        prefix = f"groups.{gid}"
        if not isinstance(entry, dict) or set(entry) != expected_fields:
            errors.append(f"{prefix} must define exactly {sorted(expected_fields)}")
            continue
        label = entry.get("label")
        if not isinstance(label, str) or not label.strip() or label.strip().lower() == "unknown":
            errors.append(f"{prefix}.label must be a known non-empty string")
        routing = entry.get("routing")
        if routing not in GROUP_ROUTINGS:
            errors.append(f"{prefix}.routing must be one of {list(GROUP_ROUTINGS)}")
        members = entry.get("members")
        if not isinstance(members, list) or not members:
            errors.append(f"{prefix}.members must be a non-empty list")
            continue
        for i, item in enumerate(members):
            if isinstance(item, dict) and set(item) == {"group"}:
                ref = item.get("group")
                if not isinstance(ref, str) or ref not in groups:
                    errors.append(f"{prefix}.members.{i}.group references unknown group: {ref}")
            else:
                errors.extend(_entry_errors(f"{prefix}.members.{i}", item, agents))
        off = entry.get("off")
        if not isinstance(off, list):
            errors.append(f"{prefix}.off must be a list of member indices")
        else:
            seen_off: set[int] = set()
            for idx in off:
                if type(idx) is not int or idx < 0 or idx >= len(members):
                    errors.append(f"{prefix}.off contains out-of-range index: {idx}")
                elif idx in seen_off:
                    errors.append(f"{prefix}.off contains duplicate index: {idx}")
                else:
                    seen_off.add(idx)
    # 环检测（含嵌套组引用）
    if not errors:
        def _has_cycle(node: str, stack: set[str]) -> bool:
            if node in stack:
                return True
            nxt = stack | {node}
            for item in groups[node]["members"]:
                if isinstance(item, dict) and "group" in item:
                    if _has_cycle(item["group"], nxt):
                        return True
            return False
        for gid in groups:
            if _has_cycle(gid, set()):
                errors.append(f"groups.{gid} contains a cycle")
    return errors


def _v11_work_errors(work: object, groups: object, agents: set[str]) -> list[str]:
    if not isinstance(work, dict) or not work:
        return ["v11 work must be a non-empty object"]
    errors: list[str] = []
    inline_fields = {"agent", "model", "effort", "fallbacks", "label", "hint"}
    group_fields = {"group", "label", "hint"}
    valid_groups = groups if isinstance(groups, dict) else {}
    for task, entry in work.items():
        if not isinstance(task, str) or not TASK_ID_RE.fullmatch(task):
            errors.append(f"work.{task} id must be a lowercase ASCII slug")
        elif task in RESERVED_TASK_IDS:
            errors.append(f"work.{task} id is reserved: {task}")
        prefix = f"work.{task}"
        if not isinstance(entry, dict):
            errors.append(f"{prefix} must be an object")
            continue
        fields = set(entry) - {"executor"}
        if "group" in entry:
            if fields != group_fields:
                errors.append(f"{prefix} must define exactly {sorted(group_fields)} (+ optional executor)")
                continue
            ref = entry.get("group")
            if not isinstance(ref, str) or ref not in valid_groups:
                errors.append(f"{prefix}.group references unknown group: {ref}")
        else:
            if fields != inline_fields:
                errors.append(f"{prefix} must define exactly {sorted(inline_fields)} (+ optional executor)")
                continue
            errors.extend(
                _cell_errors(
                    prefix,
                    {k: entry[k] for k in ("agent", "model", "effort", "fallbacks")},
                    agents,
                    "fallbacks",
                )
            )
        label = entry.get("label")
        if not isinstance(label, str) or not label.strip() or label.strip().lower() == "unknown":
            errors.append(f"{prefix}.label must be a known non-empty string")
        hint = entry.get("hint")
        if not isinstance(hint, str) or hint.strip().lower() == "unknown":
            errors.append(f"{prefix}.hint must be a known string")
        if "executor" in entry:
            target = entry["executor"]
            if not isinstance(target, str) or target not in work:
                errors.append(f"{prefix}.executor references unknown work type: {target}")
            elif target == task:
                errors.append(f"{prefix}.executor cannot reference itself")
            elif isinstance(work[target], dict) and "executor" in work[target]:
                errors.append(f"{prefix}.executor target work.{target} must execute directly (no executor chain)")
    return errors


def route_state_path() -> Path:
    return Path.home() / ".config/delivery-pipeline/route-state.json"


def expand_group(document: dict, group_id: str, *, _seen: frozenset[str] = frozenset()) -> list[ModelTriple]:
    """展开模型组的未停用成员（支持嵌套组），返回有序 ModelTriple 列表。"""
    groups = document.get("groups") or {}
    if group_id not in groups:
        raise ValueError(f"group not defined in config: {group_id}")
    if group_id in _seen:
        raise ValueError(f"groups.{group_id} contains a cycle")
    group = groups[group_id]
    disabled = set(group.get("off") or ())
    active: list[ModelTriple] = []
    for i, item in enumerate(group["members"]):
        if i in disabled:
            continue
        if isinstance(item, dict) and "group" in item:
            active.extend(expand_group(document, item["group"], _seen=_seen | {group_id}))
        else:
            active.append(triple(item))
    if not active:
        raise ValueError(f"group has no active members: {group_id}")
    return active


def _rotate_candidates(
    group_id: str,
    active: list[ModelTriple],
    *,
    advance: bool = True,
    state_path: Path | None = None,
) -> list[ModelTriple]:
    path = (state_path or route_state_path()).expanduser()
    state: dict[str, int] = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                state = {k: v for k, v in loaded.items() if isinstance(k, str) and type(v) is int and v >= 0}
        except (OSError, ValueError):
            state = {}
    cursor = state.get(group_id, 0) % len(active)
    ordered = active[cursor:] + active[:cursor]
    if advance:
        state[group_id] = (cursor + 1) % len(active)
        path.parent.mkdir(parents=True, exist_ok=True)
        with config_lock(path):
            handle, temp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
            try:
                with os.fdopen(handle, "w", encoding="utf-8") as temp:
                    json.dump(state, temp, ensure_ascii=False, indent=2)
                    temp.write("\n")
                    temp.flush()
                    os.fsync(temp.fileno())
                os.replace(temp_name, path)
            except OSError:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass
                raise
    return ordered


def _different_family_candidates(
    document: dict,
    active: list[ModelTriple],
    avoid_vendors: list[str | None] | None,
) -> list[ModelTriple]:
    if not avoid_vendors or not all(avoid_vendors):
        return active
    avoid = set(avoid_vendors)
    for i, item in enumerate(active):
        vendor = model_vendor(document, item["agent"], item["model"])
        if vendor and vendor not in avoid:
            return [item, *active[:i], *active[i + 1 :]]
    return active


def normalize_work_entries(document: dict) -> dict[str, dict]:
    """将合法 CLI v6–v11 配置的 work 在内存中统一为最新视图，不修改输入。"""
    errors = validate_document(document, "cli")
    if errors:
        raise ValueError("; ".join(errors))
    if document["version"] in (10, 11):
        return copy.deepcopy(document["work"])
    if document["version"] == 9:
        return {
            task: {
                **triple(entry),
                "fallbacks": copy.deepcopy(entry["fallbacks"]),
                "label": entry["label"],
                "hint": entry["hint"],
            }
            for task, entry in document["work"].items()
        }
    normalized: dict[str, TaskTypeEntry] = {}
    for task, entry in document["work"].items():
        meta = DEFAULT_TASK_META.get(task) or _LEGACY_OPTIONAL_TASK_META[task]
        normalized[task] = {
            **triple(entry),
            "fallbacks": copy.deepcopy(entry.get("fallbacks", [])),
            "label": meta["label"],
            "hint": meta["hint"],
        }
    return normalized


def task_catalog(document: dict) -> list[dict[str, str]]:
    """导出给协调器 Agent 阅读的纯文本任务目录（id / label / hint）。"""
    work = normalize_work_entries(document)
    return [
        {"id": task, "label": entry["label"], "hint": entry["hint"],
         **({"executor": entry["executor"]} if "executor" in entry else {})}
        for task, entry in work.items()
    ]


def resolve_planning_task(document: dict) -> str:
    """解析默认规划入口任务类型：仅识别显式存在的 planning，缺失时列出当前可用任务。"""
    work = normalize_work_entries(document)
    if "planning" in work:
        return "planning"
    raise ValueError(
        f"task type not defined in config: planning (available: {', '.join(work)})"
    )


def _parse_json_with_duplicates(raw: str | bytes) -> tuple[object, list[str]]:
    """解析 JSON 并记录任意对象中的重复键，不静默吞掉后值覆盖前值。"""
    duplicates: list[str] = []

    def _pairs_hook(pairs: list[tuple[str, object]]) -> dict:
        result: dict = {}
        for key, value in pairs:
            if key in result:
                duplicates.append(f"duplicate key: {key}")
            result[key] = value
        return result

    return json.loads(raw, object_pairs_hook=_pairs_hook), duplicates


def _cell_errors(prefix, value, agents, listing=None):
    if listing is None:
        return _entry_errors(prefix, value, agents)
    if not isinstance(value, dict) or set(value) != {"agent", "model", "effort", listing}:
        return [f"{prefix} must define exactly agent, model, effort, {listing}"]
    errors = _entry_errors(prefix, triple(value), agents)
    items = value[listing]
    if not isinstance(items, list):
        return errors + [f"{prefix}.{listing} must be a list"]
    for i, item in enumerate(items):
        errors.extend(_entry_errors(f"{prefix}.{listing}.{i}", item, agents))
    return errors


def _family_errors(families: object) -> list[str]:
    import re
    if not isinstance(families, dict):
        return ["model_families must be an object"]
    errors = []
    for agent, models in families.items():
        if agent not in CLI_AGENTS or not isinstance(models, dict):
            errors.append("family declarations require an exact CLI agent and native model map")
            continue
        for model, value in models.items():
            if (not isinstance(model, str) or not model.strip()
                    or not isinstance(value, dict) or set(value) != {"family", "source"}
                    or value.get("source") != "user_declared"
                    or not isinstance(value.get("family"), str)
                    or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", value["family"], re.ASCII)):
                errors.append("family must be a normalized ASCII slug with user_declared source")
    return errors


def family_declaration(document: dict, agent: str, native_model: str) -> dict | None:
    """精确用户覆盖；effort 不参与身份，未声明时由 model_vendor 查对照表。"""
    return copy.deepcopy(document.get("model_families", {}).get(agent, {}).get(native_model))


VENDOR_PREFIXES: tuple[tuple[str, str], ...] = (
    ('gpt-', 'openai'), ('o1', 'openai'), ('o3', 'openai'), ('o4', 'openai'),
    ('claude-', 'anthropic'), ('gemini-', 'google'), ('kimi-', 'moonshot'),
    ('grok-', 'xai'), ('deepseek-', 'deepseek'),
)
ReviewOutcome = Literal['different', 'no_different_family', 'unrecognized', 'none_runnable']


def model_vendor(document: dict, agent: str, model: str) -> str | None:
    """手动覆盖优先；剥离路由和上下文后缀后查内置厂商表。"""
    declaration = family_declaration(document, agent, model)
    if declaration:
        return declaration['family']
    name = model.rsplit('/', 1)[-1].split('@', 1)[0].lower()
    return next((vendor for prefix, vendor in VENDOR_PREFIXES if name.startswith(prefix)), None)


def choose_review_candidate(pool: list[dict], runnable: list[bool],
                            pool_vendors: list[str | None],
                            implementation_vendors: list[str | None]) -> tuple[int | None, ReviewOutcome]:
    """运行时与预览共用的顺序选择；没有完整厂商证据时按顺序回退。"""
    available = [i for i in range(len(pool)) if runnable[i]]
    if not available:
        return None, 'none_runnable'
    for i in available:
        if (pool_vendors[i] and implementation_vendors and all(implementation_vendors)
                and pool_vendors[i] not in implementation_vendors):
            return i, 'different'
    unknown = not implementation_vendors or any(v is None for v in [*pool_vendors, *implementation_vendors])
    return available[0], 'unrecognized' if unknown else 'no_different_family'


def preview_review_choice(document: dict, evidence: dict) -> dict:
    """按当前草稿全部工作任务类型主模型预计；不探测、不修改输入。"""
    work = normalize_work_entries(document)
    if (not isinstance(evidence, dict) or not evidence.get('request_id')
            or not evidence.get('observed_at') or not isinstance(evidence.get('sources'), dict)
            or not isinstance(evidence.get('capabilities'), dict)):
        raise ValueError('preview-review requires complete current probe evidence')
    implementations: list[ModelTriple] = []
    for entry in work.values():
        if "group" in entry:
            try:
                implementations.append(expand_group(document, entry["group"])[0])
            except ValueError:
                pass
        else:
            implementations.append(triple(entry))
    axes = {axis: [triple(cell), *cell['candidates']]
            for axis, cell in document['review']['whole-change'].items() if cell['candidates']}
    for identity in [*implementations, *(item for pool in axes.values() for item in pool)]:
        agent = identity['agent']
        source = evidence['sources'].get(agent, {})
        capability = evidence['capabilities'].get(agent)
        if (source.get('status') != 'ok' or not isinstance(capability, dict)
                or not isinstance(capability.get('binary'), bool)
                or not isinstance(capability.get('models'), dict)):
            raise ValueError('preview-review requires complete probe source for ' + agent)
    vendors = [model_vendor(document, x['agent'], x['model']) for x in implementations]
    result = {}
    for axis, pool in axes.items():
        pool_vendors = [model_vendor(document, x['agent'], x['model']) for x in pool]
        runnable = [not capability_errors(**x, evidence=evidence['capabilities']) for x in pool]
        index, outcome = choose_review_candidate(pool, runnable, pool_vendors, vendors)
        unknown = [x for x, vendor in zip([*implementations, *pool], [*vendors, *pool_vendors]) if vendor is None]
        result[axis] = {'selected': pool[index] if index is not None else None,
                        'selected_index': index, 'outcome': outcome,
                        'unrecognized': [x for i, x in enumerate(unknown) if x not in unknown[:i]]}
    return result


DEFAULT_LIMITS = {"parallel": 4, "max_turns": 100}


def read_limits(config: dict) -> dict:
    if config.get("version") in (6, 7):
        return DEFAULT_LIMITS.copy()
    if config.get("version") not in (8, 9, 10, 11):
        raise ValueError("dispatch requires CLI config v6, v7, v8, v9, v10 or v11")
    limits = config.get("dispatch")
    if not isinstance(limits, dict) or set(limits) != set(DEFAULT_LIMITS):
        raise ValueError("dispatch must define exactly parallel and max_turns")
    for key, value in limits.items():
        if type(value) is not int or value < 1:
            raise ValueError(f"dispatch.{key} must be a positive integer")
    return limits.copy()


def apply_limits(config: dict, limits: dict) -> dict:
    if isinstance(config, dict) and config.get("version") in (6, 7, 8, 9, 10, 11):
        errors = validate_document(config, "cli")
        if errors:
            raise ValueError("; ".join(errors))
        migrated = copy.deepcopy(config)
        if migrated["version"] == 6:
            migrated.update(version=7, model_families={})
        if migrated["version"] == 7:
            migrated.update(version=8, dispatch=DEFAULT_LIMITS.copy())
    else:
        migrated, transport = migrate_document(config)
        if transport != "cli":
            raise ValueError("dispatch requires CLI config")
    migrated["dispatch"] = limits
    migrated["dispatch"] = read_limits(migrated)
    return migrated


def validate_document(document: object, transport: str = "cli") -> list[str]:
    """只检查 CLI v6–v11 / App v5 结构，不探测或修改用户配置。transport 为 cli 或 app。"""
    if transport not in ("cli", "app"):
        return ["transport must be cli or app"]
    agents = CLI_AGENTS if transport == "cli" else {"codex-app"}
    errors: list[str] = []
    if not isinstance(document, dict):
        return ["top-level value must be an object"]
    top_level = {"version", "work", "modes", "review"}
    if transport == "cli" and document.get("version") in (8, 9, 10, 11):
        top_level.add("dispatch")
        try:
            read_limits(document)
        except ValueError as error:
            errors.append(str(error))
    if transport == "cli" and document.get("version") in (7, 8, 9, 10, 11):
        top_level.add("model_families")
    if transport == "cli" and document.get("version") == 11:
        top_level.add("groups")
    if transport == "app":
        top_level = top_level | {"default_mode"}
    if set(document) != top_level:
        errors.append(f"top-level keys must be exactly {sorted(top_level)}")
    if transport == "cli" and "default_mode" in document:
        errors.append("default_mode is App-only; CLI 默认计划来自 work 项")
    if document.get("version") not in ((6, 7, 8, 9, 10, 11) if transport == "cli" else (5,)):
        errors.append(
            "unsupported version; older configs need model_config.py migrate"
        )
    if transport == "cli" and document.get("version") in (7, 8, 9, 10, 11):
        errors.extend(_family_errors(document.get("model_families")))
    if transport == "cli" and document.get("version") == 11:
        errors.extend(_v11_groups_errors(document.get("groups"), agents))
    work = document.get("work")
    if transport == "cli" and document.get("version") == 11:
        errors.extend(_v11_work_errors(work, document.get("groups"), agents))
    elif transport == "cli" and document.get("version") == 10:
        errors.extend(_v10_work_errors(work, agents))
    elif transport == "cli" and document.get("version") == 9:
        errors.extend(_v9_work_errors(work, agents))
    elif not isinstance(work, dict):
        errors.append("work must be an object")
    else:
        if not set(work) <= TASK_TYPES:
            errors.append(f"work keys must be known task types: {sorted(TASK_TYPES)}")
        required = CLI_REQUIRED_WORK if transport == "cli" else APP_REQUIRED_WORK
        if not required <= set(work):
            errors.append(
                f"{transport} config must define task types {sorted(required)}"
            )
        for task in sorted(set(work) & TASK_TYPES):
            errors.extend(_cell_errors(f"work.{task}", work[task], agents, "fallbacks" if transport == "cli" and task in CLI_REQUIRED_WORK else None))
    modes = document.get("modes")
    if not isinstance(modes, dict):
        errors.append("modes must be an object")
    elif transport == "app" and not modes:
        errors.append("app modes must be a non-empty object")
    else:
        for name, mode in sorted(modes.items()):
            prefix = f"modes.{name}"
            if not isinstance(name, str) or not name.strip():
                errors.append("mode names must be non-empty strings")
            if not isinstance(mode, dict) or set(mode) != {"kind", "agents"}:
                errors.append(f"{prefix} must define exactly kind and agents")
                continue
            if mode["kind"] not in KINDS:
                errors.append(f"{prefix}.kind must equal staged or direct")
            elif mode["kind"] != "direct":
                errors.append(f"{prefix}.kind must equal direct; CLI 与 App 只跑 direct")
            plans = mode["agents"]
            if not isinstance(plans, dict) or not plans:
                errors.append(f"{prefix}.agents must be a non-empty object")
                continue
            if transport == "app" and set(plans) != {"codex-app"}:
                errors.append(f"{prefix}.agents keys must be exactly ['codex-app']")
            elif not set(plans) <= agents:
                errors.append(
                    f"{prefix}.agents keys must be known agents {sorted(agents)}"
                )
            for agent, plan in plans.items():
                if not isinstance(plan, dict) or set(plan) != set(STAGES):
                    errors.append(
                        f"{prefix}.agents.{agent} must define starting, execution, direct"
                    )
                    continue
                for stage in STAGES:
                    errors.extend(
                        _pair_errors(
                            f"{prefix}.agents.{agent}.{stage}", plan.get(stage)
                        )
                    )
    if transport == "app":
        default_mode = document.get("default_mode")
        if (
            not isinstance(default_mode, str)
            or not isinstance(modes, dict)
            or default_mode not in modes
        ):
            errors.append("default_mode must name an existing mode")
    review = document.get("review")
    if not isinstance(review, dict) or set(review) != set(REVIEW_SCOPES):
        errors.append(f"review must define exactly {list(REVIEW_SCOPES)}")
    else:
        for scope in REVIEW_SCOPES:
            axes = review[scope]
            if not isinstance(axes, dict) or set(axes) != set(REVIEW_AXES):
                errors.append(f"review.{scope} must define exactly {list(REVIEW_AXES)}")
                continue
            for axis in REVIEW_AXES:
                errors.extend(
                    _cell_errors(f"review.{scope}.{axis}", axes[axis], agents, "candidates" if transport == "cli" else None)
                )
    return errors


def validate_path(path: Path) -> list[str]:
    try:
        document, dup_errors = _parse_json_with_duplicates(path.expanduser().read_text())
        return dup_errors + validate_document(document)
    except FileNotFoundError:
        return [f"config file not found: {path.expanduser()}"]
    except json.JSONDecodeError as error:
        return [f"invalid JSON: {error}"]


def show(path: Path) -> dict:
    """离线快照：只读原字节，不采集能力，不初始化或迁移。"""
    path = path.expanduser().absolute()
    result = {"api_version": 1, "path": str(path), "file_state": "ready",
              "base_hash": None, "config": None,
              "validation": {"valid": False, "errors": []}, "cells": {}}
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        result["file_state"] = "missing"
        return result
    except OSError:
        result["file_state"] = "unreadable"
        return result
    result["base_hash"] = hashlib.sha256(raw).hexdigest()
    try:
        document, dup_errors = _parse_json_with_duplicates(raw)
    except (ValueError, UnicodeError):
        result["file_state"] = "invalid_json"
        return result
    result["config"] = document
    errors = dup_errors + validate_document(document)
    result["validation"] = {"valid": not errors, "errors": errors}
    if isinstance(document, dict) and document.get("version") not in (6, 7, 8, 9, 10, 11):
        result["file_state"] = "unsupported_version"
    elif errors:
        result["file_state"] = "invalid_schema"
    else:
        work_tasks = (
            list(document["work"])
            if document.get("version") in (9, 10, 11)
            else sorted(CLI_REQUIRED_WORK)
        )
        result["cells"] = {
            **{f"work.{task}": {"status": "unknown"} for task in work_tasks},
            **{f"review.{scope}.{axis}": {"status": "unknown"}
               for scope in REVIEW_SCOPES for axis in REVIEW_AXES},
        }
    return result


def cli_config_path() -> Path:
    return Path.home() / '.config/delivery-pipeline/model-roles.json'


def load_document(path: Path) -> dict:
    document, dup_errors = _parse_json_with_duplicates(path.expanduser().read_text())
    errors = dup_errors + validate_document(document)
    if errors:
        raise ValueError("; ".join(errors))
    return document


def _validate_legacy_cli(document: object) -> list[str]:
    """旧 version 2/3 CLI 配置的结构检查，仅作 migrate 输入。"""
    errors: list[str] = []
    if not isinstance(document, dict):
        return ["top-level value must be an object"]
    version = document.get("version")
    if version not in (2, 3):
        return ["legacy CLI config version must equal 2 or 3"]
    roles = document.get("roles")
    if not isinstance(roles, dict) or set(roles) != LEGACY_ROLES:
        return [f"legacy roles keys must be exactly {sorted(LEGACY_ROLES)}"]
    for role in sorted(LEGACY_ROLES):
        errors.extend(_entry_errors(f"roles.{role}", roles[role], LEGACY_CLI_AGENTS))
    if version == 3:
        execution = document.get("execution")
        if not isinstance(execution, dict) or set(execution) != LEGACY_CLI_AGENTS:
            return errors + [f"execution must define exactly {sorted(LEGACY_CLI_AGENTS)}"]
        for agent, plan in sorted(execution.items()):
            prefix = f"execution.{agent}"
            if not isinstance(plan, dict) or set(plan) != {"default_mode", *STAGES}:
                errors.append(
                    f"{prefix} must define default_mode, starting, execution, direct"
                )
                continue
            if plan.get("default_mode") not in KINDS:
                errors.append(f"{prefix}.default_mode must equal staged or direct")
            for stage in STAGES:
                errors.extend(_pair_errors(f"{prefix}.{stage}", plan.get(stage)))
    return errors


def _validate_legacy_app(document: object) -> list[str]:
    """旧 version 1 App 配置的结构检查，仅作 migrate 输入。"""
    errors: list[str] = []
    if not isinstance(document, dict):
        return ["top-level value must be an object"]
    if document.get("version") != 1:
        return ["legacy App config version must equal 1"]
    work = document.get("work")
    if not isinstance(work, dict) or set(work) != APP_REQUIRED_WORK:
        errors.append(
            f"legacy App work keys must be exactly {sorted(APP_REQUIRED_WORK)}"
        )
    else:
        for task, value in work.items():
            errors.extend(_pair_errors(f"work.{task}", value))
    modes = document.get("modes")
    if not isinstance(modes, dict) or not modes:
        errors.append("legacy App modes must be a non-empty object")
    else:
        for name, mode in modes.items():
            prefix = f"modes.{name}"
            if (
                not isinstance(mode, dict)
                or set(mode) != {"kind", "phase_plan"}
                or mode.get("kind") not in KINDS
            ):
                errors.append(f"{prefix} must define kind staged|direct and phase_plan")
                continue
            plan = mode["phase_plan"]
            if not isinstance(plan, dict) or set(plan) != set(STAGES):
                errors.append(
                    f"{prefix}.phase_plan must define starting, execution, direct"
                )
                continue
            for stage in STAGES:
                errors.extend(
                    _pair_errors(f"{prefix}.phase_plan.{stage}", plan.get(stage))
                )
    if document.get("default_mode") not in (modes or {}):
        errors.append("legacy App default_mode must name an existing mode")
    review = document.get("review")
    if not isinstance(review, dict) or set(review) != set(REVIEW_SCOPES):
        errors.append(f"legacy App review must define exactly {list(REVIEW_SCOPES)}")
    else:
        for scope in REVIEW_SCOPES:
            axes = review[scope]
            if not isinstance(axes, dict) or set(axes) != set(REVIEW_AXES):
                errors.append(
                    f"legacy App review.{scope} must define exactly {list(REVIEW_AXES)}"
                )
                continue
            for axis in REVIEW_AXES:
                errors.extend(_pair_errors(f"review.{scope}.{axis}", axes[axis]))
    legacy = document.get("legacy_execution")
    if not isinstance(legacy, dict) or set(legacy) != LEGACY_EXECUTION_KEYS:
        errors.append(
            f"legacy App legacy_execution keys must be exactly {sorted(LEGACY_EXECUTION_KEYS)}"
        )
    else:
        for key, value in legacy.items():
            errors.extend(_pair_errors(f"legacy_execution.{key}", value))
    return errors


def _migrate_v4_cli(document: dict) -> tuple[dict, str]:
    """CLI v4 → v5：work 项收回模型权威；starting≠execution 的 staged 计划无法直跑，报错。"""
    modes = document.get("modes")
    default_mode = document.get("default_mode")
    if not isinstance(modes, dict) or not isinstance(modes.get(default_mode), dict):
        raise ValueError(
            "v4 default_mode must name an existing mode; rerun delivery-pipeline-setup"
        )
    mode = modes[default_mode]
    kind = mode.get("kind")
    plans = mode.get("agents")
    plans = plans if isinstance(plans, dict) else {}
    work: dict[str, dict] = {}
    for task, raw in document.get("work", {}).items():
        entry = dict(raw) if isinstance(raw, dict) else raw
        if task in IMPLEMENTATION_TASKS and isinstance(entry, dict):
            plan = plans.get(entry.get("agent"))
            if not isinstance(plan, dict):
                raise ValueError(
                    f"v4 default_mode 缺少 work.{task} 的 agent 计划；rerun "
                    "delivery-pipeline-setup"
                )
            pair = {"model": entry.get("model"), "effort": entry.get("effort")}
            if kind == "staged":
                if plan.get("starting") != pair:
                    raise ValueError(
                        f"v4 work.{task} 与 default_mode starting 冲突；rerun "
                        "delivery-pipeline-setup"
                    )
                if plan.get("execution") != pair:
                    raise ValueError(
                        f"v4 work.{task} 的 staged execution 已移除（CLI 只跑 direct）；"
                        "rerun delivery-pipeline-setup"
                    )
            elif plan.get("direct") != pair:
                raise ValueError(
                    f"v4 work.{task} 与 default_mode direct 冲突；rerun "
                    "delivery-pipeline-setup"
                )
        work[task] = entry
    migrated = {
        "version": 5,
        "work": work,
        "modes": {
            name: {**mode, "kind": "direct"} for name, mode in modes.items()
        },
        "review": document.get("review"),
    }
    errors = validate_document(migrate_document(migrated)[0], "cli")
    if errors:
        raise ValueError("migration produced invalid config: " + "; ".join(errors))
    return migrated, "cli"


def migrate_document(document: dict) -> tuple[dict, str]:
    if not isinstance(document, dict):
        raise ValueError("unrecognized config")
    is_app = "default_mode" in document and any(
        isinstance(c, dict) and c.get("agent") == "codex-app"
        for c in document.get("work", {}).values())
    if document.get("version") in (6, 7, 8, 9, 10, 11) or (document.get("version") == 5 and is_app):
        transport = "app" if is_app else "cli"
        errors = validate_document(document, transport)
        if errors: raise ValueError("; ".join(errors))
        migrated = copy.deepcopy(document)
        if transport == "cli" and migrated["version"] == 6:
            migrated.update(version=7, model_families={})
        if transport == "cli" and migrated["version"] == 7:
            migrated.update(version=8, dispatch=DEFAULT_LIMITS.copy())
        if transport == "cli" and migrated["version"] in (8, 9):
            migrated["work"] = normalize_work_entries(migrated)
            migrated["version"] = 10
        if transport == "cli" and migrated["version"] == 10:
            migrated["groups"] = {}
            migrated["version"] = 11
        return migrated, transport
    if document.get("version") == 5:
        for c in [*document.get("work", {}).values(), *(c for axes in document.get("review", {}).values() for c in axes.values())]:
            errors = _entry_errors("legacy cell", c, CLI_AGENTS)
            if errors: raise ValueError("; ".join(errors))
        migrated, transport = copy.deepcopy(document), "cli"
    else:
        migrated, transport = _migrate_legacy_document(document)
    if transport == "cli":
        migrated["version"] = 6
        for task in CLI_REQUIRED_WORK:
            migrated["work"][task]["fallbacks"] = []
        for axes in migrated["review"].values():
            for c in axes.values(): c["candidates"] = []
    if transport == "cli":
        migrated.update(version=8, model_families={}, dispatch=DEFAULT_LIMITS.copy())
        migrated["work"] = normalize_work_entries(migrated)
        migrated["groups"] = {}
        migrated["version"] = 11
    errors = validate_document(migrated, transport)
    if errors: raise ValueError("; ".join(errors))
    return migrated, transport


def _migrate_legacy_document(document: dict) -> tuple[dict, str]:
    """旧转换阶段到 version 5；返回 (新配置, transport)。不改已有 lane。"""
    if not isinstance(document, dict):
        raise ValueError(
            "unrecognized config version; migrate supports CLI v2/v3/v4 and App v1/v4"
        )
    version = document.get("version")
    if version == 5:
        raise ValueError("config is already version 5")
    if version == 4:
        # v4 实例没有显式 transport 标记；按 App 独有特征识别，失败时按 CLI 处理。
        is_app = "legacy_execution" in document or (
            isinstance(document.get("work"), dict)
            and any(
                isinstance(entry, dict) and entry.get("agent") == "codex-app"
                for entry in document["work"].values()
            )
        )
        if is_app:
            migrated = {**document, "version": 5}
            errors = validate_document(migrated, "app")
            if errors:
                raise ValueError(
                    "migration produced invalid config: " + "; ".join(errors)
                )
            return migrated, "app"
        return _migrate_v4_cli(document)
    if version in (2, 3):
        errors = _validate_legacy_cli(document)
        if errors:
            raise ValueError("; ".join(errors))
        roles = document["roles"]
        review_triple = dict(roles["review"])
        review = {
            scope: {axis: dict(review_triple) for axis in REVIEW_AXES}
            for scope in REVIEW_SCOPES
        }
        work: dict[str, dict] = {}
        for task in sorted(LEGACY_ROLES - {"review"}):
            entry = dict(roles[task])
            if version == 3 and task in IMPLEMENTATION_TASKS:
                plan = document["execution"][entry["agent"]]
                pair = {"model": entry["model"], "effort": entry["effort"]}
                if plan["default_mode"] == "staged":
                    if plan["starting"] != pair:
                        raise ValueError(
                            f"legacy roles.{task} 与 staged starting 冲突；rerun "
                            "delivery-pipeline-setup"
                        )
                    if plan["execution"] != pair:
                        raise ValueError(
                            f"legacy roles.{task} 的 staged execution 已移除（CLI 只跑 direct）；"
                            "rerun delivery-pipeline-setup"
                        )
                elif plan["direct"] != pair:
                    raise ValueError(
                        f"legacy roles.{task} 与 direct 计划冲突；rerun "
                        "delivery-pipeline-setup"
                    )
            work[task] = entry
        migrated = {"version": 5, "work": work, "modes": {}, "review": review}
        errors = validate_document(migrate_document(migrated)[0], "cli")
        if errors:
            raise ValueError(
                "migration produced invalid config: " + "; ".join(errors)
            )
        return migrated, "cli"
    if version == 1:
        errors = _validate_legacy_app(document)
        if errors:
            raise ValueError("; ".join(errors))
        for name, mode in document["modes"].items():
            plan = mode["phase_plan"]
            if mode["kind"] == "staged" and plan["starting"] != plan["execution"]:
                raise ValueError(
                    f"App v1 modes.{name} 的 staged execution 已移除（Prewalk 退役，App 只跑 direct）；"
                    "rerun delivery-pipeline-setup"
                )
        migrated = {
            "version": 5,
            "default_mode": document["default_mode"],
            "work": {
                task: {"agent": "codex-app", **value}
                for task, value in document["work"].items()
            },
            "modes": {
                name: {
                    "kind": "direct",
                    "agents": {"codex-app": mode["phase_plan"]},
                }
                for name, mode in document["modes"].items()
            },
            "review": {
                scope: {
                    axis: {"agent": "codex-app", **value}
                    for axis, value in axes.items()
                }
                for scope, axes in document["review"].items()
            },
        }
        errors = validate_document(migrated, "app")
        if errors:
            raise ValueError(
                "migration produced invalid config: " + "; ".join(errors)
            )
        return migrated, "app"
    raise ValueError(
        "unrecognized config version; migrate supports CLI v2/v3/v4 and App v1/v4"
    )


class Snapshot(TypedDict):
    raw: bytes | None
    base_hash: str | None
    config: object


class ProbeEvidence(TypedDict):
    request_id: str
    observed_at: str
    gateway: dict          # {"status": "ok" | "unreachable"}
    capabilities: dict
    sources: dict


class Applied(TypedDict):
    status: Literal["applied"]
    changed: bool
    base_hash: str
    config: dict


class Rejected(TypedDict):
    status: Literal["rejected"]
    error: dict


class Unverified(TypedDict):
    status: Literal["commit_unverified"]
    error: dict
    expected_hash: str | None


CommitResult = Applied | Rejected | Unverified


class ConfigRejected(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class CommitUnverified(OSError):
    def __init__(self, result: Unverified):
        super().__init__(result["error"]["message"])
        self.result = result


def read_snapshot(path: Path) -> Snapshot:
    """hash 只来自实际原字节；坏 JSON 仍可绑定显式修复的基线。"""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return {"raw": None, "base_hash": None, "config": None}
    try:
        config = json.loads(raw)
    except (ValueError, UnicodeError):
        config = None
    return {"raw": raw, "base_hash": hashlib.sha256(raw).hexdigest(), "config": config}


@contextmanager
def config_lock(path: Path):
    # sidecar 永不删除；锁住被 replace 的 inode 会让合作进程失去互斥。
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(path.name + ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def configuration_transaction(
    path: Path, prepare: Callable[[Snapshot], dict]
) -> CommitResult:
    """共享写入 Interface：prepare 在锁内核对基线/权限，返回完整合法候选。

    仅供 canonical configure/migrate/apply 调用；Host 不传 prepare。
    不重试、不回滚；replace 返回后所有读回失败均为待确认。
    """
    path = path.expanduser().resolve()
    committed = False
    expected_hash = None
    temp_name = None
    try:
        with config_lock(path):
            snapshot = read_snapshot(path)
            candidate = prepare(snapshot)
            if snapshot["raw"] is not None and snapshot["config"] == candidate:
                return {"status": "applied", "changed": False,
                        "base_hash": snapshot["base_hash"], "config": snapshot["config"]}
            payload = (json.dumps(candidate, ensure_ascii=False, indent=2) + "\n").encode()
            expected_hash = hashlib.sha256(payload).hexdigest()
            handle, temp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
            with os.fdopen(handle, "wb") as temp:
                temp.write(payload)
                temp.flush()
                os.fsync(temp.fileno())
            os.replace(temp_name, path)
            committed = True
            temp_name = None
            actual = read_snapshot(path)
            if actual["raw"] != payload:
                raise OSError("提交后精确读回不一致")
            return {"status": "applied", "changed": True,
                    "base_hash": actual["base_hash"], "config": actual["config"]}
    except (OSError, ValueError, TypeError) as error:
        if committed:
            return {"status": "commit_unverified", "expected_hash": expected_hash,
                    "error": {"code": "commit_unverified", "message": str(error)}}
        return {"status": "rejected", "error": {
            "code": error.code if isinstance(error, ConfigRejected) else "io_error",
            "message": str(error)}}
    finally:
        if temp_name is not None:
            try:
                os.unlink(temp_name)
            except OSError:
                pass


def _config_entries(document: dict) -> dict:
    entries = {
        "work." + key: triple(value)
        for key, value in document["work"].items()
        if "group" not in value
    }
    for scope, axes in document["review"].items():
        entries.update({f"review.{scope}.{axis}": triple(value) for axis, value in axes.items()})
    for name, mode in document["modes"].items():
        for agent, plan in mode["agents"].items():
            # CLI 只消费 direct；保留的 starting/execution 不恢复执行语义。
            entries[f"modes.{name}.{agent}.direct"] = {"agent": agent, **plan["direct"]}
    return entries


def validate_selection(candidate: dict, previous: object,
                       evidence: ProbeEvidence, request_id: str) -> None:
    errors = validate_document(candidate)
    if errors:
        raise ConfigRejected("invalid_candidate", "; ".join(errors))
    if evidence is not None and (not isinstance(evidence, dict) or not request_id
            or evidence.get("request_id") != request_id
            or not isinstance(evidence.get("observed_at"), str)
            or not evidence["observed_at"].strip()
            or not isinstance(evidence.get("sources"), dict)):
        raise ConfigRejected("capability_unavailable", "需要本次 request-id 的能力证据")
    previous_valid = not validate_document(previous)
    referenced = set()
    for c in candidate["work"].values():
        if "group" not in c:
            for item in [c, *c.get("fallbacks", [])]:
                referenced.add((item["agent"], item["model"]))
    for axes in candidate["review"].values():
        for c in axes.values():
            for item in [c, *c.get("candidates", [])]:
                referenced.add((item["agent"], item["model"]))
    for group in candidate.get("groups", {}).values():
        for item in group.get("members", []):
            if isinstance(item, dict) and "group" not in item:
                referenced.add((item["agent"], item["model"]))
    previous_families = previous.get("model_families", {}) if previous_valid else {}
    for agent, models in candidate.get("model_families", {}).items():
        for model in models:
            if (agent, model) not in referenced and model not in previous_families.get(agent, {}):
                raise ConfigRejected("invalid_candidate", "新声明必须对应配置引用的精确工具和原生模型")
    old_entries = (_config_entries(previous) if previous_valid else {})
    def counts(document, task):
        c = document["work"].get(task)
        if not isinstance(c, dict) or "fallbacks" not in c:
            return Counter()
        return Counter(tuple(item[k] for k in ("agent", "model", "effort")) for item in c["fallbacks"])
    additions = {}
    work_tasks = candidate["work"].keys() if candidate.get("version") in (9, 10, 11) else CLI_REQUIRED_WORK
    for task in work_tasks:
        old = counts(previous, task) if previous_valid else Counter()
        for identity in counts(candidate, task) - old:
            additions[f"work.{task}.fallbacks.{identity}"] = dict(zip(("agent", "model", "effort"), identity))
    if candidate.get("version") == 11:
        def group_counts(document, gid):
            g = (document.get("groups") or {}).get(gid)
            if not isinstance(g, dict):
                return Counter()
            return Counter(
                tuple(item[k] for k in ("agent", "model", "effort"))
                for item in g.get("members", [])
                if isinstance(item, dict) and "group" not in item
            )
        for gid in candidate.get("groups", {}):
            old = group_counts(previous, gid) if previous_valid else Counter()
            for identity in group_counts(candidate, gid) - old:
                additions[f"groups.{gid}.members.{identity}"] = dict(zip(("agent", "model", "effort"), identity))
    for scope in REVIEW_SCOPES:
        for axis in REVIEW_AXES:
            def candidates(document):
                return Counter(tuple(item[k] for k in ("agent", "model", "effort"))
                               for item in document["review"][scope][axis]["candidates"])
            old = candidates(previous) if previous_valid else Counter()
            for identity in candidates(candidate) - old:
                additions[f"review.{scope}.{axis}.candidates.{identity}"] = dict(zip(("agent", "model", "effort"), identity))
    for key, entry in {**_config_entries(candidate), **additions}.items():
        if old_entries.get(key) == entry:
            continue
        if evidence is None:
            raise ConfigRejected("capability_unavailable", "需要本次 request-id 的能力证据")
        source = evidence["sources"].get(entry["agent"], {})
        errors = capability_errors(entry["agent"], entry["model"], entry["effort"],
                                   evidence.get("capabilities"))
        if not isinstance(source, dict) or source.get("status") != "ok":
            errors.append("能力来源未成功")
        if errors:
            raise ConfigRejected("capability_unavailable", key + ": " + "; ".join(errors))


def model_series(model: str):
    if "@" in model:
        return None
    prefix, _, leaf = model.rpartition("/")
    match = re.fullmatch(r"([a-zA-Z-]+)(\d{1,3})(?:([.-])(\d{1,3}))?(-[a-zA-Z][a-zA-Z-]*)?", leaf)
    if not match:
        return None
    name, major, separator, minor, variant = match.groups()
    return (prefix, name, separator or ".", variant), (int(major), int(minor or 0))


def sync_preview(document: dict, evidence: ProbeEvidence, request_id: str) -> dict:
    if validate_document(document) or document["version"] != 11:
        raise ConfigRejected("unsupported_config", "请先迁移到 CLI v11")
    if not isinstance(evidence, dict) or evidence.get("gateway", {}).get("status") != "ok":
        raise ConfigRejected("capability_unavailable", "无法核对本机模型")
    validate_selection(document, document, evidence, request_id)
    result = copy.deepcopy(document)
    unresolved = []

    def refresh(item, path):
        agent, model, effort = item["agent"], item["model"], item["effort"]
        caps = evidence.get("capabilities", {})
        source = evidence["sources"].get(agent, {})
        if source.get("status") != "ok":
            unresolved.append(path)
            return
        current = model_series(model)
        choices = {}
        if current:
            for candidate in caps.get(agent, {}).get("models", {}):
                series = model_series(candidate)
                if series and series[0] == current[0] and series[1] > current[1] and not capability_errors(
                        agent, candidate, effort, caps):
                    choices.setdefault(series[1], []).append(candidate)
        if choices and len(best := choices[max(choices)]) == 1:
            item["model"] = best[0]
        elif capability_errors(agent, model, effort, caps):
            unresolved.append(path)

    for gid, group in result["groups"].items():
        for i, member in enumerate(group["members"]):
            if i not in group["off"] and "group" not in member:
                refresh(member, f"groups.{gid}.members.{i}")
    for task, entry in result["work"].items():
        if "group" not in entry:
            refresh(entry, f"work.{task}")
            for i, fallback in enumerate(entry["fallbacks"]):
                refresh(fallback, f"work.{task}.fallbacks.{i}")
    validate_selection(result, document, evidence, request_id)
    return {"config": result, "unresolved": unresolved}


def configure(path: Path, candidate: dict, base_hash: str | None,
              evidence: ProbeEvidence, request_id: str, *, sync_latest=False) -> CommitResult:
    """setup 的完整编辑权限；桌面 apply 必须另检查只读区，再复用本事务。"""
    def prepare(snapshot: Snapshot) -> dict:
        if snapshot["base_hash"] != base_hash:
            raise ConfigRejected("base_conflict", "配置已变化，请读取最新配置后人工核对")
        previous = snapshot["config"]
        if sync_latest:
            expected = sync_preview(previous, evidence, request_id)["config"]
            if candidate != expected:
                raise ConfigRejected("invalid_candidate", "同步结果已变化，请重新预览")
            return expected
        if (isinstance(previous, dict) and not validate_document(previous)
                and isinstance(candidate, dict) and isinstance(candidate.get("version"), int)
                and candidate["version"] < previous["version"]):
            raise ConfigRejected(
                "invalid_candidate",
                f"不能将配置从 v{previous['version']} 降级到 v{candidate['version']}",
            )
        validate_selection(candidate, previous, evidence, request_id)
        return candidate
    return configuration_transaction(path, prepare)


DESKTOP_CELLS = [*("work." + n for n in ("planning", "design", "frontend", "backend", "testing")),
                 *(f"review.{scope}.{axis}" for scope in ("implementation", "whole-change")
                   for axis in ("standards", "spec"))]


def apply(path: Path, candidate: dict, base_hash: str,
          evidence: ProbeEvidence, request_id: str) -> CommitResult:
    def prepare(snapshot: Snapshot) -> dict:
        previous = snapshot["config"]
        if (snapshot["raw"] is None or validate_document(previous)):
            raise ConfigRejected("unsupported_config", "请让 AI setup 处理当前配置")
        if not base_hash or snapshot["base_hash"] != base_hash:
            raise ConfigRejected("base_conflict", "请显式读取最新设置并人工核对草稿")
        errors = validate_document(candidate)
        if errors:
            raise ConfigRejected("invalid_candidate", "; ".join(errors))
        # v6–v8 仅替换九格的三元组与有序列表；v9/v10/v11 允许维护整个 work 任务类型目录（v11 含 groups），
        # modes 等只读区始终保持原值。
        permitted = copy.deepcopy(previous)
        if candidate["version"] == 11 and permitted["version"] in (6, 7, 8, 9, 10):
            permitted, _ = migrate_document(permitted)
        elif candidate["version"] == 10 and permitted["version"] in (6, 7, 8, 9):
            if permitted["version"] == 6:
                permitted.update(version=7, model_families={})
            if permitted["version"] == 7:
                permitted.update(version=8, dispatch=DEFAULT_LIMITS.copy())
            permitted["work"] = normalize_work_entries(permitted)
            permitted["version"] = 10
        elif candidate["version"] == 9 and permitted["version"] in (6, 7, 8):
            if permitted["version"] == 6:
                permitted.update(version=7, model_families={})
            if permitted["version"] == 7:
                permitted.update(version=8, dispatch=DEFAULT_LIMITS.copy())
            permitted["version"] = 9
        if permitted["version"] == 11:
            permitted["groups"] = copy.deepcopy(candidate["groups"])
        if permitted["version"] in (9, 10, 11):
            permitted["work"] = copy.deepcopy(candidate["work"])
            for scope in REVIEW_SCOPES:
                for axis in REVIEW_AXES:
                    old = permitted["review"][scope][axis]
                    new = candidate["review"][scope][axis]
                    for field in ("agent", "model", "effort"):
                        old[field] = new[field]
                    old["candidates"] = copy.deepcopy(new["candidates"])
        else:
            for key in DESKTOP_CELLS:
                parts = key.split(".")
                old, new = permitted, candidate
                for part in parts:
                    old, new = old[part], new[part]
                for field in ("agent", "model", "effort"):
                    old[field] = new[field]
                if key.startswith("work."):
                    old["fallbacks"] = copy.deepcopy(new["fallbacks"])
                else:
                    old["candidates"] = copy.deepcopy(new["candidates"])
        if permitted["version"] in (7, 8, 9, 10, 11):
            permitted["model_families"] = copy.deepcopy(candidate["model_families"])
        if candidate["version"] in (8, 9, 10, 11):
            permitted = apply_limits(permitted, candidate["dispatch"])
        if permitted != candidate:
            raise ConfigRejected("invalid_candidate", "桌面不能修改只读设置")
        validate_selection(candidate, previous, evidence, request_id)
        return candidate
    return configuration_transaction(path, prepare)


def migrate_path(path: Path) -> dict:
    """迁移范围不变；读取、转换、替换、读回均在共享锁内。"""
    path = path.expanduser()
    transport = None
    migrated = None
    def prepare(snapshot: Snapshot) -> dict:
        nonlocal transport, migrated
        migrated, transport = migrate_document(snapshot["config"])
        return migrated
    result = configuration_transaction(path, prepare)
    if result["status"] == "commit_unverified":
        raise CommitUnverified(result)
    if result["status"] == "rejected":
        raise ConfigRejected(result["error"]["code"], result["error"]["message"])
    return {"migrated": str(path), "transport": transport,
            "default_mode": migrated.get("default_mode"),
            "changed": result["changed"]}


CodexRoute = Literal["gateway", "direct"] | None


def codex_route(config: dict, env: Mapping[str, str]) -> CodexRoute:
    provider = config.get('model_provider', 'openai')
    endpoint = (env.get('OPENAI_BASE_URL') or config.get('openai_base_url', '')
                if provider == 'openai' else
                config.get('model_providers', {}).get(provider, {}).get('base_url', ''))
    if endpoint.rstrip('/') in ('http://127.0.0.1:3425/v1',
                                'http://127.0.0.1:3425/backend-api/codex'):
        return 'gateway'
    if provider == 'openai' and not endpoint:
        return 'direct'
    return None


ClaudeEndpoint = TypedDict('ClaudeEndpoint', {
    'route': Literal['official'] | None, 'base_url': str,
    'credential_kind': Literal['api_key', 'auth_token', 'oauth'] | None,
    'reason': str})


def _unwrap_loopback_upstream(base: str) -> str:
    """从本机透明包装代理地址（如 http://127.0.0.1:18787/bili/https://api.anthropic.com）提取远端 HTTPS 上游。"""
    from urllib.parse import urlsplit
    parsed = urlsplit(base)
    if parsed.hostname not in ('127.0.0.1', 'localhost', '::1'):
        return base
    marker = parsed.path.find('/https://')
    if marker < 0:
        return base
    embedded = parsed.path[marker + 1:]
    target = urlsplit(embedded)
    if target.scheme == 'https' and target.hostname and target.hostname not in ('127.0.0.1', 'localhost', '::1'):
        return embedded.rstrip('/')
    return base


def claude_endpoint(settings: dict, env: Mapping[str, str],
                    oauth: dict | None, now: float) -> ClaudeEndpoint:
    settings_env = settings.get('env', {})
    base = env.get('ANTHROPIC_BASE_URL') or settings_env.get('ANTHROPIC_BASE_URL') or 'https://api.anthropic.com'
    result: ClaudeEndpoint = {'route': None, 'base_url': base,
                             'credential_kind': None, 'reason': ''}
    if base.startswith('http://127.0.0.1:3425'):
        result['reason'] = 'Claude Code 指向本机网关，暂不支持通过网关核对 Claude 模型'
        return result
    result['base_url'] = _unwrap_loopback_upstream(base)
    if settings.get('apiKeyHelper'):
        result['reason'] = 'Claude Code 使用 apiKeyHelper，暂不支持核对'
        return result
    for name, kind in (('ANTHROPIC_API_KEY', 'api_key'), ('ANTHROPIC_AUTH_TOKEN', 'auth_token')):
        if env.get(name) or settings_env.get(name):
            result.update(route='official', credential_kind=kind)
            return result
    if (oauth and oauth.get('accessToken') and isinstance(oauth.get('expiresAt'), (int, float))
            and oauth['expiresAt'] / 1000 >= now):
        result.update(route='official', credential_kind='oauth')
    else:
        result['reason'] = '请先打开 Claude Code 完成登录后重新核对'
    return result


EFFORT_ORDER = ('low', 'medium', 'high', 'xhigh', 'max')


class HarnessModel(TypedDict, total=False):
    native_id: str
    gateway_id: str | None
    efforts: list[str]
    direct: bool


PI_LOCAL_GATEWAY_URL = 'http://127.0.0.1:3425/v1'

_PI_RUNTIME_PROBE_JS = """
import path from 'node:path';
import { pathToFileURL } from 'node:url';
const pkgDir = process.argv[1];
const load = p => import(pathToFileURL(path.join(pkgDir, p)).href);
const { getSupportedThinkingLevels, clampThinkingLevel } = await load('node_modules/@earendil-works/pi-ai/dist/models.js');
const { ModelRuntime } = await load('dist/core/model-runtime.js');
const rt = await ModelRuntime.create({ allowModelNetwork: false, signal: AbortSignal.timeout(15_000) });
const avail = await rt.getAvailable(undefined, { signal: AbortSignal.timeout(15_000) });
const rows = avail.map(m => {
  const levels = getSupportedThinkingLevels(m);
  const map = m.thinkingLevelMap && typeof m.thinkingLevelMap === 'object' ? m.thinkingLevelMap : null;
  const efforts = levels.filter(e =>
    e !== 'off' && e !== 'ultra' &&
    clampThinkingLevel(m, e) === e &&
    (!map || !Object.hasOwn(map, e) || map[e] === e)
  );
  return {
    provider: m.provider,
    id: m.id,
    baseUrl: typeof m.baseUrl === 'string' ? m.baseUrl : '',
    api: typeof m.api === 'string' ? m.api : '',
    forceAdaptiveThinking: Boolean(m.compat && m.compat.forceAdaptiveThinking),
    efforts,
  };
});
process.stdout.write(JSON.stringify(rows));
""".strip()


def pi_runtime_models(entries: object, *, gateway_url: str = PI_LOCAL_GATEWAY_URL) -> list[HarnessModel]:
    """将 Pi ModelRuntime.getAvailable() 输出归一化为 HarnessModel 列表。"""
    if not isinstance(entries, list):
        raise ValueError('Pi runtime model list must be a list')
    target_gateway = gateway_url.rstrip('/')
    models: list[HarnessModel] = []
    seen: set[str] = set()
    for item in entries:
        if not isinstance(item, dict):
            continue
        provider = item.get('provider')
        model_id = item.get('id')
        raw_efforts = item.get('efforts')
        if (not isinstance(provider, str) or not provider
                or not isinstance(model_id, str) or not model_id
                or not isinstance(raw_efforts, list)):
            continue
        native_id = f'{provider}/{model_id}'
        if native_id in seen:
            continue
        efforts = list(dict.fromkeys(
            e for e in raw_efforts if isinstance(e, str) and e and e not in ('off', 'ultra')
        ))
        is_local_magpie = (
            provider == 'magpie'
            and isinstance(item.get('baseUrl'), str)
            and item['baseUrl'].rstrip('/') == target_gateway
        )
        if is_local_magpie and item.get('api') == 'anthropic-messages' and not item.get('forceAdaptiveThinking'):
            efforts = [e for e in efforts if e not in ('xhigh', 'max')]
        if not efforts:
            continue
        seen.add(native_id)
        entry: HarnessModel = {
            'native_id': native_id,
            'gateway_id': model_id if is_local_magpie else None,
            'efforts': efforts,
        }
        if not is_local_magpie:
            entry['direct'] = True
        models.append(entry)
    return models


def _find_pi_package(binary: str) -> Path | None:
    resolved = Path(binary).resolve()
    for parent in resolved.parents[:4]:
        pkg = parent / 'package.json'
        if not pkg.exists():
            continue
        try:
            meta = json.loads(pkg.read_text(encoding='utf-8'))
            if meta.get('name') == '@earendil-works/pi-coding-agent':
                return parent
        except (OSError, ValueError, TypeError):
            continue
    return None


def _collect_pi_runtime(binary: str) -> list[HarnessModel] | None:
    import shutil
    import subprocess
    package = _find_pi_package(binary)
    if package is None:
        return None
    sibling_node = Path(binary).parent / 'node'
    node_bin = str(sibling_node) if sibling_node.exists() else shutil.which('node')
    if not node_bin:
        return None
    try:
        proc = subprocess.run(
            [node_bin, '--input-type=module', '-e', _PI_RUNTIME_PROBE_JS, str(package)],
            capture_output=True, text=True, timeout=15,
            env={**os.environ, 'PATH': str(Path(binary).parent) + os.pathsep + os.environ.get('PATH', '')},
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        return pi_runtime_models(json.loads(proc.stdout))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def claude_models(catalog: dict) -> list[HarnessModel]:
    try:
        if not isinstance(catalog['data'], list):
            raise ValueError
        models = []
        for model in catalog['data']:
            native = model['id']
            if not isinstance(native, str) or not native:
                raise ValueError
            effort = model.get('capabilities', {}).get('effort', {})
            efforts = [e for e in EFFORT_ORDER
                       if effort.get('supported') is True and effort.get(e, {}).get('supported') is True]
            if efforts:
                models.append({'native_id': native, 'gateway_id': native, 'efforts': efforts})
        return models
    except (KeyError, TypeError, AttributeError, ValueError):
        raise ValueError('无法读取 Claude 官方模型清单') from None


def antigravity_cli_models(output: object) -> list[HarnessModel]:
    """解析 `agy models` / `antigravity models` 标准输出，按基础模型归并受支持的 effort。"""
    if not isinstance(output, str):
        raise ValueError('无法读取 Antigravity CLI 模型清单')
    grouped: dict[str, set[str]] = {}
    order: list[str] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        slug = line.split()[0]
        if '-' not in slug:
            continue
        base, suffix = slug.rsplit('-', 1)
        if base and suffix in EFFORT_ORDER:
            if base not in grouped:
                grouped[base] = set()
                order.append(base)
            grouped[base].add(suffix)
    return [
        {'native_id': base, 'gateway_id': base,
         'efforts': [e for e in EFFORT_ORDER if e in grouped[base]]}
        for base in order if grouped[base]
    ]


def antigravity_models(cache: object) -> list[HarnessModel]:
    try:
        if not isinstance(cache, dict) or not isinstance(cache['models'], list):
            raise ValueError
        models: list[HarnessModel] = []
        for model in cache['models']:
            native = model['slug']
            if not isinstance(native, str) or not native:
                raise ValueError
            descriptors = model.get('capabilities', {}).get('optionDescriptors', [])
            if not isinstance(descriptors, list):
                raise ValueError
            thought = next((d for d in descriptors if isinstance(d, dict) and d.get('id') == 'thought_level'), None)
            if not thought:
                continue
            options = thought.get('options', [])
            if not isinstance(options, list):
                raise ValueError
            efforts = list(dict.fromkeys(
                o['id'] for o in options if isinstance(o, dict) and isinstance(o.get('id'), str) and o['id']
            ))
            if efforts:
                models.append({'native_id': native, 'gateway_id': native, 'efforts': efforts})
        return models
    except (KeyError, TypeError, AttributeError, ValueError):
        raise ValueError('无法读取 Antigravity 模型清单') from None


def antigravity_source(cache: object, settings: object = None) -> dict:
    """只读解析本地 Antigravity 缓存与启用状态；不触碰凭据。"""
    origin = 'Antigravity 本地缓存模型清单'
    disabled_in_settings = (
        isinstance(settings, dict)
        and isinstance(settings.get('providerInstances'), dict)
        and isinstance(settings['providerInstances'].get('antigravity'), dict)
        and settings['providerInstances']['antigravity'].get('enabled') is False
    )
    if cache is None:
        reason = ('请先启用 Antigravity 后重新核对' if disabled_in_settings else
                  '未检测到 Antigravity CLI 或本地模型清单，请先安装并登录 Antigravity 后重新核对')
        return {'binary': False, 'route': None, 'models': [], 'origin': origin, 'reason': reason}
    if (not isinstance(cache, dict)
            or cache.get('driver') not in (None, 'antigravity')
            or cache.get('instanceId') not in (None, 'antigravity')):
        return {'binary': False, 'route': None, 'models': [], 'origin': origin,
                'reason': '无法读取 Antigravity 模型清单'}
    installed = cache.get('installed') is True
    if disabled_in_settings or cache.get('enabled') is False:
        return {'binary': installed, 'route': None, 'models': [], 'origin': origin,
                'reason': '请先启用 Antigravity 后重新核对'}
    if not installed:
        return {'binary': False, 'route': None, 'models': [], 'origin': origin,
                'reason': '请先安装 Antigravity 运行环境后重新核对'}
    auth = cache.get('auth')
    if cache.get('status') != 'ready' or not isinstance(auth, dict) or auth.get('status') != 'authenticated':
        return {'binary': True, 'route': None, 'models': [], 'origin': origin,
                'reason': '请先完成 Antigravity 登录后重新核对'}
    try:
        models = antigravity_models(cache)
    except ValueError as error:
        return {'binary': True, 'route': None, 'models': [], 'origin': origin, 'reason': str(error)}
    if not models:
        return {'binary': True, 'route': None, 'models': [], 'origin': origin,
                'reason': '无法读取 Antigravity 模型清单'}
    return {'binary': True, 'route': 'cache', 'models': models, 'origin': origin}


def probe(raw: dict, request_id: str) -> ProbeEvidence:
    """只归一化 metadata；逐工具独立，不把 gateway 声明当 harness 能力。"""
    from datetime import datetime, timezone
    if "harnesses" not in raw:
        raw = {**raw, "harnesses": collect_harnesses()}
    observed = datetime.now(timezone.utc).isoformat()
    gateway = raw.get('gateway', {})
    catalog = {m['id']: [v['effort'] for v in m.get('supported_reasoning_levels', [])
                         if isinstance(v.get('effort'), str)]
               for m in (gateway.get('data') or []) if isinstance(m.get('id'), str)}
    capabilities, sources = {}, {}
    for agent in sorted(CLI_AGENTS):
        harness = raw.get('harnesses', {}).get(agent, {})
        models = {}
        route = harness.get('route')
        if harness.get('binary') is True and route in ('gateway', 'direct', 'official', 'cli', 'cache'):
            for model in harness.get('models', []):
                native = model.get('native_id')
                if not isinstance(native, str) or not native:
                    continue
                if route in ('direct', 'official', 'cli', 'cache') or model.get('direct') is True:
                    allowed = model.get('efforts', [])
                elif gateway.get('status') == 'ok':
                    allowed = [e for e in model.get('efforts', [])
                               if e in catalog.get(model.get('gateway_id'), [])]
                else:
                    allowed = []
                if allowed:
                    models[native] = list(dict.fromkeys(allowed))
        capabilities[agent] = {'binary': harness.get('binary') is True, 'models': models}
        reason = ('Codex 当前指向的地址既不是本机网关也不是 OpenAI 官方，无法确认可用模型'
                  if agent == 'codex' and route is None and harness.get('binary') is True else
                  '未取得精确模型与有效档位的完整证据链')
        sources[agent] = {'route': route, 'status': 'ok' if models else 'unknown',
                          'observed_at': observed, 'reason': '' if models else (harness.get('reason') or reason), 'origin': harness.get('origin', '本机工具元数据'),
                          'next_step': '能力仅核验配置与元数据；认证、额度和实际执行为 Unknown。' if models else
                          '请让 AI 助手核对该工具的接入、精确模型清单和思考档位，再重新核对。'}
    # 网关状态属于证据层：区分“网关挂了”与“工具未接入”，UI 不得从 sources 反推。
    return {'request_id': request_id, 'observed_at': observed,
            'gateway': {'status': 'ok' if gateway.get('status') == 'ok' else 'unreachable'},
            'capabilities': capabilities, 'sources': sources}


def collect_harnesses(agents=CLI_AGENTS) -> dict:
    """本机元数据与一次只读模型清单请求；只采集 agents 内的工具，不打印原始来源或凭据，不发推理。"""
    import shutil
    import subprocess
    home = Path.home()
    def find_binary(agent):
        binary = shutil.which(agent)
        if not binary:
            candidates = {'codex': home/'.local/bin/codex', 'claude': home/'.bun/bin/claude',
                          'pi': home/'.local/bin/pi'}
            binary = str(candidates[agent]) if candidates[agent].exists() else None
            if agent == 'pi' and not binary:
                installed = list((home/'.nvm/versions/node').glob('*/bin/pi'))
                binary = str(installed[0]) if len(installed) == 1 else None
        return binary
    def command(agent, args):
        binary = find_binary(agent)
        if not binary:
            return None
        try:
            result = subprocess.run([binary, *args], capture_output=True, text=True, timeout=15,
                env={**os.environ, 'PATH': str(Path(binary).parent) + os.pathsep + os.environ.get('PATH', '')})
            return result.stdout if result.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            return None
    result = {}
    if 'codex' in agents:
        output = command('codex', ['debug', 'models', '--bundled'])
        codex = {'binary': bool(shutil.which('codex') or (home/'.local/bin/codex').exists()),
                 'route': None}
        result['codex'] = codex
        try:
            try:
                import tomllib
            except ModuleNotFoundError:
                from _vendor import tomli as tomllib
            config_path = home/'.codex/config.toml'
            config = tomllib.loads(config_path.read_text()) if config_path.exists() else {}
            codex['route'] = codex_route(config, os.environ)
        except (OSError, ValueError, ImportError):
            codex['reason'] = '无法读取 Codex 配置'
        route = codex['route']
        codex['origin'] = ('Codex 内置清单（直连 OpenAI）' if route == 'direct' else
                           'Codex 当前路由、精确 catalog 与 magpie 网关清单交集')
        if route in ('direct', 'gateway'):
            try:
                data = json.loads(output or '')
                entries = data if isinstance(data, list) else data['models']
                catalog_path = config.get('model_catalog_json')
                if route == 'gateway' and isinstance(catalog_path, str) and Path(catalog_path).expanduser().is_absolute():
                    data = json.loads(Path(catalog_path).expanduser().read_text())
                    entries = data if isinstance(data, list) else data['models']
                # 两种路由沿用 Codex 既有档位边界，均不提供 ultra/persistent 扩展档位。
                codex['models'] = [{'native_id': m['slug'], 'gateway_id': m['slug'],
                    'efforts': [e['effort'] for e in m.get('supported_reasoning_levels', [])
                                if e['effort'] not in ('ultra', 'persistent')]} for m in entries]
            except (OSError, ValueError, KeyError, TypeError):
                codex['reason'] = '无法读取 Codex 内置模型清单'
    if 'pi' in agents:
        pi_binary = find_binary('pi')
        runtime_models = _collect_pi_runtime(pi_binary) if pi_binary else None
        if runtime_models is not None:
            has_gateway = any(m.get('gateway_id') for m in runtime_models)
            route = 'gateway' if has_gateway else ('direct' if runtime_models else None)
            origin = ('Pi 已认证模型清单（含本地网关交集）' if has_gateway else 'Pi 已认证模型清单')
            result['pi'] = {'binary': True, 'route': route, 'models': runtime_models, 'origin': origin}
        else:
            output = command('pi', ['--list-models', 'magpie'])
            try:
                config = json.loads((home/'.pi/agent/models.json').read_text())
                provider = config.get('providers', {}).get('magpie', {})
                models = []
                if provider.get('baseUrl', '').rstrip('/') == PI_LOCAL_GATEWAY_URL:
                    for m in provider.get('models', []):
                        if not output or m['id'] not in output:
                            continue
                        mapping = m.get('thinkingLevelMap', {})
                        efforts = [e for e, value in mapping.items() if value == e and e not in ('off','ultra')]
                        api = m.get('api', provider.get('api'))
                        if api == 'anthropic-messages' and not m.get('compat', {}).get('forceAdaptiveThinking'):
                            efforts = [e for e in efforts if e not in ('xhigh','max')]
                        models.append({'native_id': 'magpie/'+m['id'], 'gateway_id': m['id'], 'efforts': efforts})
                result['pi'] = {'binary': output is not None,'route': 'gateway' if models else None, 'models': models,
                                'origin': 'Pi 注册清单、模型映射与网关清单交集'}
            except (OSError, ValueError, KeyError):
                result['pi'] = {'binary': output is not None}
    if 'claude' in agents:
        import time
        import urllib.request
        claude = {'binary': command('claude', ['--version']) is not None,
                  'route': None, 'origin': 'Anthropic 官方模型清单（Claude Code 当前账号与地址）'}
        result['claude'] = claude
        try:
            path = home/'.claude/settings.json'
            settings = json.loads(path.read_text()) if path.exists() else {}
            oauth = None
            endpoint = claude_endpoint(settings, os.environ, oauth, time.time())
            # 有显式凭据或不支持的路由时，不触碰钥匙串。
            if endpoint['reason'] == '请先打开 Claude Code 完成登录后重新核对':
                try:
                    if sys.platform == 'darwin':
                        credentials = subprocess.run(
                            ['security', 'find-generic-password', '-s', 'Claude Code-credentials', '-w'],
                            capture_output=True, text=True, timeout=15)
                        record = json.loads(credentials.stdout) if credentials.returncode == 0 else {}
                    else:
                        record = json.loads((home/'.claude/.credentials.json').read_text())
                    oauth = record.get('claudeAiOauth')
                except (OSError, ValueError, subprocess.TimeoutExpired):
                    oauth = None
                endpoint = claude_endpoint(settings, os.environ, oauth, time.time())
            claude.update(route=endpoint['route'], reason=endpoint['reason'])
            if endpoint['route'] == 'official':
                kind = endpoint['credential_kind']
                if kind == 'oauth':
                    credential = oauth['accessToken']
                else:
                    name = 'ANTHROPIC_API_KEY' if kind == 'api_key' else 'ANTHROPIC_AUTH_TOKEN'
                    credential = os.environ.get(name) or settings.get('env', {}).get(name)
                headers = {'anthropic-version': '2023-06-01'}
                if kind == 'api_key':
                    headers['x-api-key'] = credential
                else:
                    headers.update(Authorization='Bearer ' + credential,
                                   **{'anthropic-beta': 'oauth-2025-04-20'})
                request = urllib.request.Request(endpoint['base_url'].rstrip('/') + '/v1/models?limit=1000',
                                                 headers=headers)
                for attempt in range(2):
                    try:
                        with urllib.request.urlopen(request, timeout=15) as response:
                            claude['models'] = claude_models(json.load(response))
                        break
                    except urllib.error.HTTPError as error:
                        if error.code in (502, 503, 504) and attempt == 0:
                            continue
                        claude.update(route=None, reason=(
                            '请先打开 Claude Code 完成登录后重新核对' if error.code in (401, 403)
                            else f'无法读取 Claude 官方模型清单（HTTP {error.code}）'))
                        break
                    except TimeoutError:
                        if attempt == 0:
                            continue
                        claude.update(route=None, reason='无法读取 Claude 官方模型清单（请求超时）')
                        break
                    except urllib.error.URLError as error:
                        if attempt == 0:
                            continue
                        claude.update(route=None, reason=(
                            '无法读取 Claude 官方模型清单（请求超时）' if isinstance(error.reason, TimeoutError)
                            else '无法读取 Claude 官方模型清单（网络连接失败）'))
                        break
                    except OSError:
                        if attempt == 0:
                            continue
                        claude.update(route=None, reason='无法读取 Claude 官方模型清单')
                        break
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            claude.update(route=None, reason='无法读取 Claude 官方模型清单')
    if 'antigravity' in agents:
        ag_binary = shutil.which('agy') or shutil.which('antigravity')
        if not ag_binary:
            for candidate in (home/'.antigravity/antigravity/bin/agy',
                              home/'.antigravity/antigravity/bin/antigravity',
                              home/'.local/bin/agy'):
                if candidate.exists():
                    ag_binary = str(candidate)
                    break
        if not ag_binary:
            for active_file in sorted((home/'.t3/tools/antigravity-acp').glob('*/active.json')):
                try:
                    release_id = json.loads(active_file.read_text()).get('releaseId')
                    candidate = active_file.parent / 'versions' / str(release_id) / 'antigravity'
                    if release_id and candidate.exists():
                        ag_binary = str(candidate)
                        break
                except (OSError, ValueError, TypeError):
                    continue
        ag_cli_out = None
        if ag_binary:
            try:
                proc = subprocess.run([ag_binary, 'models'], capture_output=True, text=True, timeout=15,
                    env={**os.environ, 'PATH': str(Path(ag_binary).parent) + os.pathsep + os.environ.get('PATH', '')})
                ag_cli_out = proc.stdout if proc.returncode == 0 else None
            except (OSError, subprocess.TimeoutExpired):
                ag_cli_out = None
        cli_models = antigravity_cli_models(ag_cli_out) if ag_cli_out else []
        if cli_models:
            result['antigravity'] = {'binary': True, 'route': 'cli', 'models': cli_models,
                                     'origin': 'Antigravity CLI 模型清单（agy models）'}
        else:
            t3_settings = None
            try:
                settings_file = home/'.t3/userdata/settings.json'
                if settings_file.exists():
                    t3_settings = json.loads(settings_file.read_text())
            except (OSError, ValueError):
                t3_settings = None
            ag_cache: object = None
            cache_file = home/'.t3/caches/antigravity.json'
            if cache_file.exists():
                try:
                    ag_cache = json.loads(cache_file.read_text())
                except (OSError, ValueError):
                    ag_cache = 'malformed'
            fallback = antigravity_source(ag_cache, t3_settings)
            if ag_binary and fallback.get('route') is None:
                fallback['binary'] = True
                fallback['reason'] = '无法读取 Antigravity 模型清单，请先完成 Antigravity 登录后重新核对'
            result['antigravity'] = fallback
    return result


def capability_errors(
    agent: str, model: str, effort: str, evidence: object
) -> list[str]:
    """校验 setup/dispatch 传入的归一化实时探测证据。"""
    if not isinstance(evidence, dict):
        return ["capability evidence must be an object"]
    candidate = evidence.get(agent)
    if not isinstance(candidate, dict):
        return [f"missing capability evidence for {agent}"]
    errors: list[str] = []
    if candidate.get("binary") is not True:
        errors.append(f"{agent} binary is unavailable")
    models = candidate.get("models")
    if not isinstance(models, dict):
        return [f"{agent} capability evidence must map each model to supported efforts"]
    supported_efforts = models.get(model)
    if supported_efforts is None:
        errors.append(f"{agent} model is absent from capability evidence: {model}")
    elif not isinstance(supported_efforts, list) or effort not in supported_efforts:
        errors.append(f"{agent} effort is absent from capability evidence: {effort}")
    return errors


def resolve_plan(
    document: dict,
    task: str,
    *,
    ticket_mode: str | None = None,
    map_mode: str | None = None,
    evidence: object = None,
    output_mode: str | None = None,
    avoid_implementations: list[dict] | None = None,
    route_state: Path | None = None,
) -> dict:
    """解析并冻结一条 lane 的 mode 与模型选择，不修改配置。"""
    work = normalize_work_entries(document)
    if task not in work:
        raise ValueError(f"task type not defined in config: {task}")
    entry = work[task]
    group_meta: dict[str, str] = {}
    if "group" in entry:
        group_id = entry["group"]
        group = document["groups"][group_id]
        routing = group["routing"]
        active = expand_group(document, group_id)
        if routing == "rotate":
            ordered = _rotate_candidates(group_id, active, advance=True, state_path=route_state)
        elif routing == "different_family":
            avoid_vendors = (
                [model_vendor(document, item["agent"], item["model"]) for item in avoid_implementations]
                if avoid_implementations
                else None
            )
            ordered = _different_family_candidates(document, active, avoid_vendors)
        else:
            ordered = active
        primary, fallbacks = ordered[0], ordered[1:]
        group_meta = {"group": group_id, "routing": routing}
    else:
        primary, fallbacks = triple(entry), [triple(x) for x in entry["fallbacks"]]
    explicit = output_mode == "commit" and (ticket_mode is not None or map_mode is not None)
    recovery = {"recovery_plan": {"plan_version": 1, "source": "explicit_mode" if explicit else "work",
                "primary": primary, "fallbacks": [] if explicit else fallbacks},
                "recovery_progress": {"current_index": None, "next_cursor": 0}}
    plan = {
        **recovery,
        "version": 5,
        "task": task,
        **group_meta,
        "agent": primary["agent"],
        "model": primary["model"],
        "effort": primary["effort"],
    }
    if output_mode != "commit":
        if evidence is None:
            capability = "unknown"
        else:
            errors = capability_errors(
                primary["agent"], primary["model"], primary["effort"], evidence
            )
            if errors:
                raise ValueError("; ".join(errors))
            capability = "verified"
        return {
            **plan,
            "mode": "none",
            "mode_name": None,
            "phase": "direct",
            "source": "work",
            "capability": capability,
        }

    requested = ticket_mode if ticket_mode is not None else map_mode
    source = (
        "ticket"
        if ticket_mode is not None
        else "map"
        if map_mode is not None
        else "user-config"
    )
    resolved = {**plan, "mode": "direct", "mode_name": None, "phase": "direct", "source": source}
    if requested is not None:
        # 票/map 显式点名：命名 mode 的 per-agent direct 计划整体覆盖。
        mode = document["modes"].get(requested)
        if mode is None:
            raise ValueError(
                f"{source} execution mode is not a configured mode name: {requested}"
            )
        agent_plan = mode["agents"].get(primary["agent"])
        if agent_plan is None:
            raise ValueError(
                f"mode {requested} has no agents plan for {primary['agent']}"
            )
        resolved = {**resolved, "mode_name": requested, **agent_plan["direct"]}
        if recovery:
            resolved["recovery_plan"]["primary"] = triple(resolved)
    if evidence is None:
        return {**resolved, "capability": "unknown"}
    errors = capability_errors(
        resolved["agent"], resolved["model"], resolved["effort"], evidence
    )
    if errors:
        raise ValueError("; ".join(errors))
    return {**resolved, "capability": "verified"}


def resolve_review_plan(document, *, required_axes, implementations, evidence,
                        native_capabilities, request_id, round_context=None):
    """whole-change 纯解析；先核验完整参与池，再按用户顺序选择。"""
    errors = validate_document(document)
    if errors:
        raise ValueError("; ".join(errors))
    axes = list(required_axes)
    if not request_id or not axes or len(set(axes)) != len(axes) or any(a not in REVIEW_AXES for a in axes):
        raise ValueError("review requires request_id and distinct required axes")
    if round_context is not None and (
            round_context.get('action') != 'plan' or round_context.get('required_axes') != axes
            or round_context.get('implementations') != implementations
            or round_context.get('request_id') != request_id):
        raise ValueError('review round context/axes/implementations mismatch')
    participating = list(dict.fromkeys(["standards", *axes]))
    family_evidence = []
    def family(identity):
        declaration = (family_declaration(document, identity.get("agent"), identity.get("model"))
                       if identity else None)
        vendor = model_vendor(document, identity.get("agent"), identity.get("model", "")) if identity else None
        item = {"identity": identity, "declaration": declaration, "source": "declared_at_review",
                "vendor_source": "user_declared" if declaration else "vendor_table" if vendor else "unknown"}
        if item not in family_evidence:
            family_evidence.append(item)
        return vendor

    observed = [(i.get("executed") if i.get("executed") is not None else i.get("requested"),
                 "executed" if i.get("executed") is not None else "requested") for i in implementations]
    bases = {basis for _, basis in observed}
    basis = next(iter(bases)) if len(bases) == 1 else "mixed" if bases else "unknown"
    implementation_families = [family(identity) for identity, _ in observed]
    implementation_evidence = [
        {"lane_id": item.get("lane_id"), "requested": item.get("requested"),
         "executed": item.get("executed"), "identity": identity, "basis": source,
         "declaration": (family_declaration(document, identity.get("agent"), identity.get("model"))
                         if identity else None), "source": "declared_at_review"}
        for item, (identity, source) in zip(implementations, observed)]
    def compare(identity):
        declared = family(identity)
        if declared is None or not implementation_families:
            return "unknown"
        if declared in implementation_families:
            return "same"
        return "different" if all(implementation_families) else "unknown"

    # 非空池必须绑定本轮 probe 与逐项 NativeCapability；缺项不能当 unavailable。
    checked = {}
    for axis in participating:
        cell = document["review"]["whole-change"][axis]
        if not cell.get("candidates"):
            continue
        prefix = "review_capability_evidence_required: " + axis
        if (not isinstance(evidence, dict) or evidence.get("request_id") != request_id
                or not evidence.get("observed_at") or not isinstance(evidence.get("sources"), dict)):
            raise ValueError(prefix + " current probe required")
        pool = [triple(cell), *cell["candidates"]]
        native = native_capabilities.get(axis) if isinstance(native_capabilities, dict) else None
        if not isinstance(native, list) or len(native) != len(pool):
            raise ValueError(prefix + " complete ordered native evidence required")
        attempts = []
        for index, (identity, capability) in enumerate(zip(pool, native)):
            source = evidence["sources"].get(identity["agent"], {})
            if (source.get("status") != "ok" or not isinstance(capability, dict)
                    or capability.get("identity") != identity or not capability.get("evidence_id")
                    or capability.get("status") not in ("runnable", "unavailable")):
                raise ValueError(prefix + " exact current evidence required")
            probe_map = evidence.get("capabilities")
            probe_agent = probe_map.get(identity["agent"]) if isinstance(probe_map, dict) else None
            if (not isinstance(probe_agent, dict) or not isinstance(probe_agent.get("binary"), bool)
                    or not isinstance(probe_agent.get("models"), dict)):
                raise ValueError(prefix + " complete probe source required")
            errors = capability_errors(**identity, evidence=evidence.get("capabilities"))
            if capability["status"] == "runnable" and errors:
                raise ValueError(prefix + "; " + "; ".join(errors))
            if capability["status"] == "unavailable" and not capability.get("reason"):
                raise ValueError(prefix + " unavailable requires positive reason")
            attempts.append({"index": index, "identity": identity, "status": capability["status"],
                "reason": capability.get("reason"), "comparison": compare(identity),
                "comparison_basis": basis, "native_evidence_id": capability["evidence_id"]})
        checked[axis] = attempts

    def select(axis):
        cell = document["review"]["whole-change"][axis]
        if cell.get("candidates"):
            attempts = checked[axis]
            runnable = [a for a in attempts if a["status"] == "runnable"]
            if not runnable:
                raise ValueError("review_no_runnable_candidate: " + json.dumps(attempts))
            pool = [a["identity"] for a in attempts]
            index, outcome = choose_review_candidate(pool,
                [a["status"] == "runnable" for a in attempts],
                [family(identity) for identity in pool], implementation_families)
            different = outcome == "different"
            selected = attempts[index]
            for attempt in attempts:
                if attempt["status"] == "runnable":
                    attempt["reason"] = ("selected" if attempt["index"] == selected["index"] else
                        "different_family_preferred" if attempt["comparison"] != "different" and different else "later_in_user_order")
            return {"selected": selected["identity"], "selected_index": selected["index"],
                "comparison": selected["comparison"], "comparison_basis": basis,
                "fallback": "none" if different else "no_different_family_candidate", "attempts": attempts,
                "probe_evidence_id": evidence.get("evidence_id", request_id),
                "native_evidence_ids": [a["native_evidence_id"] for a in attempts]}
        selected = triple(cell)
        errors = capability_errors(**selected, evidence=(evidence.get("capabilities", evidence)
                                    if isinstance(evidence, dict) else evidence))
        if errors:
            raise ValueError("; ".join(errors))
        return {"selected": selected, "selected_index": 0, "comparison": "unknown",
                "comparison_basis": "unknown", "fallback": "single_model",
                "attempts": [{"index": 0, "identity": selected, "status": "runnable",
                              "reason": "single_model", "comparison": "unknown"}],
                "probe_evidence_id": None, "native_evidence_ids": []}
    lane = select("standards")
    selections = {a: lane if a == "standards" else select(a) for a in axes}
    return json.loads(json.dumps({"scope": "whole-change", "required_axes": axes,
        "config_hash": hashlib.sha256(json.dumps(document, sort_keys=True, ensure_ascii=False,
                                                  separators=(",", ":")).encode()).hexdigest(),
        "request_id": request_id, "implementations": implementations,
        "lane": lane, "axes": selections, "family_evidence": family_evidence,
        "implementation_evidence": implementation_evidence,
        **({"round_context": round_context} if round_context is not None else {})}))


def load_review_native_capabilities(path, request_id):
    """读取 Adapter 本轮只读证据；不探测、不生成成功结论。"""
    if not path:
        return {}
    value = json.loads(Path(path).expanduser().read_text())
    if (not isinstance(value, dict) or value.get('request_id') != request_id
            or not value.get('observed_at') or not isinstance(value.get('capabilities'), dict)):
        raise ValueError('review_capability_evidence_required: current native preflight required')
    return value['capabilities']


def review_start_plan(review_plan, evidence):
    """仅复核冻结 lane 目标；不读取配置或重选。"""
    selected = review_plan["lane"]["selected"]
    errors = capability_errors(**selected, evidence=(evidence.get("capabilities", evidence)
                                if isinstance(evidence, dict) else evidence))
    if errors:
        raise ValueError("; ".join(errors))
    return {**selected, "mode": "none", "mode_name": None, "phase": "direct",
            "source": "review.whole-change.standards", "capability": "verified",
            "review_plan": review_plan}


def freeze_overlay(plan: dict) -> dict:
    """返回 coordinator 写入 packet 与 registry 的唯一计划 overlay。"""
    recovery = {k: json.loads(json.dumps(plan[k])) for k in ("recovery_plan", "recovery_progress") if k in plan}
    overlay = {
        **recovery,
        **({"review_plan": plan["review_plan"]} if "review_plan" in plan else {}),
        "mode": plan.get("mode_name"),
        "agent": plan["agent"],
        "model": plan.get("model"),
        "effort": plan.get("effort"),
    }

    recover_overlay(overlay)
    return overlay


def verify_overlay(plan: dict, overlay: object) -> dict:
    expected = freeze_overlay(plan)
    if overlay != expected:
        raise ValueError("packet/registry execution plan readback mismatch")
    return expected


def recover_overlay(row: dict) -> dict:
    """只验证持久计划与位置；无计划旧 row 沿 ADR-0023，不解析配置。"""
    if "recovery_plan" not in row:
        if "recovery_progress" in row:
            raise ValueError("invalid_recovery_plan: progress without plan")
        return {"status": "legacy", **{k: row.get(k) for k in ("mode", "agent", "model", "effort")}}
    plan, progress = row["recovery_plan"], row.get("recovery_progress")
    if not isinstance(plan, dict) or set(plan) != {"plan_version", "source", "primary", "fallbacks"}:
        raise ValueError("invalid_recovery_plan: shape")
    if type(plan["plan_version"]) is not int or plan["plan_version"] != 1:
        raise ValueError("invalid_recovery_plan: version")
    if plan["source"] not in {"work", "explicit_mode"} or not isinstance(plan["fallbacks"], list):
        raise ValueError("invalid_recovery_plan: source/list")
    if plan["source"] == "explicit_mode" and plan["fallbacks"]:
        raise ValueError("invalid_recovery_plan: explicit mode fallbacks")
    if (plan["source"] == "explicit_mode") != (row.get("mode") not in (None, "none")):
        raise ValueError("invalid_recovery_plan: mode/source mismatch")
    entries = [plan["primary"], *plan["fallbacks"]]
    for entry in entries:
        if _entry_errors("recovery triple", entry, CLI_AGENTS):
            raise ValueError("invalid_recovery_plan: triple")
    if not isinstance(progress, dict) or set(progress) != {"current_index", "next_cursor"}:
        raise ValueError("invalid_recovery_plan: progress")
    current, cursor = progress["current_index"], progress["next_cursor"]
    valid_position = ((current is None and cursor == 0) or
                      (type(current) is int and 0 <= current < len(plan["fallbacks"]) and cursor == current + 1))
    if type(cursor) is not int or not valid_position:
        raise ValueError("invalid_recovery_plan: position")
    selected = plan["primary"] if current is None else plan["fallbacks"][current]
    if {k: row.get(k) for k in ("agent", "model", "effort")} != selected:
        raise ValueError("invalid_recovery_plan: current triple mismatch")
    return json.loads(json.dumps({"status": "frozen", "recovery_plan": plan, "recovery_progress": progress,
                                 **{k: row.get(k) for k in ("mode", "agent", "model", "effort")}}))


def recover_registry(path: Path, lane_id: str | None = None) -> dict:
    # 沿用共享 Registry 的块解析；计划字段采用 JSON flow value。
    import importlib.util
    parser_path = Path(__file__).resolve().parents[2] / "delivery-pipeline/scripts/lane_graph.py"
    spec = importlib.util.spec_from_file_location("lane_graph", parser_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rows = list({row["lane_id"]: row for row in module.parse_registry_file(path)}.values())
    rows = [row for row in rows if lane_id is None or row["lane_id"] == lane_id]
    if len(rows) != 1:
        raise ValueError("registry recovery requires exactly one matching lane")
    row = rows[0]
    for key in ("recovery_plan", "recovery_progress"):
        if key in row and isinstance(row[key], str):
            row[key] = json.loads(row[key])
    return recover_overlay(row)


def _normalize_cwd(cwd: str | None) -> str | None:
    if cwd is None:
        return None
    if not isinstance(cwd, str) or not cwd.strip():
        raise ValueError("cwd must be a non-empty path string")
    return os.path.realpath(os.path.expanduser(cwd.strip()))


def pretrust_workspace(
    agent: str,
    cwd: str | None,
    *,
    claude_config_path: Path | None = None,
) -> bool:
    """为不支持 CLI 免信任参数的 harness（claude）原子预写目录信任。幂等；保留其余字段。"""
    trust_cwd = _normalize_cwd(cwd)
    if agent != "claude" or not trust_cwd:
        return False
    override = os.environ.get("DP_CLAUDE_CONFIG_PATH")
    target = (
        Path(claude_config_path)
        if claude_config_path is not None
        else Path(override) if override else Path.home() / ".claude.json"
    ).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    with config_lock(target):
        if target.exists():
            data = json.loads(target.read_bytes())
            if not isinstance(data, dict):
                raise ValueError(f"invalid claude config root object: {target}")
            mode = target.stat().st_mode & 0o777
        else:
            data = {}
            mode = 0o600
        projects = data.get("projects")
        if projects is None:
            projects = {}
            data["projects"] = projects
        elif not isinstance(projects, dict):
            raise ValueError(f"invalid claude config projects object: {target}")
        entry = projects.get(trust_cwd)
        if isinstance(entry, dict) and entry.get("hasTrustDialogAccepted") is True:
            return False
        if entry is not None and not isinstance(entry, dict):
            raise ValueError(f"invalid claude project entry for {trust_cwd}: {target}")
        projects[trust_cwd] = {**(entry or {}), "hasTrustDialogAccepted": True}
        payload = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        handle, temp_name = tempfile.mkstemp(dir=target.parent, prefix=target.name + ".")
        try:
            with os.fdopen(handle, "wb") as temp:
                temp.write(payload)
                temp.flush()
                os.fsync(temp.fileno())
            os.chmod(temp_name, mode)
            os.replace(temp_name, target)
            temp_name = None
        finally:
            if temp_name is not None:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass
    return True


def startup_request(
    plan: dict, *, worker_name: str, pane_id: str, cwd: str | None = None
) -> list[str]:
    """构造 Herdr 原生请求；所有 startup 都要求当前 capability evidence。"""
    if plan.get("mode") not in {"none", "direct"}:
        raise ValueError("execution plan is not runnable")
    if plan.get("capability") != "verified":
        raise ValueError("capability evidence is required before startup")
    agent, model, effort = plan.get("agent"), plan.get("model"), plan.get("effort")
    if agent not in CLI_AGENTS or not all(
        isinstance(value, str) and value.strip()
        for value in (worker_name, pane_id, model, effort)
    ):
        raise ValueError(
            "startup request requires agent, model, effort, worker_name and pane_id"
        )
    trust_cwd = _normalize_cwd(cwd)
    kind = "agy" if agent == "antigravity" else agent
    prefix = [
        "herdr",
        "agent",
        "start",
        worker_name,
        "--kind",
        kind,
        "--pane",
        pane_id,
        "--",
    ]
    if agent == "pi":
        return prefix + ["--approve", "--model", model, "--thinking", effort]
    if agent == "codex":
        args = [
            "--model",
            model,
            "-c",
            f'model_reasoning_effort="{effort}"',
            "-s",
            "danger-full-access",
            "-a",
            "never",
        ]
        if trust_cwd:
            args.extend(["-c", f'projects.{json.dumps(trust_cwd)}.trust_level="trusted"'])
        return prefix + args
    args = [
        "--model",
        model,
        "--effort",
        effort,
        "--dangerously-skip-permissions",
    ]
    if agent == "antigravity" and trust_cwd:
        args.extend(
            ["--settings", json.dumps({"trustedWorkspaces": [trust_cwd]}, ensure_ascii=False)]
        )
    return prefix + args


def valid_fixture() -> dict:
    pair = {"model": "provider/model", "effort": "high"}
    work = {task: {"agent": "pi", **pair, "fallbacks": []} for task in sorted(CLI_REQUIRED_WORK)}
    return {
        "version": 6,
        "work": work,
        "modes": {
            "standard": {
                "kind": "direct",
                "agents": {
                    agent: {
                        stage: {"model": "provider/model", "effort": effort}
                        for stage, effort in (
                            ("starting", "high"),
                            ("execution", "medium"),
                            ("direct", "low"),
                        )
                    }
                    for agent in sorted(LEGACY_CLI_AGENTS)
                },
            }
        },
        "review": {
            scope: {axis: {"agent": "pi", **pair, "candidates": []} for axis in REVIEW_AXES}
            for scope in REVIEW_SCOPES
        },
    }


def valid_app_fixture() -> dict:
    pair = {"agent": "codex-app", "model": "provider/model", "effort": "high"}
    return {
        "version": 5,
        "default_mode": "standard",
        "work": {task: dict(pair) for task in sorted(APP_REQUIRED_WORK)},
        "modes": {
            "standard": {
                "kind": "direct",
                "agents": {
                    "codex-app": {
                        stage: {"model": "provider/model", "effort": "effort"}
                        for stage, effort in (
                            ("starting", "high"),
                            ("execution", "medium"),
                            ("direct", "low"),
                        )
                    }
                },
            }
        },
        "review": {
            scope: {axis: dict(pair) for axis in REVIEW_AXES} for scope in REVIEW_SCOPES
        },
    }


def self_test() -> list[str]:
    failures: list[str] = []
    fixture = valid_fixture()
    if validate_document(fixture):
        failures.append("valid v5 CLI fixture was rejected")
    if validate_document(valid_app_fixture(), "app"):
        failures.append("valid v5 App fixture was rejected")
    if not validate_document(valid_app_fixture()):
        failures.append("App fixture was accepted as CLI config")
    case = valid_fixture()
    case["default_mode"] = "standard"
    if not validate_document(case):
        failures.append("CLI config with default_mode was accepted")
    case = valid_app_fixture()
    case["modes"]["standard"]["kind"] = "staged"
    if not validate_document(case, "app"):
        failures.append("staged App mode was accepted after Prewalk retirement")
    case = valid_app_fixture()
    case["modes"] = {}
    if not validate_document(case, "app"):
        failures.append("App config with empty modes was accepted")

    evidence = {
        agent: {"binary": True, "models": {"provider/model": ["low", "high", "medium"]}}
        for agent in sorted(CLI_AGENTS)
    }
    default_direct = resolve_plan(fixture, "frontend", output_mode="commit")
    if (
        default_direct["mode"] != "direct"
        or default_direct["mode_name"] is not None
        or (default_direct["model"], default_direct["effort"])
        != ("provider/model", "high")
    ):
        failures.append("work entry without execution did not run direct")
    case = json.loads(json.dumps(fixture))
    case["work"]["frontend"]["model"] = "other/model"
    if resolve_plan(case, "frontend", output_mode="commit")["model"] != "other/model":
        failures.append("same-agent task types did not keep independent starting")
    if resolve_plan(fixture, "backend")["mode"] != "none":
        failures.append("missing output mode enabled implementation phases")
    if (
        resolve_plan(fixture, "backend", map_mode="standard", output_mode="commit")[
            "mode_name"
        ]
        != "standard"
    ):
        failures.append("map execution mode was not selected")
    selected = resolve_plan(
        fixture,
        "backend",
        ticket_mode="standard",
        map_mode="standard",
        output_mode="commit",
    )
    if (
        selected["mode"] != "direct"
        or selected["effort"] != "low"
        or selected["source"] != "ticket"
        or selected["mode_name"] != "standard"
    ):
        failures.append("ticket execution mode did not override map mode")
    verified = resolve_plan(
        fixture,
        "backend",
        ticket_mode="standard",
        evidence=evidence,
        output_mode="commit",
    )
    if verified["capability"] != "verified":
        failures.append("live capability evidence was not recorded")
    if resolve_plan(fixture, "design", output_mode="artifact")["mode"] != "none":
        failures.append("design artifact lane was assigned implementation phases")
    try:
        resolve_plan(fixture, "backend", ticket_mode="staged", output_mode="commit")
    except ValueError:
        pass
    else:
        failures.append("legacy staged/direct literal was accepted as a mode name")
    case = json.loads(json.dumps(fixture))
    case["work"]["backend"]["agent"] = "codex"
    case["modes"]["standard"]["agents"] = {
        "pi": case["modes"]["standard"]["agents"]["pi"]
    }
    try:
        resolve_plan(case, "backend", ticket_mode="standard", output_mode="commit")
    except ValueError:
        pass
    else:
        failures.append("mode missing the lane agent plan was accepted")

    overlay = freeze_overlay(verified)
    if verify_overlay(verified, json.loads(json.dumps(overlay))) != overlay:
        failures.append("frozen packet/registry overlay failed readback")
    with tempfile.TemporaryDirectory() as directory:
        config_path = Path(directory) / "model-roles.json"
        packet_path = Path(directory) / "packet-overlay.json"
        registry_path = Path(directory) / "registry-overlay.json"
        config_path.write_text(json.dumps(fixture), encoding="utf-8")
        persisted = resolve_plan(
            load_document(config_path),
            "backend",
            ticket_mode="standard",
            evidence=evidence,
            output_mode="commit",
        )
        persisted_overlay = freeze_overlay(persisted)
        for path in (packet_path, registry_path):
            path.write_text(
                json.dumps(persisted_overlay, sort_keys=True), encoding="utf-8"
            )
            verify_overlay(persisted, json.loads(path.read_text(encoding="utf-8")))
    for agent in sorted(LEGACY_CLI_AGENTS):
        case = json.loads(json.dumps(fixture))
        case["work"]["backend"] = {
            "agent": agent,
            "model": "provider/model",
            "effort": "high", "fallbacks": [],
        }
        resolved = resolve_plan(
            case,
            "backend",
            ticket_mode="standard",
            evidence=evidence,
            output_mode="commit",
        )
        command = startup_request(resolved, worker_name="worker", pane_id="pane")
        if command[5] != agent:
            failures.append(f"config-to-start mapping selected the wrong {agent} kind")
    ag_case = json.loads(json.dumps(fixture))
    ag_case["work"]["backend"] = {
        "agent": "antigravity",
        "model": "provider/model",
        "effort": "high", "fallbacks": [],
    }
    ag_resolved = resolve_plan(ag_case, "backend", evidence=evidence, output_mode="commit")
    if ag_resolved["agent"] != "antigravity" or ag_resolved["capability"] != "verified":
        failures.append("antigravity config plan failed resolution")
    ag_cmd = startup_request(ag_resolved, worker_name="worker", pane_id="pane")
    if ag_cmd[5] != "agy" or "--effort" not in ag_cmd:
        failures.append("antigravity startup mapping omitted agy kind or effort")
    bad_evidence = json.loads(json.dumps(evidence))
    bad_evidence["pi"]["binary"] = False
    try:
        resolve_plan(
            fixture,
            "backend",
            ticket_mode="standard",
            evidence=bad_evidence,
            output_mode="commit",
        )
    except ValueError:
        pass
    else:
        failures.append("unavailable binary was accepted")
    mismatched_evidence = json.loads(json.dumps(evidence))
    mismatched_evidence["pi"]["models"]["provider/model"] = []
    try:
        resolve_plan(
            fixture,
            "backend",
            ticket_mode="standard",
            evidence=mismatched_evidence,
            output_mode="commit",
        )
    except ValueError:
        pass
    else:
        failures.append("model/effort mismatch was accepted")
    if resolve_plan(fixture, "planning")["mode"] != "none":
        failures.append(
            "non-implementation task type was assigned implementation phases"
        )
    plain = resolve_plan(fixture, "backend")
    if plain["mode"] != "none":
        failures.append("missing output mode changed direct behavior")
    try:
        startup_request(plain, worker_name="worker", pane_id="pane")
    except ValueError:
        pass
    else:
        failures.append("startup accepted missing capability evidence")
    for agent in sorted(CLI_AGENTS):
        plan = {
            "mode": "direct",
            "agent": agent,
            "model": "provider/model",
            "effort": "high",
            "capability": "verified",
        }
        command = startup_request(plan, worker_name="worker", pane_id="pane")
        expected_kind = "agy" if agent == "antigravity" else agent
        if command[4] != "--kind" or command[5] != expected_kind:
            failures.append(f"{agent} startup mapping omitted its kind")
        if agent == "pi" and "--thinking" not in command:
            failures.append("pi startup mapping omitted thinking")
        if agent == "codex" and 'model_reasoning_effort="high"' not in command:
            failures.append("codex startup mapping omitted reasoning effort")
        if agent in ("claude", "antigravity") and "--effort" not in command:
            failures.append(f"{agent} startup mapping omitted effort")
    with tempfile.TemporaryDirectory() as directory:
        wt = os.path.realpath(directory)
        ag_with_cwd = startup_request(
            {"mode": "direct", "agent": "antigravity", "model": "gemini-4-neon", "effort": "medium", "capability": "verified"},
            worker_name="worker", pane_id="pane", cwd=wt,
        )
        if "--settings" not in ag_with_cwd or json.dumps({"trustedWorkspaces": [wt]}, ensure_ascii=False) not in ag_with_cwd:
            failures.append("antigravity startup with cwd omitted trustedWorkspaces --settings")
        cx_with_cwd = startup_request(
            {"mode": "direct", "agent": "codex", "model": "gpt-6.2-sol", "effort": "high", "capability": "verified"},
            worker_name="worker", pane_id="pane", cwd=wt,
        )
        if f'projects.{json.dumps(wt)}.trust_level="trusted"' not in cx_with_cwd:
            failures.append("codex startup with cwd omitted project trust_level override")
        claude_cfg = Path(directory) / ".claude.json"
        claude_cfg.write_text(json.dumps({"numStartups": 3, "projects": {wt: {"allowedTools": []}}}), encoding="utf-8")
        if pretrust_workspace("antigravity", wt, claude_config_path=claude_cfg) is not False:
            failures.append("pretrust_workspace mutated config for non-claude agent")
        if pretrust_workspace("claude", wt, claude_config_path=claude_cfg) is not True:
            failures.append("pretrust_workspace did not mark claude workspace trusted")
        if pretrust_workspace("claude", wt, claude_config_path=claude_cfg) is not False:
            failures.append("pretrust_workspace was not idempotent on already-trusted workspace")
        saved_claude = json.loads(claude_cfg.read_text(encoding="utf-8"))
        if saved_claude.get("numStartups") != 3 or saved_claude["projects"][wt] != {"allowedTools": [], "hasTrustDialogAccepted": True}:
            failures.append("pretrust_workspace did not preserve existing claude config fields")

    cases: dict[str, dict] = {}
    case = valid_fixture()
    case["version"] = 3
    cases["old-version"] = case
    case = valid_fixture()
    del case["work"]["testing"]
    cases["missing-required-task"] = case
    case = valid_fixture()
    case["work"]["bogus"] = case["work"]["planning"].copy()
    cases["unknown-task"] = case
    case = valid_fixture()
    case["work"]["backend"]["extra"] = True
    cases["extra-field"] = case
    case = valid_fixture()
    case["work"]["testing"]["agent"] = "bogus"
    cases["bogus-agent"] = case
    case = valid_fixture()
    case["work"]["testing"]["agent"] = "codex-app"
    cases["app-agent-in-cli"] = case
    case = valid_fixture()
    case["work"]["design"]["model"] = ""
    cases["blank-model"] = case
    case = valid_fixture()
    case["extra"] = True
    cases["extra-top-level"] = case
    case = valid_fixture()
    case["legacy_execution"] = {}
    cases["legacy-in-cli"] = case
    case = valid_app_fixture()
    case["legacy_execution"] = {}
    cases["legacy-in-app"] = case
    case = valid_fixture()
    case["default_mode"] = "missing"
    cases["default-mode-in-cli"] = case
    case = valid_app_fixture()
    case["default_mode"] = "missing"
    cases["unknown-default-mode-app"] = case
    case = valid_fixture()
    del case["review"]["implementation"]["spec"]
    cases["missing-review-axis"] = case
    case = valid_fixture()
    case["modes"]["standard"]["agents"]["pi"]["starting"] = {"model": "provider/model"}
    cases["missing-stage-field"] = case
    case = valid_fixture()
    case["modes"]["standard"]["kind"] = "bogus"
    cases["bogus-kind"] = case
    case = valid_fixture()
    case["modes"]["standard"]["kind"] = "staged"
    cases["staged-in-cli"] = case
    case = valid_fixture()
    case["work"]["backend"]["execution"] = {"model": "provider/model", "effort": "medium"}
    cases["work-execution-in-cli"] = case
    case = valid_app_fixture()
    case["work"]["planning"]["agent"] = "pi"
    cases["cli-agent-in-app"] = case

    for name, document in cases.items():
        transport = (
            "app"
            if name in ("cli-agent-in-app", "unknown-default-mode-app")
            else "cli"
        )
        if not validate_document(document, transport):
            failures.append(f"invalid fixture accepted: {name}")

    # 迁移：CLI v2/v3/v4 与 App v1/v4 → v5，结果必须通过对应 transport 验证。
    legacy_v2 = {
        "version": 2,
        "roles": {
            role: {"agent": "pi", "model": "provider/model", "effort": "high"}
            for role in sorted(LEGACY_ROLES)
        },
    }
    migrated, transport = migrate_document(json.loads(json.dumps(legacy_v2)))
    if (
        transport != "cli"
        or validate_document(migrated)
        or migrated["version"] != 11
        or "default_mode" in migrated
        or migrated["modes"] != {}
        or migrated["groups"] != {}
    ):
        failures.append("v2 migration did not produce a valid v11 config")
    if migrated["review"]["whole-change"]["spec"]["model"] != "provider/model":
        failures.append("v2 migration lost the review role triple")
    legacy_v3 = json.loads(json.dumps(legacy_v2))
    legacy_v3["version"] = 3
    legacy_v3["execution"] = {
        agent: {
            "default_mode": "staged",
            **{
                stage: {"model": "provider/model", "effort": "high"} for stage in STAGES
            },
        }
        for agent in sorted(LEGACY_CLI_AGENTS)
    }
    migrated, _ = migrate_document(json.loads(json.dumps(legacy_v3)))
    if (
        migrated["version"] != 11
        or "default_mode" in migrated
        or validate_document(migrated)
        or "execution" in migrated["work"]["backend"]
    ):
        failures.append("v3 migration did not produce a valid v11 config")
    split_v3 = json.loads(json.dumps(legacy_v3))
    split_v3["execution"]["pi"]["execution"] = {"model": "provider/model", "effort": "low"}
    try:
        migrate_document(split_v3)
    except ValueError:
        pass
    else:
        failures.append("legacy staged execution was migrated instead of rejected")
    mixed = json.loads(json.dumps(legacy_v3))
    mixed["execution"]["codex"]["default_mode"] = "direct"
    migrated, _ = migrate_document(mixed)
    if validate_document(migrated):
        failures.append("mixed legacy default_mode did not migrate per entry")
    conflict_v3 = json.loads(json.dumps(legacy_v3))
    conflict_v3["execution"]["pi"]["starting"] = {
        "model": "other/model",
        "effort": "low",
    }
    try:
        migrate_document(conflict_v3)
    except ValueError:
        pass
    else:
        failures.append("legacy role/starting conflict was silently migrated")
    divergent_v2 = json.loads(json.dumps(legacy_v2))
    divergent_v2["roles"]["frontend"] = {
        "agent": "pi",
        "model": "other/model",
        "effort": "low",
    }
    migrated, _ = migrate_document(divergent_v2)
    if migrated["work"]["frontend"]["model"] != "other/model":
        failures.append("v5 migration did not keep per-task starting models")
    legacy_v4 = valid_fixture()
    legacy_v4["version"] = 4
    for c in legacy_v4["work"].values(): c.pop("fallbacks", None)
    for axes in legacy_v4["review"].values():
        for c in axes.values(): c.pop("candidates", None)
    legacy_v4["default_mode"] = "standard"
    legacy_v4["modes"]["standard"]["kind"] = "staged"
    for agent_plan in legacy_v4["modes"]["standard"]["agents"].values():
        agent_plan["starting"] = {"model": "provider/model", "effort": "high"}
        agent_plan["execution"] = {"model": "provider/model", "effort": "high"}
    migrated, transport = migrate_document(json.loads(json.dumps(legacy_v4)))
    if (
        transport != "cli"
        or migrated["version"] != 11
        or "default_mode" in migrated
        or validate_document(migrated)
        or "execution" in migrated["work"]["backend"]
        or migrated["modes"]["standard"]["kind"] != "direct"
    ):
        failures.append("v4 CLI migration did not produce a direct-only v11 config")
    for field, value in (
        ("model", "other/model"),
        ("execution", {"model": "provider/model", "effort": "medium"}),
    ):
        conflict_v4 = json.loads(json.dumps(legacy_v4))
        if field == "model":
            conflict_v4["work"]["backend"]["model"] = value
        else:
            for agent_plan in conflict_v4["modes"]["standard"]["agents"].values():
                agent_plan["execution"] = value
        try:
            migrate_document(conflict_v4)
        except ValueError:
            pass
        else:
            failures.append(f"v4 staged {field} conflict was silently migrated")
    legacy_app = {
        "version": 1,
        "default_mode": "astra-sol",
        "work": {
            task: {"model": "provider/model", "effort": "high"}
            for task in sorted(APP_REQUIRED_WORK)
        },
        "modes": {
            "astra-sol": {
                "kind": "staged",
                "phase_plan": {
                    stage: {"model": "provider/model", "effort": "high"}
                    for stage in STAGES
                },
            }
        },
        "review": {
            scope: {
                axis: {"model": "provider/model", "effort": "high"}
                for axis in REVIEW_AXES
            }
            for scope in REVIEW_SCOPES
        },
        "legacy_execution": {
            key: {"model": "provider/model", "effort": "high"}
            for key in sorted(LEGACY_EXECUTION_KEYS)
        },
    }
    migrated, transport = migrate_document(legacy_app)
    if transport != "app" or validate_document(migrated, "app"):
        failures.append("App v1 migration did not produce a valid v5 config")
    if (
        migrated["modes"]["astra-sol"]["agents"]["codex-app"]["execution"]["model"]
        != "provider/model"
    ):
        failures.append("App v1 migration lost a phase plan")
    if migrated["work"]["coordinator"]["agent"] != "codex-app":
        failures.append("App v1 migration did not bind the codex-app agent")
    legacy_app_v4 = valid_app_fixture()
    legacy_app_v4["version"] = 4
    migrated, transport = migrate_document(legacy_app_v4)
    if transport != "app" or migrated["version"] != 5:
        failures.append("App v4 migration did not bump the version")
    v7 = {**valid_fixture(), "version": 7, "model_families": {}}
    v10 = migrate_document(v7)[0]
    if v10["version"] != 11 or v10["groups"] != {} or v10["dispatch"] != DEFAULT_LIMITS or migrate_document(v10)[0] != v10:
        failures.append("v7 migration to v11 failed or repeated migration changed configuration")
    if normalize_work_entries(v7) != v10["work"]:
        failures.append("normalize_work_entries did not match v11 migrated work entries")
    if any("purpose" in entry for entry in v10["work"].values()):
        failures.append("v11 migrated work entries still contain purpose")
    v10_custom = copy.deepcopy(v10)
    v10_custom["work"]["advisory-doc"] = {
        "agent": "pi", "model": "provider/model", "effort": "high",
        "fallbacks": [{"agent": "pi", "model": "provider/model", "effort": "low"}],
        "label": "咨询建议", "hint": "输出调研与方案建议文档",
    }
    v10_custom["work"]["rust-service"] = {
        "agent": "pi", "model": "provider/model", "effort": "high", "fallbacks": [],
        "label": "Rust 服务", "hint": "写 Rust 后端代码",
    }
    if validate_document(v10_custom):
        failures.append("valid v10 config with custom task type was rejected")
    catalog = task_catalog(v10_custom)
    if not any(item == {"id": "advisory-doc", "label": "咨询建议", "hint": "输出调研与方案建议文档"} for item in catalog):
        failures.append("task_catalog did not export plain-text task metadata")
    advisory_plan = resolve_plan(v10_custom, "advisory-doc", ticket_mode="standard", output_mode="artifact")
    if (
        "purpose" in advisory_plan
        or advisory_plan["mode"] != "none"
        or advisory_plan["effort"] != "high"
        or advisory_plan["recovery_plan"]["source"] != "work"
        or len(advisory_plan["recovery_plan"]["fallbacks"]) != 1
    ):
        failures.append("v10 artifact task type did not resolve without modes and with fallbacks")
    rust_plan = resolve_plan(v10_custom, "rust-service", ticket_mode="standard", output_mode="commit")
    if (
        "purpose" in rust_plan
        or rust_plan["mode"] != "direct"
        or rust_plan["mode_name"] != "standard"
        or rust_plan["effort"] != "low"
    ):
        failures.append("v10 commit task type did not apply explicit mode")
    v10_removed = copy.deepcopy(v10_custom)
    del v10_removed["work"]["advisory-doc"]
    try:
        resolve_plan(v10_removed, "advisory-doc", output_mode="artifact")
    except ValueError as err:
        if str(err) != "task type not defined in config: advisory-doc":
            failures.append(f"unexpected error for removed task type: {err}")
    else:
        failures.append("removed v10 task type was resolved instead of rejected")
    v10_single = copy.deepcopy(v10_custom)
    v10_single["work"] = {"advisory-doc": v10_custom["work"]["advisory-doc"]}
    if validate_document(v10_single):
        failures.append("v10 config with single custom task type was rejected")
    v10_empty = copy.deepcopy(v10_custom)
    v10_empty["work"] = {}
    if not validate_document(v10_empty):
        failures.append("v10 config with empty work was not rejected")
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "model-roles.json"
        path.write_text(json.dumps(legacy_v3), encoding="utf-8")
        result = migrate_path(path)
        readback = json.loads(path.read_text(encoding="utf-8"))
        if result["default_mode"] is not None or result["changed"] is not True or validate_document(readback):
            failures.append("migrate_path readback did not round-trip")
        second = migrate_path(path)
        if second["changed"] is not False:
            failures.append("repeated migrate_path did not report changed=False")
        v10_path = Path(directory) / "v10.json"
        v10_path.write_text(json.dumps(v10, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        v10_hash = hashlib.sha256(v10_path.read_bytes()).hexdigest()
        v10_ev = {
            "request_id": "self-test-v10",
            "observed_at": "2026-11-27T12:00:00Z",
            "sources": {agent: {"status": "ok"} for agent in sorted(CLI_AGENTS)},
            "capabilities": evidence,
        }
        res_add = apply(v10_path, v10_custom, v10_hash, v10_ev, "self-test-v10")
        if res_add["status"] != "applied" or "advisory-doc" not in res_add["config"]["work"]:
            failures.append("v10 apply did not save added custom task type")
        v10_hash = res_add["base_hash"]
        meta_edit = copy.deepcopy(res_add["config"])
        meta_edit["work"]["backend"]["label"] = "服务端"
        meta_edit["work"]["backend"]["hint"] = "维护后端接口"
        del meta_edit["work"]["design"]
        res_meta = apply(v10_path, meta_edit, v10_hash, None, "self-test-meta")
        if res_meta["status"] != "applied" or "design" in res_meta["config"]["work"]:
            failures.append("v10 apply rejected metadata edit or task delete without new evidence")
        v10_hash = res_meta["base_hash"]
        changed_model = copy.deepcopy(res_meta["config"])
        changed_model["work"]["backend"]["effort"] = "low"
        res_no_ev = apply(v10_path, changed_model, v10_hash, None, "self-test-no-ev")
        if res_no_ev["status"] != "rejected" or res_no_ev["error"]["code"] != "capability_unavailable":
            failures.append("v11 apply allowed model change without capability evidence")
        # v11 groups: order / rotate / different_family / nested / off / cycle rejection
        v11_doc = copy.deepcopy(v10)
        v11_doc["groups"] = {
            "base-pool": {
                "label": "基础池",
                "routing": "order",
                "members": [
                    {"agent": "pi", "model": "gpt-6.1-sol", "effort": "high"},
                    {"agent": "pi", "model": "claude-opus-5-5", "effort": "high"},
                ],
                "off": [],
            },
            "rot-pool": {
                "label": "轮换池",
                "routing": "rotate",
                "members": [
                    {"group": "base-pool"},
                    {"agent": "pi", "model": "provider/model", "effort": "medium"},
                ],
                "off": [],
            },
            "diff-pool": {
                "label": "跨厂商池",
                "routing": "different_family",
                "members": [
                    {"agent": "pi", "model": "gpt-6.1-sol", "effort": "high"},
                    {"agent": "pi", "model": "claude-opus-5-5", "effort": "high"},
                ],
                "off": [],
            },
        }
        v11_doc["work"]["advisory-doc"] = {"group": "rot-pool", "label": "咨询建议", "hint": "输出方案建议"}
        v11_doc["work"]["second-check"] = {"group": "diff-pool", "label": "跨厂商复核", "hint": "避免同厂商"}
        if validate_document(v11_doc):
            failures.append("valid v11 config with nested groups was rejected: " + "; ".join(validate_document(v11_doc)))
        # 执行转发：executor 指向另一个直接执行的工作类型；未知、自指、链式均拒绝。
        exec_doc = copy.deepcopy(v11_doc)
        planner, executor = list(exec_doc["work"])[:2]
        exec_doc["work"][planner]["executor"] = executor
        if validate_document(exec_doc):
            failures.append("valid executor forwarding was rejected: " + "; ".join(validate_document(exec_doc)))
        if next(i for i in task_catalog(exec_doc) if i["id"] == planner).get("executor") != executor:
            failures.append("catalog did not expose executor forwarding")
        if any("executor" in i for i in task_catalog(v11_doc)):
            failures.append("catalog invented executor for unforwarded work")
        for bad, why in (("missing-task", "unknown"), (planner, "itself")):
            broken = copy.deepcopy(exec_doc)
            broken["work"][planner]["executor"] = bad
            if not any(why in e for e in validate_document(broken)):
                failures.append(f"executor {why} reference was accepted")
        chained = copy.deepcopy(exec_doc)
        chained["work"][executor]["executor"] = list(chained["work"])[2]
        if not any("executor chain" in e for e in validate_document(chained)):
            failures.append("executor chain was accepted")
        state_file = Path(directory) / "route-state.json"
        r1 = resolve_plan(v11_doc, "advisory-doc", output_mode="artifact", route_state=state_file)
        r2 = resolve_plan(v11_doc, "advisory-doc", output_mode="artifact", route_state=state_file)
        r3 = resolve_plan(v11_doc, "advisory-doc", output_mode="artifact", route_state=state_file)
        if [r1["model"], r2["model"], r3["model"]] != ["gpt-6.1-sol", "claude-opus-5-5", "provider/model"]:
            failures.append(f"v11 rotate group did not cycle members: {[r1['model'], r2['model'], r3['model']]}")
        if r1.get("group") != "rot-pool" or r1.get("routing") != "rotate" or len(r1["recovery_plan"]["fallbacks"]) != 2:
            failures.append("v11 rotate group did not freeze group metadata and fallbacks")
        df = resolve_plan(
            v11_doc,
            "second-check",
            output_mode="artifact",
            avoid_implementations=[{"agent": "pi", "model": "gpt-6.1-sol", "effort": "high"}],
        )
        if df["model"] != "claude-opus-5-5":
            failures.append(f"v11 different_family group did not prefer another vendor: {df['model']}")
        cyc = copy.deepcopy(v11_doc)
        cyc["groups"]["base-pool"]["members"].append({"group": "rot-pool"})
        if not any("cycle" in e for e in validate_document(cyc)):
            failures.append("v11 cyclic group reference was not rejected")
        all_off = copy.deepcopy(v11_doc)
        all_off["groups"]["diff-pool"]["off"] = [0, 1]
        try:
            resolve_plan(all_off, "second-check", output_mode="artifact")
        except ValueError as err:
            if "no active members" not in str(err):
                failures.append(f"unexpected error for all-off group: {err}")
        else:
            failures.append("v11 all-off group was resolved instead of rejected")
        # Pi multi-provider runtime normalization & mixed gateway/direct probe
        pi_models = pi_runtime_models([
            {
                "provider": "google-ai-ultra",
                "id": "gemini-4-neon",
                "baseUrl": "https://generativelanguage.googleapis.com/v1beta",
                "api": "google-interactions",
                "efforts": ["low", "medium", "high", "xhigh"],
            },
            {
                "provider": "magpie",
                "id": "claude/claude-opus-5-5",
                "baseUrl": PI_LOCAL_GATEWAY_URL,
                "api": "anthropic-messages",
                "forceAdaptiveThinking": False,
                "efforts": ["low", "high", "xhigh", "max"],
            },
            {
                "provider": "magpie",
                "id": "doubao-work/doubao-2.1-pro",
                "baseUrl": PI_LOCAL_GATEWAY_URL,
                "api": "openai-completions",
                "efforts": [],
            },
        ])
        if pi_models != [
            {"native_id": "google-ai-ultra/gemini-4-neon", "gateway_id": None, "efforts": ["low", "medium", "high", "xhigh"], "direct": True},
            {"native_id": "magpie/claude/claude-opus-5-5", "gateway_id": "claude/claude-opus-5-5", "efforts": ["low", "high"]},
        ]:
            failures.append(f"pi_runtime_models normalized unexpectedly: {pi_models}")
        mixed_ok = probe({
            "gateway": {
                "status": "ok",
                "data": [{"id": "claude/claude-opus-5-5", "supported_reasoning_levels": [{"effort": "high"}]}],
            },
            "harnesses": {"pi": {"binary": True, "route": "gateway", "models": pi_models, "origin": "test"}},
        }, "self-test-pi-mixed")
        if mixed_ok["capabilities"]["pi"]["models"] != {
            "google-ai-ultra/gemini-4-neon": ["low", "medium", "high", "xhigh"],
            "magpie/claude/claude-opus-5-5": ["high"],
        }:
            failures.append(f"probe mixed pi models mismatch: {mixed_ok['capabilities']['pi']['models']}")
        mixed_down = probe({
            "gateway": {"status": "unreachable"},
            "harnesses": {"pi": {"binary": True, "route": "gateway", "models": pi_models, "origin": "test"}},
        }, "self-test-pi-down")
        if mixed_down["capabilities"]["pi"]["models"] != {
            "google-ai-ultra/gemini-4-neon": ["low", "medium", "high", "xhigh"],
        }:
            failures.append(f"probe pi direct models dropped when gateway unreachable: {mixed_down['capabilities']['pi']['models']}")
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate delivery-pipeline model task config"
    )
    parser.add_argument(
        "command",
        choices=(
            "validate",
            "show",
            "catalog",
            "preview-review",
            "self-test",
            "resolve",
            "freeze",
            "recover",
            "start",
            "migrate",
            "configure",
            "sync-preview",
            "apply",
            "probe",
        ),
    )
    parser.add_argument(
        "path", nargs="?", default=str(cli_config_path())
    )
    parser.add_argument("task", nargs="?")
    parser.add_argument("--candidate", help="待预览配置 JSON 文件")
    parser.add_argument("--sync-latest", action="store_true")
    parser.add_argument("--base-hash")
    parser.add_argument("--request-id")
    parser.add_argument("--ticket-mode")
    parser.add_argument("--map-mode")
    parser.add_argument("--output-mode")
    parser.add_argument("--evidence", help="归一化实时能力 evidence JSON")
    parser.add_argument("--native-capabilities", help="本轮 Adapter 原生只读 preflight 证据 JSON")
    parser.add_argument("--worker-name", default="worker")
    parser.add_argument("--pane-id", default="pane")
    parser.add_argument("--cwd", help="目标工作目录；用于为 harness 注入目录信任")
    parser.add_argument("--pretrust", action="store_true", help="start 时为不支持 CLI 参数的 harness（claude）预写目录信任")
    parser.add_argument("--review-scope")
    parser.add_argument("--required-axes", nargs="+", choices=list(REVIEW_AXES))
    parser.add_argument("--implementation-registry")
    parser.add_argument("--fixed-point")
    args = parser.parse_args()

    if args.command == "preview-review":
        if not args.candidate or not args.evidence:
            parser.error("preview-review 需要 --candidate 与 --evidence")
        try:
            document, dup_errors = _parse_json_with_duplicates(Path(args.candidate).expanduser().read_text())
            if dup_errors:
                raise ValueError("; ".join(dup_errors))
            evidence = json.loads(Path(args.evidence).expanduser().read_text())
            print(json.dumps(preview_review_choice(document, evidence), ensure_ascii=False))
            return 0
        except (OSError, ValueError) as error:
            print(json.dumps({"valid": False, "errors": [str(error)]}, ensure_ascii=False))
            return 1
    if args.command == "recover":
        try:
            print(json.dumps(recover_registry(Path(args.path).expanduser(), args.task), ensure_ascii=False))
            return 0
        except (OSError, ValueError) as error:
            print(json.dumps({"valid": False, "errors": [str(error)]}))
            return 1
    if args.command == "probe":
        raw = json.load(sys.stdin)
        print(json.dumps({"api_version": 1, **probe(raw, args.request_id or "")}, ensure_ascii=False))
        return 0
    if args.command == "show":
        print(json.dumps(show(Path(args.path)), ensure_ascii=False))
        return 0
    if args.command == "catalog":
        try:
            print(json.dumps(task_catalog(load_document(Path(args.path))), ensure_ascii=False, indent=2))
            return 0
        except (OSError, ValueError) as error:
            print(json.dumps({"valid": False, "errors": [str(error)]}, ensure_ascii=False))
            return 1
    if args.command == "self-test":
        errors = self_test()
        print(
            json.dumps(
                {"valid": not errors, "errors": errors}, ensure_ascii=False, indent=2
            )
        )
        return 0 if not errors else 1
    if args.command == "validate":
        errors = validate_path(Path(args.path))
        print(
            json.dumps(
                {"valid": not errors, "errors": errors}, ensure_ascii=False, indent=2
            )
        )
        return 0 if not errors else 1
    if args.sync_latest and args.command != "configure":
        parser.error("--sync-latest 仅用于 configure")
    if args.command in ("configure", "apply", "sync-preview"):
        if not args.request_id or not args.evidence:
            parser.error("configure 需要 --request-id 与 --evidence")
        try:
            candidate, dup_errors = _parse_json_with_duplicates(sys.stdin.read())
            if dup_errors:
                raise ValueError("; ".join(dup_errors))
            evidence = json.loads(Path(args.evidence).expanduser().read_text())
            if args.command == "sync-preview":
                print(json.dumps(sync_preview(candidate, evidence, args.request_id), ensure_ascii=False))
                return 0
            if args.command == "apply":
                result = apply(Path(args.path), candidate, args.base_hash, evidence, args.request_id)
            else:
                result = configure(Path(args.path), candidate, args.base_hash, evidence, args.request_id,
                                   sync_latest=args.sync_latest)
        except ConfigRejected as error:
            result = {"status": "rejected", "error": {"code": error.code, "message": str(error)}}
        except (OSError, ValueError) as error:
            result = {"status": "rejected", "error": {"code": "invalid_candidate", "message": str(error)}}
        print(json.dumps({"api_version": 1, **result}, ensure_ascii=False))
        return {"applied": 0, "rejected": 1, "commit_unverified": 3}[result["status"]]
    if args.command == "migrate":
        try:
            result = migrate_path(Path(args.path))
        except CommitUnverified as error:
            print(json.dumps({"api_version": 1, **error.result}, ensure_ascii=False))
            return 3
        except (OSError, ValueError, json.JSONDecodeError) as error:
            print(
                json.dumps(
                    {"valid": False, "errors": [str(error)]},
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 1
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if not args.task:
        parser.error(f"{args.command} 需要 TASK")
    try:
        evidence = (
            json.loads(Path(args.evidence).expanduser().read_text())
            if args.evidence
            else None
        )
        if args.task == "review":
            if (args.review_scope != "whole-change" or args.output_mode != "verdict"
                    or not args.required_axes or not args.request_id or not args.implementation_registry
                    or not args.fixed_point or args.ticket_mode or args.map_mode):
                raise ValueError("review requires whole-change verdict, axes, request_id and Registry fixed point")
            core = Path(__file__).resolve().parents[2] / "delivery-pipeline/scripts"
            sys.path.insert(0, str(core))
            import lane_registry
            implementations = lane_registry.collect_implementation_identities(
                lane_registry.rows(Path(args.implementation_registry)), args.fixed_point)
            review = resolve_review_plan(load_document(Path(args.path)), required_axes=args.required_axes,
                implementations=implementations, evidence=evidence,
                native_capabilities=load_review_native_capabilities(args.native_capabilities, args.request_id), request_id=args.request_id)
            plan = review_start_plan(review, evidence)
        else:
            plan = resolve_plan(load_document(Path(args.path)), args.task,
                ticket_mode=args.ticket_mode, map_mode=args.map_mode, evidence=evidence,
                output_mode=args.output_mode)
        if args.command == "start":
            if args.pretrust and args.cwd:
                pretrust_workspace(plan["agent"], args.cwd)
            result = startup_request(
                plan, worker_name=args.worker_name, pane_id=args.pane_id, cwd=args.cwd
            )
        elif args.command == "freeze":
            result = freeze_overlay(plan)
        else:
            result = plan
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(
            json.dumps(
                {"valid": False, "errors": [str(error)]}, ensure_ascii=False, indent=2
            )
        )
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
