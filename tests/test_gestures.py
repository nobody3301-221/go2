"""Fixed high-level gesture tests; every SDK client here is a fake."""
import asyncio
import ast
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.compiler import compile_project, Invalid
from backend.gesture_policy import GESTURE_BUDGET_SECONDS
from backend.local_sdk import sdk_environment
from backend.simulator import Simulator
from backend.app import app, connection
from orin import motion_runner as runner


def block(name, index, next_block=None):
    value = {'type': 'go_' + name, 'id': str(index)}
    if next_block is not None:
        value['next'] = {'block': next_block}
    return value


def project(*names):
    result = None
    for index, name in reversed(list(enumerate(names, 1))):
        result = block(name, index, result)
    return {'version': 1, 'name': 'gesture test',
            'workspace': {'blocks': {'languageVersion': 0,
                                     'blocks': [block('start', 0, result)]}}}


def node(index, op, **args):
    return {'id': str(index), 'op': op, 'args': args, 'body': []}


def state(code=100):
    value = runner.State()
    value.high(SimpleNamespace(mode=0, error_code=code))
    value.low(SimpleNamespace(bms_state=SimpleNamespace(soc=58)))
    return value


class Control:
    def __init__(self, state_value, release=None):
        self.state = state_value
        self.calls = []
        self.release = release

    def FreeWalk(self):
        self.calls.append('FreeWalk')
        self.state.high(SimpleNamespace(mode=0, error_code=100))
        return 0

    def Move(self, *values):
        self.calls.append('Move')
        return 0

    def StopMove(self):
        self.calls.append('StopMove')
        if self.release is not None:
            self.release.set()
        return 0


class Gestures:
    def __init__(self, state_value):
        self.state = state_value
        self.calls = []

    def Sit(self):
        self.calls.append('Sit')
        self.state.high(SimpleNamespace(mode=0, error_code=1007))
        return 0

    def RiseSit(self):
        self.calls.append('RiseSit')
        self.state.high(SimpleNamespace(mode=0, error_code=1002))
        return 0

    def Hello(self):
        self.calls.append('Hello')
        self.state.high(SimpleNamespace(mode=0, error_code=100))
        return 0

    def Heart(self):
        self.calls.append('Heart')
        self.state.high(SimpleNamespace(mode=0, error_code=100))
        return 0


@pytest.fixture(autouse=True)
def gesture_env(monkeypatch):
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_MODE', '100')
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_FIELD', 'error_code')
    monkeypatch.setenv('GO2_CONFIRMED_SIT_ERROR_CODE', '1007')
    monkeypatch.setenv('GO2_CONFIRMED_RISE_SIT_ERROR_CODE', '1002')
    monkeypatch.setenv('GO2_ENABLE_GESTURES', '1')


def test_blockly_ir_python_and_mock_execution():
    compiled = compile_project(project('free_walk', 'sdk_sit', 'rise_sit', 'hello', 'heart'))
    assert [item['op'] for item in compiled['ir']] == ['start', 'free_walk', 'sdk_sit', 'rise_sit', 'hello', 'heart']
    assert compiled['duration'] == sum(GESTURE_BUDGET_SECONDS.values())
    assert 'robot.sdk_sit()' in compiled['code']
    assert 'robot.heart()' in compiled['code']
    ast.parse(compiled['code'])
    async def scenario():
        sim = Simulator()
        sim.start(compiled['ir'], compiled['steps'], compiled['duration'])
        await sim.task
        assert sim.status == 'completed'
        assert sim.completed_steps == compiled['steps']
        assert sim.robot.snapshot()['last_gesture'] == 'heart（モック）'
    asyncio.run(scenario())


def test_existing_sit_block_still_means_stand_down():
    compiled = compile_project(project('sit'))
    assert compiled['ir'][1]['op'] == 'sit'
    assert 'robot.sit()' in compiled['code']


