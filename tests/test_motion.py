import ast
import asyncio
import builtins
import io
import json
import math
import sys
import time
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from backend.compiler import compile_project
from backend.motion_service import RealExecutionService, SSHSportMotionAdapter, MotionTransportError, MOTION_SCRIPT, STDERR_LIMIT
from backend.app import app
from backend.robot_connection import ConnectionErrorCode
from orin.motion_runner import validate_ir, execute_program, final_stop, main, Signals, State, Rejected
from tests.test_backend import project

@pytest.fixture(autouse=True)
def confirmed_mode_for_existing_motion_tests(monkeypatch):
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_MODE', '100')
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_FIELD', 'mode')


def node(index, op, **args):
    return {'id': str(index), 'op': op, 'args': args, 'body': []}

def test_orin_python38_and_real_limits():
    source=open('orin/motion_runner.py',encoding='utf-8').read()
    ast.parse(source, feature_version=(3,8))
    ir=[node(0,'start'),node(1,'stand'),node(2,'move',DIRECTION='forward',SPEED=.1,SECONDS=.1),node(3,'wait',SECONDS=.1),node(4,'sit')]
    assert validate_ir(ir)==(5,.2)
    with pytest.raises(Rejected): validate_ir([node(0,'start'),node(1,'move',DIRECTION='forward',SPEED=.3,SECONDS=1)])
    with pytest.raises(Rejected): validate_ir([node(0,'start'),node(1,'wait',SECONDS=4)])
    with pytest.raises(Rejected): validate_ir([node(0,'start'),node(1,'python',code='x')])
    with pytest.raises(Rejected): validate_ir([node(0,'start'),{'id':'r','op':'repeat','args':{'TIMES':6},'body':[node(1,'wait',SECONDS=1)]}])

class FakeSport:
    def __init__(self):self.calls=[]
    def StandUp(self):self.calls.append(('StandUp',));return 0
    def StandDown(self):self.calls.append(('StandDown',));return 0
    def Move(self,*args):self.calls.append(('Move',)+args);return 0
    def StopMove(self):self.calls.append(('StopMove',));return 0


