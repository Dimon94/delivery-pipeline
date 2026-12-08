#!/bin/bash
# Lane watcher:CLI/Herdr lane 的 canonical 完成信号探测。
# 轮询 worker pane 输出，见到 packet 合同要求的 `LANE_DONE <lane_id> [commit]` 单行标记后
# prompt Coordinator Pane 唤醒 fan-in；pane 异常消失或超时也会唤醒。
# 不用 `herdr agent wait --until done`:CLI agent 完成回合回到 idle 不会触发
# `done` 事件,listener 会永久阻塞。
# Usage: lane-watch.sh <worker_pane_id> <coordinator_pane_id> <lane_id> <lane_label> [timeout_hours=2]
# LANE_WATCH_MAP_DIR 指向有 driver.json 的 map 目录时（ADR-0026 决策 4），见到终态行先跑
# Driver：driver_run.py 退出 0（wait 或程序已执行完）不唤醒；退出 10 带 Action 唤醒；出错回落旧 WAKE。
set -u
PANE="$1"; COORD="$2"; LANE_ID="$3"; LABEL="$4"; TIMEOUT_H="${5:-2}"
BACKEND="${LANE_WATCH_BACKEND:-tui}"
if [ "$BACKEND" != "core" ]; then
  export HERDR_ENV=1
fi
DEADLINE=$(( $(date +%s) + TIMEOUT_H*3600 ))
DRIVER_RUN="${DP_DRIVER_RUN:-$(dirname "$0")/driver_run.py}"

wake_coord() {
  if [ "$BACKEND" = "core" ]; then
    hc send "$COORD" "$1" >/dev/null 2>&1
  else
    herdr agent prompt "$COORD" "$1" >/dev/null 2>&1
  fi
}

# 终态行交给 Driver；返回 0 表示已处理（静默或已带 Action 唤醒），非 0 表示走旧 WAKE。
driver_wake() {
  [ -n "${LANE_WATCH_MAP_DIR:-}" ] && [ -f "${LANE_WATCH_MAP_DIR}/driver.json" ] || return 1
  ACTION=$(python3 "$DRIVER_RUN" watch "$LANE_WATCH_MAP_DIR" "$1" 2>/dev/null); RC=$?
  case "$RC" in
    0) return 0 ;;
    10) wake_coord "WAKE: Driver Action（$LABEL 终态已记录）：$ACTION 。执行该 Action 后用 driver.py record 交回回执，再调 driver_run.py run。"; return 0 ;;
    *) wake_coord "WAKE: Driver 未完成回收。检查 map $LANE_WATCH_MAP_DIR 与错误 $ACTION 后重跑 driver_run.py run。"; return 0 ;;
  esac
}
# 可视通道 LANE_DONE 增量检测基线（空 = 首轮建档）：watcher 重挂时屏上可能残留
# 上一轮 FINAL_REPORT 的 LANE_DONE 行，无增量检测会每次重挂都误唤醒（map#765 实证 4 次）。
# 只跟踪数量变化：陈旧标记滚出（减）不唤醒，新一轮标记出现（增）才唤醒，兼容多轮 rework。
VISIBLE_DONE_LAST=''
# blocked 边沿去重：非 blocked -> blocked 唤醒协调者一次，持续 blocked 不刷屏；恢复运行后清零。
BLOCKED_NOTIFIED=0