def test_sit_rise_and_walk_are_sequenced_with_mock_sdk(capsys):
    current = state()
    control = Control(current)
    gestures = Gestures(current)
    ir = [node(0, 'start'), node(1, 'sdk_sit'), node(2, 'rise_sit'),
          node(3, 'free_walk'), node(4, 'move', DIRECTION='forward', SPEED=.1, SECONDS=.01)]
    steps, duration = runner.validate_ir(ir)
    assert (steps, duration) == (5, pytest.approx(12.01))
    runner.execute_program(ir, control, current, runner.Signals(), steps, gestures)
    assert gestures.calls == ['Sit', 'RiseSit']
    assert control.calls == ['FreeWalk', 'Move', 'StopMove']
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [event['op'] for event in events if event['kind'] == 'current'] == [
        'start', 'sdk_sit', 'rise_sit', 'free_walk', 'move']


def test_hello_heart_require_fresh_walk_confirmation_between_calls():
    current = state()
    control = Control(current)
    gestures = Gestures(current)
    ir = [node(0, 'start'), node(1, 'hello'), node(2, 'heart')]
    with pytest.raises(runner.Rejected, match='歩行状態を再確認'):
        runner.execute_program(ir, control, current, runner.Signals(), 3, gestures)
    assert gestures.calls == ['Hello']
    ir.insert(2, node(3, 'free_walk'))
    current = state()
    control = Control(current)
    gestures = Gestures(current)
    runner.execute_program(ir, control, current, runner.Signals(), 4, gestures)
    assert gestures.calls == ['Hello', 'Heart']


def test_unconfirmed_or_unapproved_gesture_sends_nothing(monkeypatch):
    current = state()
    control, gestures = Control(current), Gestures(current)
    monkeypatch.delenv('GO2_ENABLE_GESTURES')
    with pytest.raises(runner.Rejected, match='追加許可'):
        runner.execute_program([node(0, 'start'), node(1, 'hello')], control, current, runner.Signals(), 2, gestures)
    assert gestures.calls == []
    monkeypatch.setenv('GO2_ENABLE_GESTURES', '1')
    monkeypatch.delenv('GO2_CONFIRMED_SIT_ERROR_CODE')
    with pytest.raises(runner.Rejected, match='管理者未確認'):
        runner.execute_program([node(0, 'start'), node(1, 'sdk_sit')], control, current, runner.Signals(), 2, gestures)
    assert gestures.calls == []
    monkeypatch.setenv('GO2_CONFIRMED_SIT_ERROR_CODE', '100')
    with pytest.raises(runner.Rejected, match='区別できない'):
        runner.execute_program([node(0, 'start'), node(1, 'sdk_sit')], control, current, runner.Signals(), 2, gestures)
    assert gestures.calls == []


def test_real_api_rejects_new_gesture_without_separate_admin_gate(monkeypatch):
    monkeypatch.setattr(connection, 'mode', 'local')
    monkeypatch.setenv('GO2_ENABLE_MOTION', '1')
    monkeypatch.setenv('GO2_ENABLE_LOCAL_MOTION', '1')
    monkeypatch.setenv('GO2_MOTION_TOKEN', 'test-approval')
    monkeypatch.delenv('GO2_ENABLE_GESTURES')
    response = TestClient(app).post('/api/run-real', json={
        'project': project('hello'), 'approval_token': 'test-approval'})
    assert response.status_code == 403
    assert '追加許可' in response.json()['detail']


def test_sdk_error_and_stale_dds_abort_next_command(monkeypatch):
    current = state()
    control = Control(current)
    gestures = Gestures(current)
    gestures.Hello = lambda: -1
    with pytest.raises(runner.Rejected, match='Hello code=-1'):
        runner.execute_program([node(0, 'start'), node(1, 'hello'), node(2, 'free_walk')],
                               control, current, runner.Signals(), 3, gestures)
    assert control.calls == []
    current = state()
    control = Control(current)
    gestures = Gestures(current)
    gestures.Hello = lambda: 0  # SDK reply without a new DDS sample.
    monkeypatch.setattr(runner, 'STATE_SECONDS', .2)
    with pytest.raises(runner.Rejected, match='状態が古くなりました'):
        runner.execute_program([node(0, 'start'), node(1, 'hello'), node(2, 'free_walk')],
                               control, current, runner.Signals(), 3, gestures)
    assert control.calls == []


