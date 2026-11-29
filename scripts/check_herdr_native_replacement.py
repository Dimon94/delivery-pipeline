"""外部 CLI 边界合同；不是原生验收。独立预期来自 DD414 response-lost 规则。"""
import importlib.util
import os
import sys
import tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('hr', ROOT/'skills/delivery-pipeline-herdr/scripts/replacement.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

def check():
    # 当前实现把 CLI JSON {result: ...} 的成功误当 Unknown。
    result = m.start_result(0, '{"result":{"type":"agent_started","agent":{"name":"r-test","pane_id":"w1:p2"}}}', '')
    assert result['status']=='unknown', '启动返回不能替代独立身份读回'
    for code, out, err in [(1,'','agent_not_ready'), (2,'','syntax'), (0,'{}','')]:
        assert m.start_result(code,out,err)['status']=='unknown'
    scope=dict(workspace_id='w1',tab_id='w1:t1',pane_id='w1:p2',terminal_id='term-test',cwd='/test')
    evidence={'pi':{'binary':True,'models':{'A':['high']}}}
    import subprocess
    retired=subprocess.Popen([sys.executable,'-c','pass'])
    retired.wait()
    commands=[]
    busy=False
    agents=[]
    def cli(*args):
        commands.append(args)
        if args[:2]==('pane','get'):
            return {'result':{'pane':scope}}
        if args[:2]==('pane','process-info'):
            return {'result':{'process_info':dict(pane_id='w1:p2',shell_pid=1,foreground_processes=[dict(pid=2 if busy else 1,name='zsh')])}}
        if args==('--version',):
            return 'herdr 0.9.5'
        if args==('agent','list'):
            return {'result':{'agents':agents}}
        raise AssertionError(args)
    native=m.NativeReplacement(scope,evidence,read_cli=cli)
    row=dict(lane_id='initial',agent='pi',model='A',effort='high',herdr={**scope,'agent_name':'initial','writer_pids':[retired.pid]})
    assert native.observe({**row, '_selected':row})['writer']=='exited'
    busy=True
    try: native.observe({**row, '_selected':row})
    except ValueError: pass
    else: raise AssertionError('foreground child treated as exited writer')
    busy=False
    request=dict(argv=['herdr','agent','start'],pane_id='w1:p2',agent_name='r-test',scope=scope)
    claimed={**row,'lane_id':'r-test','replacement_intent':dict(native_request=request)}
    import json
    from copy import deepcopy
    request['argv']=['herdr','agent','start','r-test','--kind','pi','--pane','w1:p2','--']
    raw=json.dumps(dict(id='cli:agent:start',error=dict(code='agent_start_failed',
                        message='agent process exited before becoming interactive')))
    def reply(out=raw, version='herdr 0.9.5', req=request, code=1):
        return m.start_result(code,'',out,version=version,request=req,request_id='r-test')
    positive=reply()
    assert positive['status']=='failed', '精确原请求退出回执必须支持正面失败'
    failed={**claimed,'replacement_intent':dict(status='failed',native_request=request,receipt=positive['receipt'])}
    failed['herdr']={**scope,'agent_name':'r-test'} # 从未成为 writer，没有 PID
    assert native.observe({**failed, '_selected':failed})['writer']=='exited'
    busy=True
    try: native.observe({**failed, '_selected':failed})
    except ValueError: pass
    else: raise AssertionError('failed receipt bypassed live writer')
    busy=False
    for bad in [reply(out=raw.replace('agent process exited before becoming interactive','agent start response did not include terminal_id')),
                reply(out=raw.replace('agent_start_failed','timeout')),reply(version='Unknown'),
                reply(code=0)]:
        assert bad['status']=='unknown'
    # Herdr 升级不阻断：版本号变了但原生错误信封完全一致，仍是正面失败。
    assert reply(version='herdr 0.9.6')['status']=='failed'
    for key,value in [('agent_name','other'),('pane_id','w1:p3')]:
        bad=deepcopy(request);bad[key]=value
        assert reply(req=bad)['status']=='unknown'
    for key,value in [('agent_name','other'),('scope',{**scope,'terminal_id':'other'})]:
        bad=deepcopy(failed);bad['replacement_intent']['native_request'][key]=value
        try: native.observe({**bad, '_selected':bad})
        except ValueError: pass
        else: raise AssertionError('receipt identity mismatch accepted')
    bad=deepcopy(failed)
    bad['replacement_intent']['receipt']['native_request']=deepcopy(request)
    bad['replacement_intent']['receipt']['native_request']['scope']['terminal_id']='another-terminal'
    try: native.observe({**bad, '_selected':bad})
    except ValueError: pass
    else: raise AssertionError('receipt for another terminal accepted')
    completed=deepcopy(failed);completed['replacement_intent']['status']='completed'
    try: native.observe({**completed, '_selected':completed})
    except ValueError: pass
    else: raise AssertionError('completed startup relabeled failed')

    assert native.reconcile(claimed)['status']=='unknown', 'absent agent is not negative request receipt'
    busy=True
    # 来自 Herdr 0.9.5 api schema 的 AgentInfo 字段，不能用自造 kind/status。
    agents.append(dict(name='r-test',pane_id='w1:p2',agent='pi',agent_status='idle',
                       interactive_ready=True,terminal_id=scope['terminal_id']))
    assert native.reconcile(claimed)['status']=='completed'
    agents[0]['terminal_id']='other'
    assert native.reconcile(claimed)['status']=='unknown'
    agents[0]['terminal_id']=scope['terminal_id']
    agents[0]['name']='other'
    assert native.reconcile(claimed)['status']=='unknown'
    # 真 Registry + 生产 execute；仅替换 CLI I/O，不另建预算或资格 owner。
    agents.clear();busy=False
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as td:
        path=Path(td)/'registry.md'
        triple=dict(agent='pi',model='A',effort='high')
        primary={**row,'lane_id':'a','state':'blocked','runtime':'herdr-pi-pane','work_item':'startup-case',
                 'recovery_plan':dict(plan_version=1,source='work',primary=triple,fallbacks=[triple,triple]),
                 'recovery_progress':dict(current_index=None,next_cursor=0)}
        # R1：旧 A 无启动资格仍可核实退出；只验证 canonical 选中的 B。
        selected=dict(agent='pi',model='B',effort='low')
        selected_source={**primary,'recovery_plan':{**primary['recovery_plan'],'fallbacks':[selected]}}
        for label,models in [('missing',{'A':['high']}),('effort',{'B':['high']}),('unknown',{}),('valid',{'B':['low']})]:
            selected_path=Path(td)/(label+'.md');m.lane_registry.write(selected_path,selected_source)
            _,v=m.lane_registry.read(selected_path,'a');before=selected_path.read_bytes()
            target_native=m.NativeReplacement(scope,{'pi':dict(binary=True,models=models)},read_cli=cli)
            try: result=m.lane_registry.claim(selected_path,'a',v,'selected','tool_or_model',target_native.observe)
            except ValueError:
                assert label!='valid' and selected_path.read_bytes()==before
            else:
                assert label=='valid' and result['model']=='B'
        m.lane_registry.write(path,primary)
        _,rev=m.lane_registry.read(path,'a')
        b=m.lane_registry.claim(path,'a',rev,'a-tool-error','tool_or_model',native.observe)
        with patch.dict(os.environ,{'HERDR_ENV':'1'}), patch.object(m.subprocess,'run',
                return_value=subprocess.CompletedProcess([],1,'',raw)) as start:
            failed=native.execute(path,b['lane_id'])
            assert failed['replacement_intent']['status']=='failed'
            assert native.execute(path,b['lane_id'])==failed and start.call_count==1
        _,rev=m.lane_registry.read(path,b['lane_id'])
        c=m.lane_registry.claim(path,b['lane_id'],rev,'b-start-failed','startup_failed',native.observe)
        assert c['recovery_progress']==dict(current_index=1,next_cursor=2)
        assert m.lane_registry.claim(path,b['lane_id'],rev,'b-start-failed','startup_failed',native.observe)==c
        # 没有原始回执的 launching：缺席不倒推，原请求不重发。
        m.lane_registry.bind_request(path,c['lane_id'],dict(request,agent_name=c['lane_id']),native.observe)
        def lost(_): raise OSError('response lost before durable receipt')
        try: m.lane_registry.launch(path,c['lane_id'],native.observe,lost)
        except OSError: pass
        pending=m.lane_registry.recover_launch(path,c['lane_id'],native.reconcile)
        assert pending['replacement_intent']['status']=='launching'
        assert 'receipt' not in pending['replacement_intent']
        # Unknown 原始回执可以留证；仍不得被缺席变成 failed。
        unknown=m.start_result(1,'','timeout')
        pending=m.lane_registry.recover_launch(path,c['lane_id'],lambda _:unknown)
        assert pending['replacement_intent']['receipt']['start_reply']['stderr']=='timeout'
        assert m.lane_registry.recover_launch(path,c['lane_id'],native.reconcile)['replacement_intent']['status']=='launching'
    # 正面 startup_failed 不能消费已成功启动的 intent（独立预期：用户任务第2项）。
    with tempfile.TemporaryDirectory() as td:
        path=Path(td)/'registry.md'
        triple=dict(agent='pi',model='A',effort='high')
        primary=dict(lane_id='a',work_item='w',role='frontend',runtime='herdr-pi-pane',state='blocked',mode=None,
                     **triple,recovery_plan=dict(plan_version=1,source='work',primary=triple,fallbacks=[triple,triple]),
                     recovery_progress=dict(current_index=None,next_cursor=0))
        obs=lambda _:dict(writer='exited',identity='match',capability='verified',gate='allowed')
        m.lane_registry.write(path,primary)
        _,rev=m.lane_registry.read(path,'a')
        b=m.lane_registry.claim(path,'a',rev,'f1','tool_or_model',obs)
        m.lane_registry.bind_request(path,b['lane_id'],{'test':'external boundary'},obs)
        m.lane_registry.launch(path,b['lane_id'],obs,lambda _:dict(status='completed',receipt={'native':'accepted'}))
        _,rev=m.lane_registry.read(path,b['lane_id'])
        before=path.read_bytes()
        try: m.lane_registry.claim(path,b['lane_id'],rev,'f2','startup_failed',obs)
        except ValueError: pass
        else: raise AssertionError('successful startup misclassified as positive startup failure')
        assert before==path.read_bytes()
    check_closed_source_pane()
    # 不依赖外部 HERDR_ENV，所有 CLI 都是边界替身，不控制真实宿主。
    print('Herdr native boundary contract: pass (external CLI substitute only)')


def check_closed_source_pane():
    """DD-694：源 pane 返回 pane_not_found 时，在安全核验满足前提下允许新目标 pane 合法认领；其余异常 fail-close。"""
    import json
    import subprocess
    retired = subprocess.Popen([sys.executable, '-c', 'pass'])
    retired.wait()
    evidence = {'pi': {'binary': True, 'models': {'A': ['high'], 'B': ['low']}}}
    with tempfile.TemporaryDirectory() as td:
        wt = Path(td) / 'wt-jb652'
        wt.mkdir()
        (wt / '.git').mkdir()
        source_scope = dict(workspace_id='wAS', tab_id='wAS:t1', pane_id='wAS:pR',
                            terminal_id='term-old', cwd=str(wt))
        target_scope = dict(workspace_id='wAS', tab_id='wAS:t1', pane_id='wAS:pNEW',
                            terminal_id='term-new', cwd=str(wt))
        triple_a = dict(agent='pi', model='A', effort='high')
        triple_b = dict(agent='pi', model='B', effort='low')
        source_row = dict(
            lane_id='jb-652-old', work_item='JB-652', role='backend',
            runtime='herdr-pi-pane', state='blocked', output_mode='checks', mode=None,
            worktree=str(wt), **triple_a,
            recovery_plan=dict(plan_version=1, source='work', primary=triple_a, fallbacks=[triple_b]),
            recovery_progress=dict(current_index=None, next_cursor=0),
            herdr={**source_scope, 'agent_name': 'jb-652-old', 'writer_pids': [retired.pid]},
        )

        # 真实失败证据：pane process-info --pane wAS:pR 返回 pane_not_found。
        proc_not_found = json.dumps(dict(
            id='cli:pane:process_info',
            error=dict(code='pane_not_found', message='pane not found'),
        ))
        get_not_found = json.dumps(dict(
            id='cli:pane:get',
            error=dict(code='pane_not_found', message='pane wAS:pR not found'),
        ))

        state = dict(mode='process_info_not_found', agents=[], target_busy=False)
        def cli(*args):
            if args == ('pane', 'get', 'wAS:pR'):
                if state['mode'] == 'get_not_found':
                    raise ValueError('native read Unknown: ' + get_not_found)
                if state['mode'] == 'other_error':
                    raise ValueError('native read Unknown: ' + json.dumps(
                        dict(id='cli:pane:get', error=dict(code='internal_error', message='boom'))))
                if state['mode'] == 'raw_text_error':
                    raise ValueError('native read Unknown: pane_not_found')
                return {'result': {'pane': source_scope}}
            if args == ('pane', 'process-info', '--pane', 'wAS:pR'):
                if state['mode'] == 'process_info_not_found':
                    raise ValueError('native read Unknown: ' + proc_not_found)
                if state['mode'] == 'wrong_id':
                    raise ValueError('native read Unknown: ' + json.dumps(
                        dict(id='cli:pane:list', error=dict(code='pane_not_found', message='pane not found'))))
                raise AssertionError(f'unexpected process-info mode: {state["mode"]}')
            if args == ('pane', 'get', 'wAS:pNEW'):
                if state['mode'] == 'target_gone':
                    raise ValueError('native read Unknown: ' + get_not_found)
                return {'result': {'pane': target_scope}}
            if args == ('pane', 'process-info', '--pane', 'wAS:pNEW'):
                sh_pid = state.get('target_shell_pid', 888888)
                fg = [dict(pid=999999, name='pi')] if state['target_busy'] else [dict(pid=sh_pid, name='zsh')]
                return {'result': {'process_info': dict(pane_id='wAS:pNEW', shell_pid=sh_pid, foreground_processes=fg)}}
            if args == ('agent', 'list'):
                return {'result': {'agents': list(state['agents'])}}
            raise AssertionError(args)

        native = m.NativeReplacement(target_scope, evidence, read_cli=cli)

        # 1. process-info 返回 pane_not_found（精确复现 JB-652-old-native-unavailable.json）-> 合法认领。
        reg_path = Path(td) / 'registry-proc.md'
        m.lane_registry.write(reg_path, source_row)
        _, rev = m.lane_registry.read(reg_path, 'jb-652-old')
        claimed = m.lane_registry.claim(reg_path, 'jb-652-old', rev, 'jb652-pane-closed', 'tool_or_model', native.observe)
        assert claimed['model'] == 'B' and claimed['replacement_of'] == 'jb-652-old'

        # 2. pane get 直接返回 pane_not_found -> 同样允许合法认领。
        state['mode'] = 'get_not_found'
        reg_get = Path(td) / 'registry-get.md'
        m.lane_registry.write(reg_get, source_row)
        _, rev = m.lane_registry.read(reg_get, 'jb-652-old')
        claimed_get = m.lane_registry.claim(reg_get, 'jb-652-old', rev, 'jb652-pane-closed-get', 'tool_or_model', native.observe)
        assert claimed_get['model'] == 'B' and claimed_get['replacement_of'] == 'jb-652-old'

        # 3. 安全反例（全须 fail-close，registry 零写入）：
        def assert_blocked(row_override=None, label=''):
            p = Path(td) / f'fail-{label}.md'
            r_in = row_override if row_override is not None else source_row
            m.lane_registry.write(p, r_in)
            _, rv = m.lane_registry.read(p, r_in['lane_id'])
            before = p.read_bytes()
            try:
                m.lane_registry.claim(p, r_in['lane_id'], rv, f'f-{label}', 'tool_or_model', native.observe)
            except ValueError:
                assert p.read_bytes() == before, f'{label}: registry mutated on failure'
            else:
                raise AssertionError(f'{label}: expected fail-close')

        # 3a. agent list 仍含原 pane / 原 terminal / 原 agent_name
        state['mode'] = 'process_info_not_found'
        for lbl, agent in [
            ('agent-pane', dict(name='other', pane_id='wAS:pR', terminal_id='term-x')),
            ('agent-term', dict(name='other', pane_id='wAS:pX', terminal_id='term-old')),
            ('agent-name', dict(name='jb-652-old', pane_id='wAS:pX', terminal_id='term-x')),
        ]:
            state['agents'] = [agent]
            assert_blocked(label=lbl)
        state['agents'] = []

        # 3b. writer_pids 仍有活进程，或缺失 writer_pids（且非 failed_start）
        live_row = {**source_row, 'herdr': {**source_row['herdr'], 'writer_pids': [os.getpid()]}}
        assert_blocked(live_row, label='live-pid')
        nopid_row = {**source_row, 'herdr': {**source_scope, 'agent_name': 'jb-652-old'}}
        assert_blocked(nopid_row, label='missing-pid')

        # 3c. 原工作树存在活跃写者：真实子进程 cwd 在 worktree 内，以及 git index.lock（含 worktree gitdir 文件）存在
        sleeper = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'], cwd=str(wt))
        try:
            assert_blocked(label='wt-live-proc')
            # 若该进程正是新目标 pane 的空闲 shell，则合法放行；但目标 pane 忙碌时仍 fail-close。
            state['target_shell_pid'] = sleeper.pid
            reg_shell = Path(td) / 'registry-target-shell.md'
            m.lane_registry.write(reg_shell, source_row)
            _, rv = m.lane_registry.read(reg_shell, 'jb-652-old')
            claimed_shell = m.lane_registry.claim(reg_shell, 'jb-652-old', rv, 'jb652-shell-ok', 'tool_or_model', native.observe)
            assert claimed_shell['model'] == 'B'
            state['target_busy'] = True
            assert_blocked(label='wt-target-busy')
            state['target_busy'] = False
            state.pop('target_shell_pid', None)
        finally:
            sleeper.terminate()
            sleeper.wait()
        lock_file = wt / '.git' / 'index.lock'
        lock_file.write_text('lock')
        try:
            assert_blocked(label='wt-git-lock')
        finally:
            lock_file.unlink()

        # 3d. 非 pane_not_found 异常（internal_error、纯文本非 JSON、错误 id）严格 fail-close
        for mode_name in ('other_error', 'raw_text_error', 'wrong_id'):
            state['mode'] = mode_name
            assert_blocked(label=mode_name)

        # 3e. 新目标 pane 自身 pane_not_found 时 verify_target 仍严格 fail-close
        state['mode'] = 'target_gone'
        try:
            native.verify_target('wAS:pNEW', claimed)
        except ValueError:
            pass
        else:
            raise AssertionError('verify_target accepted pane_not_found')

if __name__=='__main__': check()
