"""Mode confirmation tests use fake SDK clients; no hardware or DDS is opened."""
import json
from types import SimpleNamespace
import pytest

from orin import motion_runner as runner


def node(index, op, **args):
    return {'id': str(index), 'op': op, 'args': args, 'body': []}


def ready_state(mode):
    state=runner.State()
    state.high(SimpleNamespace(mode=mode))
    state.low(SimpleNamespace(bms_state=SimpleNamespace(soc=58)))
    return state


class Sport:
    def __init__(self, state, response=0, update=True):
        self.state=state;self.response=response;self.update=update;self.calls=[]
    def FreeWalk(self):
        self.calls.append('FreeWalk')
        if self.update:self.state.high(SimpleNamespace(mode=100))
        return self.response
    def Move(self, *args):self.calls.append('Move');return 0
    def StopMove(self):self.calls.append('StopMove');return 0


def test_free_walk_confirms_new_dds_sample_before_move(monkeypatch,capsys):
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_MODE','100')
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_FIELD','mode')
    state=ready_state(1001);sport=Sport(state)
    ir=[node(0,'start'),node(1,'free_walk'),node(2,'move',DIRECTION='forward',SPEED=.1,SECONDS=.01)]
    steps,_=runner.validate_ir(ir)
    runner.execute_program(ir,sport,state,runner.Signals(),steps)
    assert sport.calls==['FreeWalk','Move','StopMove']
    events=[json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert any(event['kind']=='mode' and event['phase']=='confirmed' and event['mode']==100 for event in events)


def test_free_walk_failure_timeout_and_unconfirmed_mode_reject_move(monkeypatch,capsys):
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_MODE','100')
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_FIELD','mode')
    state=ready_state(1001);sport=Sport(state,response=4201)
    with pytest.raises(runner.Rejected):runner.execute_program([node(0,'start'),node(1,'free_walk')],sport,state,runner.Signals(),2)
    assert sport.calls==['FreeWalk']
    monkeypatch.setattr(runner,'MODE_WAIT_SECONDS',.08)
    state=ready_state(1001);sport=Sport(state,update=False)
    with pytest.raises(runner.Rejected,match='DDSで確認できません'):
        runner.execute_program([node(0,'start'),node(1,'free_walk'),node(2,'move',DIRECTION='forward',SPEED=.1,SECONDS=.01)],sport,state,runner.Signals(),3)
    assert sport.calls==['FreeWalk']
    state=ready_state(1001);sport=Sport(state)
    with pytest.raises(runner.Rejected,match='移動を拒否'):
        runner.execute_program([node(0,'start'),node(1,'move',DIRECTION='forward',SPEED=.1,SECONDS=.01)],sport,state,runner.Signals(),2)
    assert sport.calls==[]
    monkeypatch.delenv('GO2_CONFIRMED_FREE_WALK_MODE')
    state=ready_state(1001);sport=Sport(state)
    with pytest.raises(runner.Rejected,match='未設定'):
        runner.execute_program([node(0,'start'),node(1,'free_walk')],sport,state,runner.Signals(),2)
    assert sport.calls==[]


def test_stop_diagnostic_keeps_nonzero_response_unconfirmed(monkeypatch,capsys):
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_FIELD','mode')
    state=ready_state(1001)
    class RejectStop(Sport):
        def StopMove(self):self.calls.append('StopMove');return -1
    sent,error=runner.final_stop(RejectStop(state),state,'program_end')
    assert not sent and 'code=-1' in error
    events=[json.loads(line) for line in capsys.readouterr().out.splitlines()]
    after=[event for event in events if event['kind']=='stop_diagnostic' and event['phase']=='after'][0]
    assert after['reason']=='program_end' and after['mode']==1001
    assert after['sdk_code']==-1 and after['halt_confirmed'] is False


def test_school_observation_uses_error_code_not_mode(monkeypatch,capsys):
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_MODE','100')
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_FIELD','error_code')
    state=runner.State()
    state.high(SimpleNamespace(mode=0,error_code=1001))
    state.low(SimpleNamespace(bms_state=SimpleNamespace(soc=58)))
    class SchoolSport(Sport):
        def FreeWalk(self):
            self.calls.append('FreeWalk')
            self.state.high(SimpleNamespace(mode=0,error_code=100))
            return 0
    sport=SchoolSport(state)
    runner.execute_program([node(0,'start'),node(1,'free_walk'),node(2,'move',DIRECTION='forward',SPEED=.1,SECONDS=.01)],sport,state,runner.Signals(),3)
    assert sport.calls==['FreeWalk','Move','StopMove']
    events=[json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert any(e['kind']=='mode' and e['phase']=='confirmed' and e['raw_mode']==0 and e['error_code']==100 for e in events)


def test_dds_timeline_distinguishes_stand_response_from_walk_confirmation(monkeypatch,capsys):
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_MODE','100')
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_FIELD','error_code')
    state=runner.State()
    state.high(SimpleNamespace(mode=0,error_code=1001,body_height=.1))
    state.low(SimpleNamespace(bms_state=SimpleNamespace(soc=58)))
    class TransitionSport(Sport):
        def StandUp(self):
            self.calls.append('StandUp')
            self.state.high(SimpleNamespace(mode=0,error_code=1002,body_height=.32))
            return 0
        def FreeWalk(self):
            self.calls.append('FreeWalk')
            self.state.high(SimpleNamespace(mode=0,error_code=100,body_height=.32))
            return 0
    sport=TransitionSport(state)
    runner.execute_program([node(0,'start'),node(1,'stand'),node(2,'free_walk'),
                            node(3,'move',DIRECTION='forward',SPEED=.1,SECONDS=.01)],
                           sport,state,runner.Signals(),4)
    events=[json.loads(line) for line in capsys.readouterr().out.splitlines()]
    changes=[e for e in events if e['kind']=='state_change']
    assert [e['error_code'] for e in changes]==[1001,1002,100]
    assert [e['sequence'] for e in changes]==sorted(e['sequence'] for e in changes)
    assert all(e['received_at'] and e['observed_monotonic'] for e in changes)
    stand=[e for e in events if e['kind']=='mode' and e['phase']=='stand_sdk_response_unconfirmed']
    assert stand and stand[0]['error_code']==1002
    assert any(e['kind']=='mode' and e['phase']=='confirmed' and e['error_code']==100 for e in events)
    assert sport.calls==['StandUp','FreeWalk','Move','StopMove']


def test_stand_and_free_walk_zero_codes_do_not_prove_posture_or_allow_move(monkeypatch,capsys):
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_MODE','100')
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_FIELD','error_code')
    monkeypatch.setattr(runner,'MODE_WAIT_SECONDS',.05)
    state=runner.State()
    state.high(SimpleNamespace(mode=0,error_code=1001))
    state.low(SimpleNamespace(bms_state=SimpleNamespace(soc=58)))
    class StuckSport(Sport):
        def StandUp(self):
            self.calls.append('StandUp')
            self.state.high(SimpleNamespace(mode=0,error_code=1002))
            return 0
        def FreeWalk(self):
            self.calls.append('FreeWalk')
            self.state.high(SimpleNamespace(mode=0,error_code=1002))
            return 0
    sport=StuckSport(state)
    with pytest.raises(runner.Rejected,match='DDSで確認できません'):
        runner.execute_program([node(0,'start'),node(1,'stand'),node(2,'free_walk'),
                                node(3,'move',DIRECTION='forward',SPEED=.1,SECONDS=.1)],
                               sport,state,runner.Signals(),4)
    assert sport.calls==['StandUp','FreeWalk']
    events=[json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert any(e['kind']=='mode' and e['phase']=='mismatch' and e['error_code']==1002 for e in events)
    assert not any(e['kind']=='mode' and e['phase']=='confirmed' for e in events)


def test_configured_1002_rejects_fresh_100_after_free_walk(monkeypatch,capsys):
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_MODE','1002')
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_FIELD','error_code')
    monkeypatch.setenv('GO2_ADMIN_CONFIRMED_WALK_ERROR_CODE_1002','1')
    monkeypatch.setattr(runner,'MODE_WAIT_SECONDS',.05)
    state=runner.State()
    state.high(SimpleNamespace(mode=0,error_code=1001))
    state.low(SimpleNamespace(bms_state=SimpleNamespace(soc=58)))
    class SchoolSport(Sport):
        def FreeWalk(self):
            self.calls.append('FreeWalk')
            self.state.high(SimpleNamespace(mode=0,error_code=100))
            return 0
    sport=SchoolSport(state)
    with pytest.raises(runner.Rejected,match='設定値=1002、DDS受信値=100'):
        runner.execute_program([node(0,'start'),node(1,'free_walk'),
                                node(2,'move',DIRECTION='forward',SPEED=.1,SECONDS=.1)],
                               sport,state,runner.Signals(),3)
    assert sport.calls==['FreeWalk']
    events=[json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert any(e['kind']=='mode' and e['phase']=='mismatch' and e['error_code']==100
               and e['expected']==1002 for e in events)


def test_move_mode_change_aborts_and_requests_stop(monkeypatch,capsys):
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_MODE','100')
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_FIELD','error_code')
    state=runner.State()
    state.high(SimpleNamespace(mode=0,error_code=100))
    state.low(SimpleNamespace(bms_state=SimpleNamespace(soc=58)))
    class ChangingSport(Sport):
        def Move(self,*args):
            self.calls.append('Move')
            self.state.high(SimpleNamespace(mode=0,error_code=1002))
            return 0
    sport=ChangingSport(state)
    with pytest.raises(runner.Rejected,match='動作中'):
        runner.execute_program([node(0,'start'),node(1,'move',DIRECTION='forward',SPEED=.1,SECONDS=.2)],
                               sport,state,runner.Signals(),2)
    assert sport.calls==['Move','StopMove']
    events=[json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert any(e['kind']=='mode' and e['phase']=='move_mode_lost' for e in events)
    assert any(e['kind']=='state_change' and e['previous_error_code']==100 and e['error_code']==1002 for e in events)
    assert any(e['kind']=='stop_diagnostic' and e['reason']=='movement_end' for e in events)


def test_move_dds_dropout_aborts_and_requests_stop(monkeypatch):
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_MODE','100')
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_FIELD','error_code')
    monkeypatch.setattr(runner,'STATE_SECONDS',.02)
    state=runner.State()
    state.high(SimpleNamespace(mode=0,error_code=100))
    state.low(SimpleNamespace(bms_state=SimpleNamespace(soc=58)))
    sport=Sport(state)
    with pytest.raises(runner.Rejected,match='状態が古くなりました'):
        runner.execute_program([node(0,'start'),node(1,'move',DIRECTION='forward',SPEED=.1,SECONDS=.2)],
                               sport,state,runner.Signals(),2)
    assert sport.calls.count('Move')>=1 and sport.calls[-1]=='StopMove'


def test_unconfirmed_1002_cannot_be_configured_as_walk(monkeypatch):
    from backend.walk_mode import confirmed_walk_mode as backend_walk_mode
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_MODE','1002')
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_FIELD','error_code')
    monkeypatch.delenv('GO2_ADMIN_CONFIRMED_WALK_ERROR_CODE_1002',raising=False)
    assert runner.confirmed_walk_mode() is None
    assert backend_walk_mode() is None


def test_admin_confirmed_1002_can_be_selected_but_sdk_reply_does_not_prove_motion(monkeypatch,capsys):
    from backend.walk_mode import confirmed_walk_mode as backend_walk_mode
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_MODE','1002')
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_FIELD','error_code')
    monkeypatch.setenv('GO2_ADMIN_CONFIRMED_WALK_ERROR_CODE_1002','1')
    assert runner.confirmed_walk_mode()==1002
    assert backend_walk_mode()==1002
    state=runner.State()
    state.high(SimpleNamespace(mode=0,error_code=1002))
    state.low(SimpleNamespace(bms_state=SimpleNamespace(soc=58)))
    sport=Sport(state)
    runner.execute_program([node(0,'start'),node(1,'move',DIRECTION='forward',SPEED=.1,SECONDS=.01)],
                           sport,state,runner.Signals(),2)
    assert sport.calls==['Move','StopMove']
    events=[json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert any(e['kind']=='mode' and e['phase']=='move_before' and e['error_code']==1002 for e in events)
    assert any(e['kind']=='stop_diagnostic' and e['halt_confirmed'] is False for e in events)