while [ "$(date +%s)" -lt "$DEADLINE" ]; do
  # jsonl 主通道（map#765 实证：屏扫只取可视区，LANE_DONE 滚出后 100% 错过；session jsonl 是 ground truth）
  # 同一次读取 agent_status，捕捉 worker 进入 blocked 等待回应的边沿事件。
  if [ "$BACKEND" = "core" ]; then
    PANE_INFO=$(hc get --json "$PANE" 2>/dev/null | python3 -c 'import json,sys
try:
    t=json.load(sys.stdin)
except Exception:
    t={}
print("")
print((t.get("status") or {}).get("state",""))' 2>/dev/null || true)
    READ_HINT="hc read $PANE"
  else
    PANE_INFO=$(herdr pane get "$PANE" 2>/dev/null | python3 -c 'import json,sys
try:
    p=json.load(sys.stdin).get("result",{}).get("pane",{})
except Exception:
    p={}
print(p.get("agent_session",{}).get("value",""))
print(p.get("agent_status",""))' 2>/dev/null || true)
    READ_HINT="herdr agent read $PANE"
  fi
  JSONL=$(printf '%s\n' "$PANE_INFO" | sed -n '1p')
  AGENT_STATUS=$(printf '%s\n' "$PANE_INFO" | sed -n '2p')
  if [ "$AGENT_STATUS" = "blocked" ]; then
    if [ "$BLOCKED_NOTIFIED" -eq 0 ]; then
      BLOCKED_NOTIFIED=1
      wake_coord "WAKE_BLOCKED: $LABEL (pane $PANE, lane $LANE_ID) 进入 blocked 状态，正在等待审批或提问回应。请用 $READ_HINT 检查后按规则回应或上报；本 watcher 继续监听终态 LANE_DONE。"
    fi
  else
    BLOCKED_NOTIFIED=0
  fi
  # map#1262 实证修复：jsonl 通道必须只数 assistant 输出的真实 marker；packet 投递回显的
  # toolResult 含 LANE_DONE 字样（指令原文）曾致两次 false-positive WAKE。
  # map#1262 codex lane 实证：rollout jsonl 是 response_item/message/output_text 结构，
  # pi 格式解析全漏（4 条 lane LANE_DONE 未捕获）；这里同时支持两种格式，
  # 输出匹配到的完整 marker 行（每行一条），由 shell 统一走去重与唤醒。
  MARKERS=$(
  if [ -n "$JSONL" ] && [ -f "$JSONL" ]; then python3 -c '
import json,sys
lane=sys.argv[2]
for line in open(sys.argv[1]):
    try: d=json.loads(line)
    except Exception: continue
    texts=[]
    if d.get("type")=="message" and d.get("message",{}).get("role")=="assistant":
        for p in d["message"].get("content",[]):
            if isinstance(p,dict) and p.get("text"): texts.append(p["text"])
    elif d.get("type")=="response_item":
        it=d.get("payload",{})
        if it.get("type")=="message" and it.get("role")=="assistant":
            for c in it.get("content",[]):
                if isinstance(c,dict) and c.get("type")=="output_text" and c.get("text"):
                    texts.append(c["text"])
    for t in texts:
        for ln in t.splitlines():
            ln=ln.strip()
            if ln=="LANE_DONE "+lane or ln.startswith("LANE_DONE "+lane+" "):
                print(ln)
' "$JSONL" "$LANE_ID" 2>/dev/null; fi)
  # jsonl 通道计数增量去重（2026-10-20 map#765 实证）：布尔 fired 档让同一 lane 的
  # rework 第 2 轮起 jsonl 通道永久失效；改为持久化已见标记数，建档轮不唤醒、
  # 数量增加才唤醒。建档轮已完成的 lane 依赖可视通道/超时兜底，恢复以 registry 证据为准。
  DONE_COUNT_FILE="${LANE_WATCH_STATE_DIR:-/tmp}/lane-watch-count-${LANE_ID}-done"
  DONE_NOW=$(printf '%s\n' "$MARKERS" | grep -c . || true)
  DONE_NOW=${DONE_NOW:-0}
  if [ ! -f "$DONE_COUNT_FILE" ]; then
    echo "$DONE_NOW" > "$DONE_COUNT_FILE"
  else
    DONE_LAST=$(cat "$DONE_COUNT_FILE" 2>/dev/null || echo 0)
    DONE_LAST=${DONE_LAST:-0}
    if [ "$DONE_NOW" -gt "$DONE_LAST" ]; then
      echo "$DONE_NOW" > "$DONE_COUNT_FILE"
      driver_wake "$(printf '%s\n' "$MARKERS" | tail -1)" && exit 0
      wake_coord "WAKE: $LABEL 已完成(session jsonl 实证 LANE_DONE $LANE_ID 新增)。按 delivery-pipeline terminal fan-in:把 lane $LANE_ID 交给 integration lane(merger)收口;merger 自身终态则重算 ready frontier 并派发下一批。"
      exit 0
    fi
  fi
  # --source visible 只取当前屏幕，避免匹配到已滚动走的历史回显（packet 指令文本本身含 LANE_DONE 字样，曾致两次误报）
  if [ "$BACKEND" = "core" ]; then
    OUT=$(hc read --lines 60 "$PANE" 2>/dev/null || true)
  else
    OUT=$(herdr pane read "$PANE" --source visible 2>/dev/null || true)
  fi
  # 行首锚定匹配单行标记，防止 worker 计划/回显文本中的子串误报（曾致 false-positive WAKE）；
  # 放行 Codex (`• `) 与 Claude (`⏺ `) 行首圆点前缀，并在送入 driver_wake 前剥除。
  # 增量检测：首轮轮询只建档不唤醒（重挂时屏上陈旧标记不算新）；之后数量增加才唤醒。
  VISIBLE_DONE_RE="^[[:space:]]*((•|⏺)[[:space:]]+)?LANE_DONE ${LANE_ID}([[:space:]]|$)"
  VISIBLE_DONE_NOW=$(printf '%s\n' "$OUT" | grep -cE "$VISIBLE_DONE_RE" || true)
  VISIBLE_DONE_NOW=${VISIBLE_DONE_NOW:-0}
  if [ -z "$VISIBLE_DONE_LAST" ]; then
    VISIBLE_DONE_LAST=$VISIBLE_DONE_NOW
  elif [ "$VISIBLE_DONE_NOW" -gt "$VISIBLE_DONE_LAST" ]; then
    driver_wake "$(printf '%s\n' "$OUT" | grep -E "$VISIBLE_DONE_RE" | tail -1 | sed -E 's/^[[:space:]]*((•|⏺)[[:space:]]+)?//')" && exit 0
    wake_coord "WAKE: $LABEL 已完成(pane $PANE 输出新增 LANE_DONE $LANE_ID 标记)。按 delivery-pipeline terminal fan-in:把 lane $LANE_ID 交给 integration lane(merger)收口;merger 自身终态则重算 ready frontier 并派发下一批。"
    exit 0
  fi
  VISIBLE_DONE_LAST=$VISIBLE_DONE_NOW
  # pane 消失(异常关闭)也唤醒 coordinator 处理
  if [ "$BACKEND" = "core" ]; then
    CORE_STATE=$(hc get --json "$PANE" 2>/dev/null | python3 -c 'import json,sys
try:
    print(json.load(sys.stdin).get("state",""))
except Exception:
    print("")' 2>/dev/null || true)
    if [ "$CORE_STATE" != "live" ]; then
      wake_coord "WAKE: $LABEL 的 pane $PANE 已消失(异常)。请检查 registry 中 lane $LANE_ID 的 worktree/commit/dirty 证据并按 fan-in 或 blocked 处理。"
      exit 0
    fi
  elif ! herdr pane get "$PANE" >/dev/null 2>&1; then
    wake_coord "WAKE: $LABEL 的 pane $PANE 已消失(异常)。请检查 registry 中 lane $LANE_ID 的 worktree/commit/dirty 证据并按 fan-in 或 blocked 处理。"
    exit 0
  fi
  sleep 20
done
# timeout: wake coordinator to check manually
wake_coord "WAKE: $LABEL watcher 超时(${TIMEOUT_H}h 未见 LANE_DONE $LANE_ID)。请人工检查 pane $PANE 与 registry 中 lane $LANE_ID 的状态。"
exit 1
