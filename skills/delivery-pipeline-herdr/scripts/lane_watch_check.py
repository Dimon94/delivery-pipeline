#!/usr/bin/env python3
"""用 fake Herdr 复跑终态监听与去重，不等待真实轮询间隔。"""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

SCRIPT = Path(__file__).with_name('lane-watch.sh')
CORE_DRIVER = SCRIPT.parents[2] / 'delivery-pipeline' / 'scripts' / 'driver.py'
sys.path.insert(0, str(CORE_DRIVER.parent))
import driver  # noqa: E402

FAKE_HERDR = '''import json
from pathlib import Path
import sys
root = Path(__file__).parent
args = sys.argv[1:]
if args[:2] == ['pane', 'read']:
    count = int((root / 'count').read_text())
    frames = json.loads((root / 'frames.json').read_text())
    (root / 'count').write_text(str(count + 1))
    # jsonl 场景：按轮询次数重生成 session.jsonl，前 K 轮 1 条 marker，之后 2 条
    if (root / 'jsonl_after').exists():
        k = int((root / 'jsonl_after').read_text())
        markers = 1 if count < k else 2
        marker = (root / 'marker').read_text() if (root / 'marker').exists() else 'LANE_DONE lane'
        lines = [
            json.dumps({'type': 'message', 'timestamp': '2026-01-01T00:00:0%dZ' % i,
                        'message': {'role': 'assistant',
                                    'content': [{'type': 'text', 'text': marker}]}})
            for i in range(markers)
        ]
        (root / 'session.jsonl').write_text('\\n'.join(lines) + '\\n')
    print(frames[min(count, len(frames) - 1)])
elif args[:2] == ['pane', 'get']:
    pane = {}
    if (root / 'session.jsonl').exists():
        pane['agent_session'] = {'value': str(root / 'session.jsonl')}
    if (root / 'statuses.json').exists():
        count = int((root / 'count').read_text())
        statuses = json.loads((root / 'statuses.json').read_text())
        pane['agent_status'] = statuses[min(count, len(statuses) - 1)]
    if pane:
        print(json.dumps({'result': {'pane': pane}}))
elif args[:2] == ['agent', 'prompt']:
    assert args[2] == 'coordinator'
    with (root / 'prompts.jsonl').open('a') as stream:
        stream.write(json.dumps([int((root / 'count').read_text()), args[3]]) + '\\n')
elif args[:2] == ['pane', 'list']:
    panes = [] if (root / 'pane-closed').exists() else [{'pane_id': 'worker'}]
    print(json.dumps({'result': {'panes': panes}}))
elif args[:2] == ['agent', 'list']:
    print(json.dumps({'result': {'agents': [{'pane_id': 'worker', 'name': 'fix'}]}}))
elif args == ['pane', 'close', 'worker']:
    (root / 'pane-closed').touch()
    print(json.dumps({'result': {}}))
else:
    raise SystemExit(2)
'''


def setup_case(root: Path, frames, jsonl_after=None):
    (root / 'frames.json').write_text(json.dumps(frames))
    (root / 'count').write_text('0')
    if jsonl_after is not None:
        (root / 'jsonl_after').write_text(str(jsonl_after))
        (root / 'session.jsonl').write_text('')
    (root / 'herdr').write_text(f'#!{sys.executable}\n' + FAKE_HERDR)
    (root / 'sleep').write_text('#!/bin/sh\nexit 0\n')
    for name in ('herdr', 'sleep'):
        (root / name).chmod(0o755)


def prompts_of(root: Path):
    p = root / 'prompts.jsonl'
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text().splitlines()]


def run(root: Path, **env):
    return subprocess.run(
        ['bash', str(SCRIPT), 'worker', 'coordinator', 'lane', '测试 lane'],
        env={**os.environ, 'PATH': f'{root}:{os.environ["PATH"]}',
             'LANE_WATCH_STATE_DIR': str(root), **env},
        capture_output=True, text=True, timeout=30,
    )


def git(cwd, *args):
    result = driver.run_git(str(cwd), *args)
    result.check_returncode()
    return result.stdout.strip()


