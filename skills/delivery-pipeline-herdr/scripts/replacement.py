"""Herdr replacement Adapter：仅消费共享 claim，不解析 work 配置。

observe 必须读取原生 writer/identity/capability/gate；未有版本匹配证据时禁止调用。
unknown 的 agent start 不自动重发。reconcile 使用原 pane/name/request 坐标，由宿主读回。
"""
import importlib.util
from pathlib import Path
import subprocess
import json
import os
import sys

HERE = Path(__file__).resolve().parent
CORE = HERE.parents[1] / 'delivery-pipeline/scripts'
# 本文件与 canonical replacement.py 同名；不经 sys.modules 的同名导入。
sys.path.insert(0,str(CORE))
import lane_registry
spec = importlib.util.spec_from_file_location('herdr_dispatch', HERE/'dispatch.py')
dispatch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dispatch)
mc = dispatch.load_model_config()


def execute(path, lane, observe, pane_id, evidence, verify_target, native_start=None, *, native_scope=None):
    if __import__('os').environ.get('HERDR_ENV')!='1':
        raise ValueError('dispatch unavailable: not inside a Herdr pane')
    claimed,_ = lane_registry.read(path,lane)
    if not claimed.get('runtime','').startswith('herdr-'):
        raise ValueError('transport identity mismatch')
    errors=mc.capability_errors(claimed['agent'],claimed['model'],claimed['effort'],evidence)
    if errors:
        raise ValueError('; '.join(errors))
    worktree = claimed.get('worktree') or (native_scope.get('cwd') if isinstance(native_scope, dict) else None)
    argv=mc.startup_request({**claimed,'mode':'direct','capability':'verified'},worker_name=lane,pane_id=pane_id,cwd=worktree)
    def native_observation(source):
        target=verify_target(pane_id,claimed)
        if target != {'pane_id':pane_id,'identity':'match','shell':'available','scope':'isolated_lane'}:
            raise ValueError('inspect: target pane identity/scope/availability Unknown')
        return observe(source)
    request={'argv':argv,'pane_id':pane_id,'agent_name':lane}
    if native_scope is not None:
        request['scope']=native_scope
    lane_registry.bind_request(path,lane,request,native_observation,runtime=dispatch.RUNTIME[claimed['agent']])
    def start(row):
        # 这个外部 seam 只替代原生 I/O；选序、预算、intent 均走真实 Registry。
        if native_start is not None:
            return native_start(argv,row)
        mc.pretrust_workspace(claimed['agent'], worktree)
        result = subprocess.run(argv,capture_output=True,text=True)
        if result.returncode != 0:
            raise ValueError('inspect original request: '+result.stderr.strip())
        receipt = json.loads(result.stdout)
        if not isinstance(receipt,dict) or receipt.get('ok',receipt.get('success')) is not True:
            raise ValueError('inspect: native acceptance Unknown')
        return dict(status='completed',receipt={'argv':argv,'native':receipt,'pane_id':pane_id,
                                               'request_id':row['lane_id']})
    return lane_registry.launch(path,lane,native_observation,start)


def start_result(returncode, stdout, stderr, *, version=None, request=None, request_id=None):
    """只识别 wait_for_named_agent 的精确错误信封；坐标来自本次调用。版本号只作证据，不作门。"""
    raw=dict(returncode=returncode,stdout=stdout,stderr=stderr)
    receipt=dict(start_reply=raw,version=version,native_request=request,request_id=request_id)
    unknown=dict(status='unknown',native_reply=raw,receipt=receipt,
                 gap='原请求结果 Unknown；缺席不证明未启动，不重发')
    if not str(version or '').startswith('herdr ') or returncode != 1 or not request or not request_id:
        return unknown
    argv=request.get('argv',[])
    scope=request.get('scope',{})
    if (request.get('agent_name')!=request_id or not scope.get('terminal_id')
            or request.get('pane_id')!=scope.get('pane_id')
            or argv[:4]!=['herdr','agent','start',request_id]
            or '--pane' not in argv or argv[argv.index('--pane')+1:argv.index('--pane')+2]!=[scope.get('pane_id')]):
        return unknown
    try:
        # 官方 print_response 将 error envelope 写到 stderr；不搜索任意子串。
        error=json.loads(stderr)
    except (ValueError,TypeError):
        return unknown
    if stdout.strip() or error != dict(id='cli:agent:start',error=dict(
            code='agent_start_failed',message='agent process exited before becoming interactive')):
        return unknown
    return dict(status='failed',native_reply=raw,receipt=receipt)