def test_orin_executes_order_and_turn_converts_degrees(capsys):
    ir=[node(0,'start'),node(1,'stand'),node(2,'move',DIRECTION='forward',SPEED=.1,SECONDS=.02),
        {'id':'r','op':'repeat','args':{'TIMES':2},'body':[node(3,'turn',DIRECTION='left',SPEED=30,SECONDS=.01)]},
        node(4,'wait',SECONDS=.01),node(5,'sit')]
    steps,_=validate_ir(ir)
    sport=FakeSport();state=State();state.high(SimpleNamespace(mode=100));state.low(SimpleNamespace(bms_state=SimpleNamespace(soc=58)))
    execute_program(ir,sport,state,Signals(),steps)
    methods=[item[0] for item in sport.calls]
    assert methods==['StandUp','Move','StopMove','Move','StopMove','Move','StopMove','StandDown']
    assert sport.calls[3][3]==pytest.approx(math.pi/6)
    events=[json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [e['op'] for e in events if e['kind']=='current']==['start','stand','move','repeat','turn','turn','wait','sit']
    assert events[-1]['done']==steps
    assert any(e.get('phase')=='command_before' and e.get('method')=='StandUp' for e in events)
    assert any(e.get('phase')=='command_after' and e.get('method')=='StandUp' for e in events)

def test_orin_repeats_move_within_block_duration_and_requests_stop():
    ir=[node(0,'start'),node(1,'move',DIRECTION='forward',SPEED=.1,SECONDS=.25)]
    sport=FakeSport();state=State();state.high(SimpleNamespace(mode=100));state.low(SimpleNamespace(bms_state=SimpleNamespace(soc=58)))
    execute_program(ir,sport,state,Signals(),2)
    moves=[item for item in sport.calls if item[0]=='Move']
    assert 2 <= len(moves) <= 4
    assert all(item[1:] == (.1, 0, 0) for item in moves)
    assert sport.calls[-1] == ('StopMove',)

def test_orin_stop_during_repeated_move_stops_sending_commands():
    signals=Signals()
    class StoppingSport(FakeSport):
        def Move(self,*args):
            result=super().Move(*args)
            if sum(item[0]=='Move' for item in self.calls)==2:
                signals.stop.set()
            return result
    sport=StoppingSport();state=State();state.high(SimpleNamespace(mode=100));state.low(SimpleNamespace(bms_state=SimpleNamespace(soc=58)))
    ir=[node(0,'start'),node(1,'move',DIRECTION='forward',SPEED=.1,SECONDS=.5)]
    with pytest.raises(Rejected,match='停止要求'):
        execute_program(ir,sport,state,signals,2)
    assert [item[0] for item in sport.calls] == ['Move','Move','StopMove']

def test_compiled_blocks_reach_orin_interpreter_in_order(capsys):
    move={'type':'go_move','id':'move','fields':{'DIRECTION':'forward','SPEED':.1,'SECONDS':.01}}
    repeat={'type':'go_repeat','id':'repeat','fields':{'TIMES':2},'inputs':{'DO':{'block':move}},
            'next':{'block':{'type':'go_stop','id':'stop'}}}
    stand={'type':'go_stand','id':'stand','next':{'block':repeat}}
    result=compile_project(project(stand))
    steps,_=validate_ir(result['ir'])
    assert steps==result['steps']==6
    state=State();state.high(SimpleNamespace(mode=100));state.low(SimpleNamespace(bms_state=SimpleNamespace(soc=58)))
    sport=FakeSport()
    execute_program(result['ir'],sport,state,Signals(),steps)
    assert [call[0] for call in sport.calls]==['StandUp','Move','StopMove','Move','StopMove','StopMove']
    events=[json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [event['done'] for event in events if event['kind']=='progress'][-1]==steps

def test_sdk_error_and_final_stop_failure_are_reported(capsys):
    class FailingSport(FakeSport):
        def Move(self,*args):self.calls.append(('Move',)+args);return 4201
        def StopMove(self):self.calls.append(('StopMove',));return 4205
    ir=[node(0,'start'),node(1,'move',DIRECTION='forward',SPEED=.1,SECONDS=.01)]
    state=State();state.high(SimpleNamespace(mode=100));state.low(SimpleNamespace(bms_state=SimpleNamespace(soc=58)))
    sport=FailingSport()
    with pytest.raises(Rejected,match='4201'):
        execute_program(ir,sport,state,Signals(),2)
    sent,error=final_stop(sport)
    assert not sent and '4205' in error
    assert [call[0] for call in sport.calls]==['Move','StopMove','StopMove']
    events=[json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [(event['method'],event['code']) for event in events if event['kind']=='sdk']==[('Move',4201),('StopMove',4205),('StopMove',4205)]
    class SDKFailure(Exception):
        code=4300
    class ThrowingSport(FakeSport):
        def StandUp(self):raise SDKFailure('stand failed')
    with pytest.raises(SDKFailure):
        execute_program([node(0,'start'),node(1,'stand')],ThrowingSport(),state,Signals(),2)
    events=[json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert any(event.get('method')=='StandUp' and event.get('code')==4300 for event in events)
    assert any(event.get('phase')=='command_before' and event.get('method')=='StandUp' for event in events)
    assert not any(event.get('phase')=='command_after' and event.get('method')=='StandUp' for event in events)

def test_orin_import_failure_returns_json_result(monkeypatch,capsys):
    request={'kind':'start','ir':[node(0,'start')]}
    fake_input=SimpleNamespace(buffer=io.BytesIO((json.dumps(request)+'\n').encode()))
    monkeypatch.setattr(sys,'stdin',fake_input)
    monkeypatch.setattr(sys,'argv',['motion_runner.py','--interface','eth0'])
    original_import=builtins.__import__
    def no_sdk(name,*args,**kwargs):
        if name.startswith('unitree_sdk2py'):
            raise ImportError('SDK unavailable; password=private-test-value')
        return original_import(name,*args,**kwargs)
    monkeypatch.setattr(builtins,'__import__',no_sdk)
    main()
    events=[json.loads(line) for line in capsys.readouterr().out.splitlines()]
    result=events[-1]
    assert result['kind']=='result' and result['status']=='error'
    assert 'ImportError' in result['message']
    assert 'private-test-value' not in result['message']
    assert any(event.get('phase')=='sdk_init_exception' and event.get('error_type')=='ImportError' for event in events)
    assert result['halt_confirmed'] is False


def test_orin_stops_on_stale_state():
    ir=[node(0,'start'),node(1,'move',DIRECTION='forward',SPEED=.1,SECONDS=.02)]
    state=State();state.high(SimpleNamespace(mode=100));state.low(SimpleNamespace(bms_state=SimpleNamespace(soc=58)))
    state.last_high=time.monotonic()-2
    with pytest.raises(Rejected):execute_program(ir,FakeSport(),state,Signals(),2)
    signals=Signals();signals.last_heartbeat=time.monotonic()-2
    state.high(SimpleNamespace(mode=100))
    with pytest.raises(Rejected):execute_program(ir,FakeSport(),state,signals,2)

class FakeSSHTransport:
    instances=[]
    def __init__(self,host,user,interface):
        self.args=(host,user,interface);self.sent=[];self.events=[{'kind':'current','id':'1','op':'wait'},
            {'kind':'progress','done':2},{'kind':'sdk','method':'StopMove','code':0},
            {'kind':'result','status':'completed','stop_command_sent':True,'halt_confirmed':False}]
        self.instances.append(self)
    async def connect(self):pass
    async def send(self,item):self.sent.append(item)
    async def receive(self):return self.events.pop(0)
    async def close(self):pass


def test_local_result_distinguishes_final_stop_failure(tmp_path):
    class Local:
        host=None;user=None;interface='enp193s0'
        def telemetry(self):return {'connected':True,'age_seconds':.05,'battery':58}
    class StopFailureTransport(FakeSSHTransport):
        def __init__(self,*args):
            super().__init__(*args)
            self.events=[{'kind':'progress','done':2},
                         {'kind':'sdk','method':'StopMove','code':-1},
                         {'kind':'result','status':'error','message':'最終停止要求が失敗しました: code=-1',
                          'program_completed':True,'stop_request_failed':True,
                          'stop_command_sent':False,'halt_confirmed':False}]
    connection=SimpleNamespace(mode='local',local=Local())
    async def scenario():
        service=RealExecutionService(connection,tmp_path/'motion.jsonl',local_adapter_factory=StopFailureTransport)
        await service.start([node(0,'start'),node(1,'sit')],2)
        await service.task
        snapshot=service.snapshot()
        assert snapshot['completed_steps']==2
        assert snapshot['status']=='error'
        assert snapshot['diagnostic']['category']=='final_stop_failed'
        assert snapshot['diagnostic']['exit_code'] is None
        assert not snapshot['stop_command_sent'] and not snapshot['halt_confirmed']
    asyncio.run(scenario())


def test_pc_real_execution_protocol_and_exclusion(tmp_path):
    class SSH:
        host='192.168.123.18';user='unitree';interface='eth0'
        def telemetry(self):return {'connected':True,'age_seconds':.05,'battery':58}
    connection=SimpleNamespace(mode='ssh',ssh=SSH())
    async def scenario():
        service=RealExecutionService(connection,tmp_path/'real.jsonl',FakeSSHTransport)
        ir=[node(0,'start'),node(1,'wait',SECONDS=.1)]
        await service.start(ir,2)
        with pytest.raises(ValueError):await service.start(ir,2)
        await service.task
        assert service.snapshot()['status']=='completed'
        assert service.snapshot()['completed_steps']==2
        assert service.snapshot()['stop_command_sent'] and not service.snapshot()['halt_confirmed']
        transport=FakeSSHTransport.instances[-1]
        assert transport.args==('192.168.123.18','unitree','eth0')
        assert transport.sent[0]=={'kind':'start','ir':ir}
        assert all(item['kind'] in ('start','heartbeat') for item in transport.sent)
        assert json.loads((tmp_path/'real.jsonl').read_text().splitlines()[0])['status']=='completed'
        connection.ssh.telemetry=lambda:{'connected':False,'age_seconds':3,'battery':58}
        with pytest.raises(ValueError):await service.start(ir,2)
    asyncio.run(scenario())


def test_real_api_disabled_by_default(monkeypatch):
    monkeypatch.delenv('GO2_ENABLE_MOTION',raising=False)
    with TestClient(app) as client:
        response=client.post('/api/run-real',json={'project':project(), 'approval_token':'anything'})
        assert response.status_code==403
        assert client.get('/api/real-state').json()['available'] is False

def test_real_api_requires_local_mode_and_extra_enable_flag(monkeypatch):
    monkeypatch.setenv('GO2_ENABLE_MOTION','1')
    monkeypatch.setenv('GO2_MOTION_TOKEN','approval-for-test')
    with TestClient(app) as client:
        payload={'project':project(),'approval_token':'wrong'}
        assert client.post('/api/run-real',json=payload).status_code==403
        payload['approval_token']='approval-for-test'
        assert client.post('/api/run-real',json=payload).status_code==403

def test_motion_ssh_command_is_fixed_and_token_not_in_child_env(monkeypatch):
    monkeypatch.setenv('GO2_MOTION_TOKEN','secret-for-test')
    calls=[]
    async def spawn(*argv,**kwargs):
        calls.append((argv,kwargs))
        return object()
    async def scenario():
        adapter=SSHSportMotionAdapter('192.168.123.18','unitree','eth0',spawn)
        await adapter.connect()
    asyncio.run(scenario())
    argv,kwargs=calls[0]
    assert argv[-5:]==('python3','-u',MOTION_SCRIPT,'--interface','eth0')
    assert 'BatchMode=yes' in argv and 'StrictHostKeyChecking=yes' in argv
    assert 'GO2_MOTION_TOKEN' not in kwargs['env']
    assert kwargs['stderr']==asyncio.subprocess.PIPE

class WaitingTransport(FakeSSHTransport):
    def __init__(self,host,user,interface):
        super().__init__(host,user,interface)
        self.events=[]
    async def receive(self):
        await asyncio.sleep(.01)
        if any(item['kind']=='stop' for item in self.sent):
            return {'kind':'result','status':'stopped','stop_command_sent':True,'halt_confirmed':False}
        return None


def test_real_stop_request_and_communication_loss(tmp_path):
    class SSH:
        host='192.168.123.18';user='unitree';interface='eth0';fresh=True
        def telemetry(self):
            return {'connected':self.fresh,'age_seconds':.05 if self.fresh else 3,'battery':58}
    ssh=SSH();connection=SimpleNamespace(mode='ssh',ssh=ssh)
    async def scenario():
        service=RealExecutionService(connection,tmp_path/'real.jsonl',WaitingTransport)
        ir=[node(0,'start'),node(1,'wait',SECONDS=1)]
        await service.start(ir,2)
        await asyncio.sleep(.03)
        stopped=await service.stop()
        assert stopped['status']=='stopped'
        assert stopped['stop_requested'] and stopped['stop_command_sent']
        assert not stopped['halt_confirmed']
        await service.start(ir,2)
        await asyncio.sleep(.03)
        ssh.fresh=False
        await service.task
        assert service.status=='error'
        assert '状態' in service.error
        assert any(item['kind']=='stop' for item in WaitingTransport.instances[-1].sent)
    asyncio.run(scenario())

def test_stop_during_ssh_connect_never_sends_program(tmp_path):
    class DelayedTransport(FakeSSHTransport):
        latest=None
        def __init__(self,*args):
            super().__init__(*args)
            self.entered=asyncio.Event();self.release=asyncio.Event()
            DelayedTransport.latest=self
        async def connect(self):
            self.entered.set()
            await self.release.wait()
    class SSH:
        host='192.168.123.18';user='unitree';interface='eth0'
        def telemetry(self):return {'connected':True,'age_seconds':.05,'battery':58}
    async def scenario():
        service=RealExecutionService(SimpleNamespace(mode='ssh',ssh=SSH()),tmp_path/'real.jsonl',DelayedTransport)
        service.STOP_WAIT_SECONDS=.01
        await service.start([node(0,'start')],1)
        await asyncio.sleep(0)
        await DelayedTransport.latest.entered.wait()
        pending=await service.stop()
        assert pending['status']=='stopping'
        assert service.active()
        DelayedTransport.latest.release.set()
        await asyncio.wait_for(service.task,1)
        assert service.status=='stopped'
        assert DelayedTransport.latest.sent==[]
    asyncio.run(scenario())

def test_ssh_failure_and_pc_watchdog_are_logged(tmp_path):
    class SSH:
        host='192.168.123.18';user='unitree';interface='eth0'
        def telemetry(self):return {'connected':True,'age_seconds':.05,'battery':58}
    connection=SimpleNamespace(mode='ssh',ssh=SSH())
    class BrokenTransport(FakeSSHTransport):
        async def connect(self):raise ConnectionErrorCode('SSH_FAILED','SSH認証に失敗')
    async def scenario():
        service=RealExecutionService(connection,tmp_path/'real.jsonl',BrokenTransport)
        await service.start([node(0,'start')],1)
        await service.task
        assert service.status=='error' and 'SSH認証' in service.error
        assert not any(item['kind']=='start' for item in BrokenTransport.instances[-1].sent)
        assert json.loads((tmp_path/'real.jsonl').read_text().splitlines()[0])['status']=='error'
        service=RealExecutionService(connection,tmp_path/'timeout.jsonl',WaitingTransport)
        service.RUN_LIMIT_SECONDS=.03
        await service.start([node(0,'start')],1)
        await asyncio.wait_for(service.task,1)
        assert service.status=='error' and '監視時間' in service.error
        assert any(item['kind']=='stop' for item in WaitingTransport.instances[-1].sent)
    asyncio.run(scenario())

def test_motion_json_frames_are_strict():
    class Reader:
        def __init__(self,frames):self.frames=list(frames)
        async def readline(self):return self.frames.pop(0)
    async def scenario():
        adapter=SSHSportMotionAdapter('192.168.123.18','unitree','eth0')
        adapter.process=SimpleNamespace(stdout=Reader([b'{"kind":"progress","done":2}\n',b'not-json\n']))
        assert await adapter.receive()=={'kind':'progress','done':2}
        with pytest.raises(ConnectionErrorCode) as exc:
            await adapter.receive()
        assert exc.value.code=='MOTION_BAD_FRAME'
        assert exc.value.category=='protocol_error'
    asyncio.run(scenario())


def test_dds_transition_frames_are_preserved_in_execution_log(tmp_path):
    class SSH:
        host='192.168.123.18';user='unitree';interface='eth0'
        def telemetry(self):return {'connected':True,'age_seconds':.05,'battery':58}
    class TimelineTransport(FakeSSHTransport):
        def __init__(self,*args):
            super().__init__(*args)
            self.frames=iter([
                {'kind':'state_change','sequence':1,'mode':0,'error_code':1002,
                 'previous_mode':0,'previous_error_code':1001,'received_at':'2026-12-16T00:00:00+00:00',
                 'observed_monotonic':12.5,'body_height':.32},
                {'kind':'mode','phase':'stand_sdk_response_unconfirmed','field':'error_code',
                 'mode':1002,'raw_mode':0,'error_code':1002,'received_at':'2026-12-16T00:00:00+00:00'},
                {'kind':'result','status':'error','message':'歩行モード未確認',
                 'stop_command_sent':False,'halt_confirmed':False}])
        async def receive(self):return next(self.frames)
    async def scenario():
        service=RealExecutionService(SimpleNamespace(mode='ssh',ssh=SSH()),
                                     tmp_path/'real.jsonl',TimelineTransport)
        await service.start([node(0,'start')],1)
        await service.task
        saved=json.loads((tmp_path/'real.jsonl').read_text().splitlines()[-1])
        assert saved['state_timeline'][0]['error_code']==1002
        assert saved['state_timeline'][0]['observed_monotonic']==12.5
        assert saved['mode_switch']['received_at']=='2026-12-16T00:00:00+00:00'
        assert saved['status']=='error' and saved['halt_confirmed'] is False
    asyncio.run(scenario())

@pytest.mark.parametrize('exit_code,stderr,category',[
    (255,b'ssh: connection lost\n','ssh_disconnect'),
    (139,b'Segmentation fault\n','native_process_exit'),
    (1,b'Traceback (most recent call last):\nValueError: bad\n','python_exception'),
    (0,b'','protocol_error'),
])
def test_ssh_exit_is_classified_without_success(exit_code,stderr,category):
    class EmptyStdout:
        async def readline(self):return b''
    class Process:
        stdout=EmptyStdout()
        returncode=exit_code
        async def wait(self):return self.returncode
    async def scenario():
        adapter=SSHSportMotionAdapter('192.168.123.18','unitree','eth0')
        adapter.process=Process();adapter.stderr_tail.extend(stderr)
        with pytest.raises(MotionTransportError) as exc:
            await adapter.receive()
        assert exc.value.category==category
        assert exc.value.exit_code==exit_code
        assert exc.value.stderr_excerpt.strip()==stderr.decode().strip()
    asyncio.run(scenario())

def test_stderr_is_bounded_and_masks_secrets(monkeypatch):
    monkeypatch.setenv('GO2_MOTION_TOKEN','super-secret-code')
    class Reader:
        def __init__(self):self.parts=[b'x'*8000,b'password=hunter2 token=super-secret-code Bearer abc123\n',b'']
        async def read(self,n):return self.parts.pop(0)
    async def scenario():
        adapter=SSHSportMotionAdapter('192.168.123.18','unitree','eth0')
        await adapter._capture_stderr(Reader())
        assert len(adapter.stderr_tail)<=STDERR_LIMIT
        safe=adapter.safe_stderr()
        assert 'hunter2' not in safe and 'super-secret-code' not in safe and 'abc123' not in safe
        assert '[REDACTED]' in safe
        adapter.stderr_tail=bytearray(b'-----BEGIN PRIVATE KEY-----\nsecret material')
        assert 'secret material' not in adapter.safe_stderr()
    asyncio.run(scenario())

def test_failure_diagnostics_are_logged_without_claiming_stop(tmp_path):
    class SSH:
        host='192.168.123.18';user='unitree';interface='eth0'
        def telemetry(self):return {'connected':True,'age_seconds':.05,'battery':58}
    class CrashedTransport(FakeSSHTransport):
        async def receive(self):
            if self.events:
                self.events=[]
                return {'kind':'diagnostic','phase':'command_before','method':'StandUp'}
            raise MotionTransportError('MOTION_NATIVE_EXIT','Orin側プロセスが異常終了','native_process_exit',139,'Segmentation fault')
        async def send(self,item):
            if item['kind']=='stop':raise BrokenPipeError()
            await super().send(item)
    async def scenario():
        service=RealExecutionService(SimpleNamespace(mode='ssh',ssh=SSH()),tmp_path/'real.jsonl',CrashedTransport)
        await service.start([node(0,'start'),node(1,'stand')],2)
        await service.task
        snapshot=service.snapshot()
        assert snapshot['status']=='error' and not snapshot['halt_confirmed']
        assert not snapshot['stop_command_sent']
        assert snapshot['diagnostic']['exit_code']==139
        assert snapshot['diagnostic']['last_event']['method']=='StandUp'
        assert any('停止要求を送信できませんでした' in entry['message'] for entry in snapshot['logs'])
        saved=json.loads((tmp_path/'real.jsonl').read_text().splitlines()[-1])
        assert saved['diagnostic']['category']=='native_process_exit'
    asyncio.run(scenario())

def test_python_exception_stage_survives_final_stop_events(tmp_path):
    class SSH:
        host='192.168.123.18';user='unitree';interface='eth0'
        def telemetry(self):return {'connected':True,'age_seconds':.05,'battery':58}
    class ResultTransport(FakeSSHTransport):
        def __init__(self,*args):
            super().__init__(*args)
            self.frames=iter([
                {'kind':'diagnostic','phase':'command_exception','method':'StandUp','error_type':'RuntimeError'},
                {'kind':'diagnostic','phase':'command_after','method':'StopMove'},
                {'kind':'result','status':'error','message':'RuntimeError','stop_command_sent':True}])
        async def receive(self):return next(self.frames)
    async def scenario():
        service=RealExecutionService(SimpleNamespace(mode='ssh',ssh=SSH()),tmp_path/'real.jsonl',ResultTransport)
        await service.start([node(0,'start'),node(1,'stand')],2)
        await service.task
        snapshot=service.snapshot()
        assert snapshot['diagnostic']['category']=='sdk_command_error'
        assert snapshot['diagnostic']['failure_event']['method']=='StandUp'
        assert snapshot['diagnostic']['last_event']['method']=='StopMove'
        assert snapshot['stop_command_sent'] and not snapshot['halt_confirmed']
    asyncio.run(scenario())

def test_motion_transport_closes_stdin_and_reaps_process():
    class Stdin:
        closed=False
        def is_closing(self):return self.closed
        def close(self):self.closed=True
    class Process:
        def __init__(self):self.stdin=Stdin();self.terminated=False;self.waits=0
        async def wait(self):
            self.waits+=1
            if self.waits==1:raise OSError('process wait failed')
            return 0
        def terminate(self):self.terminated=True
    async def scenario():
        adapter=SSHSportMotionAdapter('192.168.123.18','unitree','eth0')
        process=Process();adapter.process=process
        await adapter.close()
        assert process.stdin.closed and process.terminated and process.waits==2
        assert adapter.process is None
    asyncio.run(scenario())