def case_stale_visible_no_false_wake(root: Path):
    """map#765 回归：重挂 watcher 时屏上残留上一轮 LANE_DONE，数量不增则永不唤醒。"""
    setup_case(root, ['LANE_DONE lane\nworker 上轮报告残留…'])
    proc = subprocess.Popen(
        ['bash', str(SCRIPT), 'worker', 'coordinator', 'lane', '测试 lane'],
        env={**os.environ, 'PATH': f'{root}:{os.environ["PATH"]}',
             'LANE_WATCH_STATE_DIR': str(root)},
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    time.sleep(0.5)
    proc.terminate()
    proc.wait(timeout=5)
    assert prompts_of(root) == [], f'stale marker must not wake: {prompts_of(root)}'
    print('lane watcher: pass (stale visible marker, no false wake)')


def case_second_round_visible_wakes(root: Path):
    """map#765 回归：陈旧标记已在屏上，新一轮 LANE_DONE 出现（数量增）仍须唤醒一次。"""
    setup_case(root, ['LANE_DONE lane\n上轮残留', 'worker idle', 'LANE_DONE lane\nLANE_DONE lane'])
    result = run(root)
    assert result.returncode == 0, (result.returncode, result.stderr)
    prompts = prompts_of(root)
    assert len(prompts) == 1 and 'terminal fan-in:' in prompts[0][1], prompts
    print('lane watcher: pass (second-round visible marker wakes once)')


def case_jsonl_count_increase_wakes(root: Path):
    """jsonl 通道计数去重：建档轮已有 1 条不唤醒，第 3 轮询起增至 2 条才唤醒一次。"""
    setup_case(root, ['worker idle'] * 6, jsonl_after=3)
    result = run(root)
    assert result.returncode == 0, (result.returncode, result.stderr)
    prompts = prompts_of(root)
    assert len(prompts) == 1 and 'session jsonl 实证' in prompts[0][1], prompts
    print('lane watcher: pass (jsonl count increase wakes once, replay silent)')


def case_jsonl_commit_suffix_wakes(root: Path):
    """终态 `LANE_DONE <lane> <commit>` 带 commit 后缀仍计数唤醒。"""
    setup_case(root, ['worker idle'] * 6, jsonl_after=3)
    (root / 'marker').write_text('LANE_DONE lane abc1234')
    result = run(root)
    assert result.returncode == 0, (result.returncode, result.stderr)
    prompts = prompts_of(root)
    assert len(prompts) == 1 and 'session jsonl 实证' in prompts[0][1], prompts
    print('lane watcher: pass (commit-suffixed marker wakes once)')


def case_jsonl_sibling_lane_silent(root: Path):
    """`LANE_DONE lane-2` 不得唤醒 lane `lane` 的 watcher。"""
    setup_case(root, ['worker idle'] * 6, jsonl_after=3)
    (root / 'marker').write_text('LANE_DONE lane-2 abc1234')
    proc = subprocess.Popen(
        ['bash', str(SCRIPT), 'worker', 'coordinator', 'lane', '测试 lane'],
        env={**os.environ, 'PATH': f'{root}:{os.environ["PATH"]}',
             'LANE_WATCH_STATE_DIR': str(root)},
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    time.sleep(0.8)
    proc.terminate()
    proc.wait(timeout=5)
    assert prompts_of(root) == [], prompts_of(root)
    print('lane watcher: pass (sibling lane marker silent)')


def case_driver_quiet_and_wake(root: Path):
    """ADR-0026：有 driver.json 时终态行先交 Driver；退出 0 不唤醒，退出 10 带 Action 唤醒。"""
    for rc, expect in ((0, 0), (10, 1), (1, 1)):
        case = root / f'rc{rc}'
        case.mkdir()
        setup_case(case, ['worker idle'] * 6, jsonl_after=3)
        (case / 'marker').write_text('LANE_DONE lane abc1234')
        (case / 'driver.json').write_text('{}')
        fake = case / 'driver_run.py'
        fake.write_text(f'import sys\nopen({str(case / "driver_args")!r}, "w").write(" ".join(sys.argv[1:]))\n'
                        f'print(\'{{"action":"judge","id":"j","args":{{}}}}\')\nraise SystemExit({rc})\n')
        result = subprocess.run(
            ['bash', str(SCRIPT), 'worker', 'coordinator', 'lane', '测试 lane'],
            env={**os.environ, 'PATH': f'{case}:{os.environ["PATH"]}', 'LANE_WATCH_STATE_DIR': str(case),
                 'LANE_WATCH_MAP_DIR': str(case), 'DP_DRIVER_RUN': str(fake)},
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, (result.returncode, result.stderr)
        args = (case / 'driver_args').read_text()
        assert args == f'watch {case} LANE_DONE lane abc1234', args
        prompts = prompts_of(case)
        assert len(prompts) == expect, prompts
        if rc == 10:
            assert 'Driver Action' in prompts[0][1] and '"judge"' in prompts[0][1], prompts
        if rc == 1:
            assert 'Driver 未完成回收' in prompts[0][1] and 'merger' not in prompts[0][1], prompts
    print('lane watcher: pass (driver wait silent, driver action wakes once)')


def case_review_repair_wakes(root: Path, answer='pass'):
    """DD-697：真实 watcher 和 Driver 消费终态，只有 pane 使用替身。"""
    setup_case(root, ['worker idle'] * 6, jsonl_after=3)
    repo, tree = root / 'integration', root / 'fix'
    repo.mkdir()

    git(repo, 'init', '-qb', 'map')
    git(repo, 'config', 'user.name', 'Fixture')
    git(repo, 'config', 'user.email', 'fixture@example.invalid')
    git(repo, 'commit', '-qm', 'base', '--allow-empty')
    git(repo, 'worktree', 'add', '-qb', 'fix', str(tree))
    (tree / 'fix.txt').write_text('fixed\n')
    git(tree, 'add', 'fix.txt')
    git(tree, 'commit', '-qm', 'fix')
    commit = git(tree, 'rev-parse', 'HEAD')
    (root / 'marker').write_text(f'LANE_DONE lane {commit}')

    plan = {'tickets': [{'id': 'T1'}]}
    driver.write_json(root / 'driver.json', {
        'map': 'm1', 'plan': plan, 'published': 'fixture', 'grant': {'plan_sha': driver.plan_sha(plan)},
    })
    driver.persist_lanes(root, [
        {'lane_id': 'm1', 'role': 'map', 'state': 'running', 'integration_worktree_path': str(repo),
         'integration_branch': 'map', '_file': None},
        {'lane_id': 'T1', 'work_item': 'T1', 'role': 'backend', 'state': 'closed', '_file': None},
        {'lane_id': 'testing', 'work_item': 'm1#testing', 'role': 'testing', 'state': 'closed', '_file': None},
        {'lane_id': 'review', 'work_item': 'm1#review', 'role': 'review', 'output_mode': 'verdict',
         'state': 'blocked', 'blocked_reason': '原审查门禁缺少整改证据', '_file': None},
        {'lane_id': 'lane', 'work_item': 'm1', 'role': 'frontend', 'output_mode': 'commit', 'state': 'running',
         'worktree': str(tree), 'branch': 'fix', 'herdr': {'pane_id': 'worker', 'agent_name': 'fix'},
         '_file': str(root / 'registry-fix.md')},
    ])

    fixture_env = {**os.environ, 'HOME': str(root)}

    def core(*args):
        result = subprocess.run([sys.executable, str(CORE_DRIVER), *args], env=fixture_env,
                                text=True, capture_output=True)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    core('record', str(root), 'judge:diagnose:review:1', '{"lane_id":"lane"}')
    assert core('decide', str(root))['action'] == 'wait'
    result = run(root, HOME=str(root), LANE_WATCH_MAP_DIR=str(root),
                 DP_DRIVER_RUN=str(SCRIPT.with_name('driver_run.py')))
    assert result.returncode == 0, result.stderr
    fix = driver.closeout.latest_rows(root)['lane']
    next_action = core('decide', str(root))
    prompts = prompts_of(root)
    print(f"DD-697 fix: lane={fix['state']}, integrated={bool(fix.get('integrated_commit'))}, "
          f"pane_closed={(root / 'pane-closed').exists()}, WAKE={len(prompts)}, "
          f"next={next_action['args'].get('kind', next_action['action'])}", flush=True)
    assert fix['state'] == 'closed' and fix['integrated_commit'] == git(repo, 'rev-parse', 'HEAD'), fix
    assert (repo / 'fix.txt').read_text() == 'fixed\n' and (root / 'pane-closed').exists()
    assert len(prompts) == 1 and 'WAKE: Driver Action' in prompts[0][1] and next_action['id'] in prompts[0][1], prompts

    evidence = root / 'review-recheck.log'
    evidence.write_text(f'原审查门禁复验结果 {answer}\n')
    receipt = json.dumps({'answer': answer, 'evidence': str(evidence)})
    core('record', str(root), next_action['id'], receipt)
    after = core('run', str(root))
    review = driver.closeout.latest_rows(root)['review']
    assert json.loads((root / 'driver.json').read_text())['receipts'][next_action['id']]['evidence'] == str(evidence)
    assert core('record', str(root), next_action['id'], receipt)['duplicate'] is True
    assert core('signal', str(root), f'LANE_DONE lane {commit}') == {'signal': 'ignored'}
    if answer == 'pass':
        assert review['state'] == 'closed' and review['verdict'] == 'PASS', review
        assert after['action'] == 'render_present', after
        assert after['args']['html'].endswith('show-me-merge-review.html'), after
        assert after['args']['baseline'].endswith('merge-review.html'), after
        print(f"DD-697 review: lane={review['state']}, verdict={review['verdict']}, next={after['action']}")
    else:
        assert review['state'] == 'blocked' and after['id'] == 'judge:diagnose:review:2', (review, after)
        print(f"DD-697 review: lane={review['state']}, next={after['id']}")


def case_acceptance_timeout_wakes(root: Path):
    repo, tree = root / 'integration', root / 'work'
    git(root, 'init', '-qb', 'map', str(repo))
    git(repo, 'config', 'user.name', 'Fixture')
    git(repo, 'config', 'user.email', 'fixture@example.invalid')
    git(repo, 'commit', '-qm', 'base', '--allow-empty')
    base = git(repo, 'rev-parse', 'HEAD')
    git(repo, 'worktree', 'add', '-qb', 'work', str(tree))
    (tree / 'work.txt').write_text('work\n')
    git(tree, 'add', 'work.txt')
    git(tree, 'commit', '-qm', 'work')
    commit = git(tree, 'rev-parse', 'HEAD')
    setup_case(root, ['worker idle', f'LANE_DONE lane {commit}'])

    child_pid = root / 'child.pid'
    child = 'import time; time.sleep(5)'
    hanging_check = (
        'from pathlib import Path\n'
        'import subprocess, sys\n'
        f'p = subprocess.Popen([sys.executable, "-c", {child!r}])\n'
        'Path(sys.argv[1]).write_text(str(p.pid))\n'
        'p.wait()\n'
    )
    plan = {'tickets': [{'id': 'lane'}]}
    driver.write_json(root / 'driver.json', {
        'map': 'm1', 'plan': plan, 'published': 'fixture', 'grant': {'plan_sha': driver.plan_sha(plan)},
        'acceptance_timeout_seconds': 1,
        'contracts': {'lane': {'writable': ['work.txt'],
                               'check': [sys.executable, '-c', hanging_check, str(child_pid)]}},
    })
    driver.persist_lanes(root, [
        {'lane_id': 'm1', 'role': 'map', 'state': 'running', 'integration_worktree_path': str(repo),
         'integration_branch': 'map', '_file': None},
        {'lane_id': 'lane', 'work_item': 'lane', 'role': 'backend', 'output_mode': 'commit', 'state': 'running',
         'worktree': str(tree), 'branch': 'work', '_file': None},
    ])
    result = run(root, LANE_WATCH_BACKEND='tui', LANE_WATCH_MAP_DIR=str(root),
                 DP_DRIVER_RUN=str(SCRIPT.with_name('driver_run.py')), DP_ACCEPTANCE_TIMEOUT_SECONDS='20')
    assert result.returncode == 0, result.stderr
    lane = driver.closeout.latest_rows(root)['lane']
    prompts = prompts_of(root)
    reason = lane.get('blocked_reason') or ''
    print(f"DD-730: lane={lane['state']}, reason={reason or '无'}, WAKE={len(prompts)}", flush=True)
    assert lane['state'] == 'blocked' and '验收命令超时（1 秒）' in reason, lane
    assert git(repo, 'rev-parse', 'HEAD') == base, '验收超时的提交进入了集成分支'
    child_state = subprocess.run(['ps', '-o', 'stat=', '-p', child_pid.read_text()],
                                 capture_output=True, text=True).stdout.strip()
    assert not child_state or child_state.startswith('Z'), f'验收子进程仍存活：{child_state}'
    with (root / '.driver.lock').open('a') as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    assert len(prompts) == 1 and 'WAKE: Driver Action' in prompts[0][1] and 'judge:diagnose:lane:1' in prompts[0][1], prompts
    print('DD-730: 子进程已结束，锁可重新获取，协调者收到验收诊断 Action')


def case_blocked_wakes_once_then_resumes_for_done(root: Path):
    """worker 进入 blocked 时立刻边沿唤醒协调者一次，不重复刷屏，且继续监听直到 LANE_DONE。"""
    setup_case(root, ['running', 'approve?', 'approve?', 'resumed', 'LANE_DONE lane'])
    (root / 'statuses.json').write_text(json.dumps(['working', 'blocked', 'blocked', 'working', 'done']))
    result = run(root)
    assert result.returncode == 0, (result.returncode, result.stderr)
    prompts = prompts_of(root)
    assert len(prompts) == 2, prompts
    assert 'WAKE_BLOCKED:' in prompts[0][1], prompts[0]
    assert 'terminal fan-in:' in prompts[1][1], prompts[1]
    print('lane watcher: pass (blocked wakes once on edge, then catches LANE_DONE)')


def case_core_blocked_and_done_via_hc(root: Path):
    """Core 后端下 lane-watch.sh 走 hc get / hc read / hc send：blocked 边沿只叫一次，随后捕获 LANE_DONE。"""
    fake_hc = f'''#!{sys.executable}
import json, sys
from pathlib import Path
root = Path(__file__).parent
args = sys.argv[1:]
cmd = args[0]
if cmd == 'read':
    count = int((root / 'count').read_text())
    frames = json.loads((root / 'frames.json').read_text())
    (root / 'count').write_text(str(count + 1))
    print(frames[min(count, len(frames) - 1)])
elif cmd == 'get':
    count = int((root / 'count').read_text())
    statuses = json.loads((root / 'statuses.json').read_text())
    st = statuses[min(count, len(statuses) - 1)]
    print(json.dumps({{'address': 't7', 'state': 'live', 'status': {{'state': st}}}}))
elif cmd == 'send':
    assert args[1] == 'coordinator'
    with (root / 'prompts.jsonl').open('a') as stream:
        stream.write(json.dumps([int((root / 'count').read_text()), args[2]]) + '\\n')
else:
    raise SystemExit(2)
'''
    (root / 'frames.json').write_text(json.dumps(['running', 'approve?', 'approve?', 'resumed', 'LANE_DONE lane']))
    (root / 'statuses.json').write_text(json.dumps(['working', 'blocked', 'blocked', 'working', 'done']))
    (root / 'count').write_text('0')
    (root / 'hc').write_text(fake_hc)
    (root / 'sleep').write_text('#!/bin/sh\nexit 0\n')
    for name in ('hc', 'sleep'):
        (root / name).chmod(0o755)
    env = {
        **os.environ,
        'PATH': f'{root}:{os.environ["PATH"]}',
        'LANE_WATCH_BACKEND': 'core',
        'LANE_WATCH_STATE_DIR': str(root),
    }
    result = subprocess.run(['bash', str(SCRIPT), 't7', 'coordinator', 'lane', 'CORE-1'],
                            capture_output=True, text=True, env=env, timeout=10)
    assert result.returncode == 0, (result.returncode, result.stderr)
    prompts = prompts_of(root)
    assert len(prompts) == 2, prompts
    assert 'WAKE_BLOCKED:' in prompts[0][1] and 'hc read t7' in prompts[0][1], prompts[0]
    assert 'terminal fan-in:' in prompts[1][1], prompts[1]
    print('lane watcher: pass (core backend blocked edge + LANE_DONE via hc)')


def main():
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory)
        for i, case in enumerate((
            case_stale_visible_no_false_wake,
            case_second_round_visible_wakes,
            case_jsonl_count_increase_wakes,
            case_jsonl_commit_suffix_wakes,
            case_jsonl_sibling_lane_silent,
            case_driver_quiet_and_wake,
            case_acceptance_timeout_wakes,
            case_review_repair_wakes,
            lambda root: case_review_repair_wakes(root, 'blocked'),
            case_blocked_wakes_once_then_resumes_for_done,
            case_core_blocked_and_done_via_hc,
        )):
            root = base / f'case{i}'
            root.mkdir()
            case(root)


if __name__ == '__main__':
    main()