class NativeError(ValueError):
    """结构化 Herdr CLI 错误，保留原始 JSON error envelope 供精确判定。"""
    def __init__(self, message, envelope=None):
        super().__init__(message)
        self.envelope = envelope


def _error_envelope(error):
    if isinstance(error, NativeError) and isinstance(error.envelope, dict):
        return error.envelope
    if isinstance(error, ValueError):
        text = str(error)
        prefix = 'native read Unknown: '
        raw = text[len(prefix):] if text.startswith(prefix) else text
        try:
            parsed = json.loads(raw)
        except (ValueError, TypeError):
            return None
        if isinstance(parsed, dict):
            return parsed
    return None


def _is_pane_not_found(error, expected_id):
    envelope = _error_envelope(error)
    if not isinstance(envelope, dict) or envelope.get('id') != expected_id:
        return False
    err = envelope.get('error')
    return isinstance(err, dict) and err.get('code') == 'pane_not_found'


def _path_within(path, root):
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
        return True
    except (ValueError, OSError):
        return False


def _git_dir(worktree):
    dot_git = Path(worktree) / '.git'
    if dot_git.is_dir():
        return dot_git
    if dot_git.is_file():
        lines = dot_git.read_text().strip().splitlines()
        if lines and lines[0].startswith('gitdir:'):
            target = Path(lines[0].split(':', 1)[1].strip())
            return target if target.is_absolute() else (Path(worktree) / target).resolve()
    return None