def test_stop_request_interrupts_blocking_heart_without_next_command():
    current = state()
    release = threading.Event()
    entered = threading.Event()
    control = Control(current, release)
    gestures = Gestures(current)
    def blocked_heart():
        entered.set()
        release.wait(1)
        return 0
    gestures.Heart = blocked_heart
    signals = runner.Signals()
    def request_stop():
        entered.wait(1)
        signals.stop.set()
    threading.Thread(target=request_stop, daemon=True).start()
    with pytest.raises(runner.Rejected, match='停止要求'):
        runner.execute_program([node(0, 'start'), node(1, 'heart'), node(2, 'free_walk')],
                               control, current, signals, 3, gestures)
    assert control.calls == ['StopMove']


def test_gesture_budget_timeout_requests_stop_and_rejects_following(monkeypatch):
    current = state()
    release = threading.Event()
    control = Control(current, release)
    gestures = Gestures(current)
    gestures.Heart = lambda: (release.wait(1), 0)[1]
    monkeypatch.setitem(GESTURE_BUDGET_SECONDS, 'heart', .08)
    with pytest.raises(runner.Rejected, match='実行時間上限'):
        runner.execute_program([node(0, 'start'), node(1, 'heart'), node(2, 'free_walk')],
                               control, current, runner.Signals(), 3, gestures)
    assert control.calls == ['StopMove']


def test_interrupted_gesture_stop_failure_is_recorded(capsys):
    current = state()
    release = threading.Event()
    entered = threading.Event()
    class FailingStop(Control):
        def StopMove(self):
            super().StopMove()
            return -1
    control = FailingStop(current, release)
    gestures = Gestures(current)
    def blocked_hello():
        entered.set()
        release.wait(1)
        return 0
    gestures.Hello = blocked_hello
    signals = runner.Signals()
    def request_stop():
        entered.wait(1)
        signals.stop.set()
    threading.Thread(target=request_stop, daemon=True).start()
    with pytest.raises(runner.Rejected, match='停止要求'):
        runner.execute_program([node(0, 'start'), node(1, 'hello'), node(2, 'free_walk')],
                               control, current, signals, 3, gestures)
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert any(event['kind'] == 'stop_diagnostic' and event['sdk_code'] == -1
               and event['halt_confirmed'] is False for event in events)
    assert control.calls == ['StopMove']


def test_static_budget_rejects_excessive_gestures_and_bad_fields():
    with pytest.raises(runner.Rejected, match='20秒以内'):
        runner.validate_ir([node(0, 'start'), node(1, 'heart'), node(2, 'heart'), node(3, 'hello')])
    with pytest.raises(runner.Rejected, match='命令入力'):
        runner.validate_ir([node(0, 'start'), node(1, 'hello', code='arbitrary')])
    with pytest.raises(Invalid):
        compile_project({'version':1,'name':'bad','workspace':{'blocks':{
            'blocks':[block('start',0,{'type':'go_hello','id':'1','fields':{'code':'arbitrary'}})]}}})


def test_local_runner_and_policy_keep_python38_syntax():
    for filename in ('orin/motion_runner.py', 'backend/gesture_policy.py'):
        ast.parse(Path(filename).read_text(encoding='utf-8'), feature_version=(3, 8))


def test_local_runner_receives_only_allowlisted_gesture_settings(monkeypatch):
    monkeypatch.setenv('GO2_MOTION_TOKEN', 'secret-token')
    copied = sdk_environment()
    assert copied['GO2_ENABLE_GESTURES'] == '1'
    assert copied['GO2_CONFIRMED_SIT_ERROR_CODE'] == '1007'
    assert 'GO2_MOTION_TOKEN' not in copied