def _find_worktree_writers(worktree, allowed_pids=()):
    root = Path(worktree)
    if not root.is_dir():
        raise ValueError('inspect: original worktree path missing or unreadable')
    git_dir = _git_dir(root)
    if git_dir is not None:
        for lock_name in ('index.lock', 'HEAD.lock', 'shallow.lock'):
            if (git_dir / lock_name).exists():
                raise ValueError(f'inspect: original worktree git lock active ({lock_name})')
    try:
        result = subprocess.run(['lsof', '-nP', '-d', 'cwd', '-F', 'pn'],
                                capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError(f'inspect: original worktree writer check Unknown: {error}')
    if result.returncode != 0:
        raise ValueError('inspect: original worktree writer check Unknown: ' + result.stderr.strip())
    allowed = {os.getpid(), *allowed_pids}
    writers = []
    current_pid = None
    for line in result.stdout.splitlines():
        if line.startswith('p'):
            try:
                current_pid = int(line[1:])
            except ValueError:
                current_pid = None
        elif line.startswith('n') and current_pid is not None:
            if current_pid not in allowed and _path_within(line[1:], root):
                writers.append(current_pid)
    return writers


class NativeReplacement:
    """生产调用方。scope 是调用者明确授权的坐标，不是观察结果。

    退出证据由同 terminal 的前台 shell + 原生 agent list 共同提供；源 pane 已关闭（pane_not_found）
    时改以 agent list、已记录 writer_pids 退出与原工作树无活跃写者共同核验。
    read_cli 与 find_worktree_writers 仅是外部 I/O 测试边界，正常调用使用有界 CLI。
    """
    def __init__(self, scope, evidence, *, read_cli=None, find_worktree_writers=None):
        self.scope = dict(scope)
        self.evidence = evidence
        self.read_cli = read_cli or self._cli
        self.find_worktree_writers = find_worktree_writers or _find_worktree_writers

    @staticmethod
    def _cli(*args):
        if __import__('os').environ.get('HERDR_ENV') != '1':
            raise ValueError('not inside a Herdr pane')
        result = subprocess.run(['herdr', *args], capture_output=True, text=True, timeout=45)
        if result.returncode:
            raw = result.stderr.strip()
            envelope = None
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    envelope = parsed
            except (ValueError, TypeError):
                pass
            raise NativeError('native read Unknown: '+raw, envelope)
        if args[:2] == ('pane', 'read'):
            # pane read 的公开 CLI 输出是文本，不作为运行态身份 JSON 解码。
            return {'result': {'text': result.stdout}}
        if args == ('--version',):
            return result.stdout.strip()
        value = json.loads(result.stdout)
        # schema 是 CLI 的静态 JSON Schema 文档，不使用运行态 result envelope。
        if args == ('api', 'schema', '--json') and isinstance(value.get('schemas'), dict):
            return value
        if not isinstance(value.get('result'), dict):
            raise ValueError('native result schema Unknown')
        return value

    def sample(self, scope):
        pane = self.read_cli('pane','get',scope['pane_id'])['result']['pane']
        keys = ('workspace_id','tab_id','pane_id','terminal_id','cwd')
        if not all(scope.get(k) and pane.get(k)==scope[k] for k in keys):
            raise ValueError('native pane identity/cwd mismatch or Unknown')
        process = self.read_cli('pane','process-info','--pane',scope['pane_id'])['result']['process_info']
        agents = self.read_cli('agent','list')['result']['agents']
        if process.get('pane_id')!=scope['pane_id'] or not isinstance(agents,list):
            raise ValueError('native process/agent schema Unknown')
        return pane,process,agents

    def _sample_source(self, scope):
        keys = ('workspace_id','tab_id','pane_id','terminal_id','cwd')
        if not all(scope.get(k) for k in keys):
            raise ValueError('native pane identity/cwd mismatch or Unknown')
        try:
            pane = self.read_cli('pane','get',scope['pane_id'])['result']['pane']
        except ValueError as error:
            if not _is_pane_not_found(error, 'cli:pane:get'):
                raise
            agents = self.read_cli('agent','list')['result']['agents']
            if not isinstance(agents,list):
                raise ValueError('native process/agent schema Unknown')
            return 'pane_not_found', None, agents
        if not all(pane.get(k)==scope[k] for k in keys):
            raise ValueError('native pane identity/cwd mismatch or Unknown')
        try:
            process = self.read_cli('pane','process-info','--pane',scope['pane_id'])['result']['process_info']
        except ValueError as error:
            if not _is_pane_not_found(error, 'cli:pane:process_info'):
                raise
            agents = self.read_cli('agent','list')['result']['agents']
            if not isinstance(agents,list):
                raise ValueError('native process/agent schema Unknown')
            return 'pane_not_found', None, agents
        agents = self.read_cli('agent','list')['result']['agents']
        if process.get('pane_id')!=scope['pane_id'] or not isinstance(agents,list):
            raise ValueError('native process/agent schema Unknown')
        return 'present', process, agents

    def _allowed_target_pids(self, source_scope, worktree):
        if (self.scope.get('pane_id') and self.scope.get('pane_id') != source_scope.get('pane_id')
                and self.scope.get('cwd') and _path_within(self.scope['cwd'], worktree)):
            _, target_process, target_agents = self.sample(self.scope)
            if not self.available(self.scope, target_process, target_agents):
                raise ValueError('inspect: target pane in original worktree is not an available shell')
            return {target_process['shell_pid']}
        return set()

    @staticmethod
    def available(scope, process, agents):
        foreground = process.get('foreground_processes')
        shell = process.get('shell_pid')
        return bool(shell and foreground and all(p.get('pid')==shell for p in foreground)
                    and not any(a.get('pane_id')==scope['pane_id'] for a in agents))

    def observe(self, source):
        request = source.get('replacement_intent',{}).get('native_request',{})
        scope = request.get('scope') or source.get('herdr',{})
        # 不用当前目标坐标替代原 source 坐标。
        pane_state, process, agents = self._sample_source(scope)
        receipt=source.get('replacement_intent',{}).get('receipt',{})
        writer_pids=receipt.get('writer_pids') or source.get('herdr',{}).get('writer_pids')
        if not writer_pids and not self.failed_start(source):
            raise ValueError('inspect: original writer PID evidence Unknown')
        for pid in writer_pids or []:
            if type(pid) is not int or pid<=0:
                raise ValueError('inspect: invalid original writer PID')
            try:
                os.kill(pid,0)
            except ProcessLookupError:
                continue
            except PermissionError:
                raise ValueError('inspect: original writer PID still exists or was reused')
            raise ValueError('inspect: original writer PID still exists or was reused')
        selected = source['_selected']
        errors = mc.capability_errors(selected['agent'],selected['model'],selected['effort'],self.evidence)
        if errors:
            raise ValueError('inspect: source writer active or capability Unknown')
        if pane_state == 'pane_not_found':
            source_agent = request.get('agent_name') or source.get('herdr',{}).get('agent_name') or source.get('lane_id')
            if any(a.get('pane_id')==scope['pane_id']
                   or a.get('terminal_id')==scope['terminal_id']
                   or (source_agent and a.get('name')==source_agent)
                   for a in agents):
                raise ValueError('inspect: original pane or agent still present in agent list')
            worktree = source.get('worktree') or scope.get('cwd')
            if not worktree:
                raise ValueError('inspect: original worktree path Unknown')
            allowed_pids = self._allowed_target_pids(scope, worktree)
            if self.find_worktree_writers(worktree, allowed_pids):
                raise ValueError('inspect: active writer detected in original worktree')
        elif not self.available(scope,process,agents):
            raise ValueError('inspect: source writer active or capability Unknown')
        return dict(writer='exited',identity='match',capability='verified',gate='allowed')

    @staticmethod
    def failed_start(row):
        intent=row.get('replacement_intent',{})
        receipt=intent.get('receipt',{})
        request=intent.get('native_request')
        if (intent.get('status')!='failed' or not request
                or receipt.get('native_request')!=request or receipt.get('request_id')!=row['lane_id']):
            return False
        raw=receipt.get('start_reply',{})
        return start_result(raw.get('returncode'),raw.get('stdout',''),raw.get('stderr',''),
                            version=receipt.get('version'),request=request,request_id=row['lane_id'])['status']=='failed'

    def verify_target(self, pane_id, claimed):
        if pane_id!=self.scope['pane_id']:
            raise ValueError('target outside authorized scope')
        _, process, agents = self.sample(self.scope)
        if not self.available(self.scope,process,agents):
            raise ValueError('target is not an available shell')
        return dict(pane_id=pane_id,identity='match',shell='available',scope='isolated_lane')

    def reconcile(self, row):
        request = row['replacement_intent']['native_request']
        scope = request.get('scope')
        if not scope or scope!=self.scope:
            return dict(status='unknown',gap='原请求缺少或不匹配 terminal scope')
        _, process, agents = self.sample(scope)
        saved=row['replacement_intent'].get('receipt',{})
        if saved.get('native_request')==request and saved.get('request_id')==row['lane_id']:
            raw=saved.get('start_reply',{})
            reply=start_result(raw.get('returncode'),raw.get('stdout',''),raw.get('stderr',''),
                               version=saved.get('version'),request=request,request_id=row['lane_id'])
            if reply['status']=='failed' and self.available(scope,process,agents):
                return reply
        named = [a for a in agents if a.get('name')==request['agent_name']]
        occupants = [a for a in agents if a.get('pane_id')==scope['pane_id']]
        if (len(named)==len(occupants)==1 and named==occupants
                and named[0].get('agent')==row['agent']
                and named[0].get('terminal_id')==scope['terminal_id']
                and named[0].get('agent_status') in {'idle','done','working'}
                and named[0].get('interactive_ready') is True):
            foreground=process.get('foreground_processes',[])
            writer_pids=[p.get('pid') for p in foreground if p.get('pid')!=process.get('shell_pid')]
            if not writer_pids or not all(isinstance(pid,int) and pid>0 for pid in writer_pids):
                return dict(status='unknown',gap='原生 agent 无独立前台 writer PID')
            return dict(status='completed',receipt=dict(writer_pids=writer_pids,request_id=row['lane_id'],
                native_request=request,agent=named[0],evidence='independent agent list + pane identity',
                executedModel='Unknown',effort='Unknown'))
        return dict(status='unknown',gap='原 name/pane/kind/ready 无唯一读回；缺席不证明未启动，不重发')

    def execute(self, path, lane):
        row,_=lane_registry.read(path,lane)
        # 重放先恢复原坐标，不再要求目标空闲或再次 bind/start。
        if row['replacement_intent']['status']=='launching':
            return lane_registry.recover_launch(path,lane,self.reconcile)
        if row['replacement_intent']['status']!='accepted':
            return row
        def start(argv, claimed):
            version=self.read_cli('--version')
            try:
                result = subprocess.run(argv,capture_output=True,text=True,timeout=45)
                reply = start_result(result.returncode,result.stdout,result.stderr,version=version,
                                     request=claimed['replacement_intent']['native_request'],request_id=lane)
            except subprocess.TimeoutExpired as error:
                def decoded(value):
                    return value.decode(errors='replace') if isinstance(value,bytes) else value or ''
                reply=start_result(None,decoded(error.stdout),decoded(error.stderr),version=version,
                                   request=claimed['replacement_intent']['native_request'],request_id=lane)
            claimed['replacement_intent']['receipt']=reply['receipt']
            try:
                reconciled = self.reconcile(claimed)
            except (ValueError,KeyError,OSError,subprocess.TimeoutExpired) as error:
                return dict(status='unknown',receipt=reply['receipt'],gap=str(error))
            if reconciled['status']=='completed':
                reconciled['receipt']['start_reply']=reply['native_reply']
                return reconciled
            # 原始回执即使 Unknown 也留在唯一 intent，响应丢失只能对账原坐标。
            if reconciled['status']=='failed':
                return reconciled
            return dict(status='unknown',receipt=reply['receipt'],gap=reconciled.get('gap'))
        return execute(path,lane,self.observe,self.scope['pane_id'],self.evidence,
                       self.verify_target,start,native_scope=self.scope)
