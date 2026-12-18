import asyncio
import json
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient
from backend.robot_connection import UnitreeRobotAdapter, MockRobotAdapter, ConnectionErrorCode
from backend.connection_service import ConnectionService
from backend.app import app, connection
from backend.compiler import compile_project
from tests.test_backend import project, wait

class FakeSubscriber:
    instances=[]
    def __init__(self,topic,message_type):
        self.topic=topic;self.message_type=message_type;self.callback=None
        self.instances.append(self)
    def Init(self,callback,depth): self.callback=callback

class FakeSDK:
    def __init__(self): self.calls=[]
    def factory(self,domain,interface): self.calls.append((domain,interface))
    def load(self): return self.factory,FakeSubscriber,object,object

def fake_real(clock=lambda:0):
    sdk=FakeSDK();real=UnitreeRobotAdapter(clock=clock,sdk_loader=sdk.load)
    return real,sdk

def test_readonly_sdk_status_and_timeout():
    now=[0.0];real,sdk=fake_real(lambda:now[0]);FakeSubscriber.instances.clear()
    with patch('backend.robot_connection.socket.if_nameindex',return_value=[(1,'lo'),(2,'enp2s0')]):
        real.connect('enp2s0')
    assert sdk.calls==[(0,'enp2s0')]
    assert [s.topic for s in FakeSubscriber.instances]==['rt/sportmodestate','rt/lf/lowstate']
    assert not real.telemetry()['connected']
    assert real.telemetry()['error'] is None
    FakeSubscriber.instances[0].callback(SimpleNamespace(position=[1.2,-0.4,0],mode=3,yaw_speed=0.2,body_height=0.3,imu_state=SimpleNamespace(rpy=[0.1,0.2,0.3]),error_code=0))
    FakeSubscriber.instances[1].callback(SimpleNamespace(bms_state=SimpleNamespace(soc=72)))
    status=real.telemetry();assert status['connected'] and status['battery']==72
    assert status['position']==[1.2,-0.4] and status['motion_mode']==3
    assert status['body_height']==0.3 and status['orientation_rpy']==[0.1,0.2,0.3]
    FakeSubscriber.instances[0].callback(SimpleNamespace(position=[1.2,-0.4,0],mode=3,yaw_speed=0,body_height=.3,imu_state=SimpleNamespace(rpy=[0,0,0]),error_code=17))
    assert real.telemetry()['sdk_error_code']==17
    assert real.telemetry()['error'] is None
    now[0]=2.1;status=real.telemetry();assert not status['connected'] and status['battery'] is None
    assert status['error']['code']=='TELEMETRY_TIMEOUT'
    with pytest.raises(ConnectionErrorCode) as error: real.apply('stop',{})
    assert error.value.code=='MOTION_DISABLED'
    assert sdk.calls==[(0,'enp2s0')]

def test_connection_failures_and_logging(tmp_path):
    real,sdk=fake_real(); service=ConnectionService(tmp_path/'events.jsonl',real=real,enabled=False)
    with pytest.raises(ConnectionErrorCode) as error: asyncio.run(service.select('unitree','enp2s0'))
    assert error.value.code=='READONLY_DISABLED' and not sdk.calls
    service.enabled=True
    with pytest.raises(ConnectionErrorCode) as error: asyncio.run(service.select('unitree','bad name'))
    assert error.value.code=='INVALID_INTERFACE'
    with patch('backend.robot_connection.socket.if_nameindex',return_value=[(1,'lo')]):
        with pytest.raises(ConnectionErrorCode) as error: asyncio.run(service.select('unitree','enp2s0'))
    assert error.value.code=='INTERFACE_NOT_FOUND'
    with patch('backend.robot_connection.socket.if_nameindex',return_value=[(1,'lo'),(2,'enp2s0')]):
        asyncio.run(service.select('unitree','enp2s0'))
    assert service.status()['mode']=='unitree'
    asyncio.run(service.select('mock'))
    asyncio.run(service.select('unitree','enp2s0'))
    assert sdk.calls==[(0,'enp2s0')]
    records=[json.loads(line) for line in (tmp_path/'events.jsonl').read_text().splitlines()]
    assert any(row['event']=='mode_unitree_readonly' for row in records)
    assert not any(row['code']=='TELEMETRY_TIMEOUT' for row in records)
    service.request_stop();assert service.stop_requested

def test_mock_all_operations_and_battery():
    robot=MockRobotAdapter(); assert robot.telemetry()['battery']==85
    for op,args in [('stand',{}),('move',{'DIRECTION':'forward','SPEED':.2}),('move',{'DIRECTION':'backward','SPEED':.2}),('move',{'DIRECTION':'left','SPEED':.2}),('move',{'DIRECTION':'right','SPEED':.2}),('turn',{'DIRECTION':'left','SPEED':45}),('turn',{'DIRECTION':'right','SPEED':45}),('stop',{}),('sit',{})]:
        robot.apply(op,args,1)
    assert robot.snapshot()['posture']=='伏せ'
    assert not robot.snapshot()['moving']
    assert robot.telemetry()['connected']

def test_api_real_mode_blocks_motion_and_stop_request(tmp_path):
    old_real,old_enabled,old_mode,old_path=connection.real,connection.enabled,connection.mode,connection.log_path
    real,sdk=fake_real();connection.real=real;connection.enabled=True;connection.mode='mock';connection.log_path=tmp_path/'events.jsonl';connection.stop_requested=False
    try:
        with patch('backend.robot_connection.socket.if_nameindex',return_value=[(1,'lo'),(2,'enp2s0')]):
            with TestClient(app) as client:
                assert client.get('/api/connection').json()['mode']=='mock'
                assert client.post('/api/connection/mode',json={'mode':'unitree','interface':'enp2s0'}).status_code==200
                assert client.post('/api/run',json=project(wait(0))).status_code==403
                assert client.post('/api/connection/stop-request').json()['stop_requested']
                assert client.post('/api/connection/mode',json={'mode':'mock'}).status_code==200
                assert client.post('/api/run',json=project(wait(0))).status_code==409
                assert client.post('/api/reset').status_code==200
                assert client.post('/api/run',json=project(wait(0))).status_code==200
                assert client.post('/api/stop').status_code==200
    finally:
        connection.real,connection.enabled,connection.mode,connection.log_path=old_real,old_enabled,old_mode,old_path
        connection.stop_requested=False

def test_sdk_initialization_failure_is_nonretryable():
    real,sdk=fake_real()
    def broken(domain,interface): raise RuntimeError('DDS init code 123')
    sdk.factory=broken
    with patch('backend.robot_connection.socket.if_nameindex',return_value=[(1,'lo'),(2,'enp2s0')]):
        with pytest.raises(ConnectionErrorCode) as error: real.connect('enp2s0')
        assert error.value.code=='SDK_INIT_FAILED'
        assert 'DDS init code 123' in real.last_error['message']
        with pytest.raises(ConnectionErrorCode) as retry: real.connect('enp2s0')
        assert retry.value.code=='ALREADY_INITIALIZED'

def test_simulator_deadline_and_stop_request(monkeypatch):
    from backend.simulator import Simulator
    original=asyncio.wait_for
    async def timeout(awaitable,limit):
        assert limit==130
        return await original(awaitable,0.01)
    monkeypatch.setattr(asyncio,'wait_for',timeout)
    async def scenario():
        sim=Simulator()
        sim.start(compile_project(project(wait(10)))['ir'])
        await sim.task
        assert sim.status=='error'
        assert not sim.robot.snapshot()['moving']
        assert sim.current is None
    asyncio.run(scenario())

def test_simulator_every_block_kind():
    from backend.simulator import Simulator
    def node(index, op, **args):
        return {'id': str(index), 'op': op, 'args': args, 'body': []}
    commands=[node(0,'start'),node(1,'stand'),
              node(2,'move',DIRECTION='forward',SPEED=.2,SECONDS=0),
              node(3,'move',DIRECTION='backward',SPEED=.2,SECONDS=0),
              node(4,'move',DIRECTION='left',SPEED=.2,SECONDS=0),
              node(5,'move',DIRECTION='right',SPEED=.2,SECONDS=0),
              node(6,'turn',DIRECTION='left',SPEED=45,SECONDS=0),
              node(7,'turn',DIRECTION='right',SPEED=45,SECONDS=0),
              node(8,'wait',SECONDS=0),node(9,'battery'),node(10,'stop'),node(11,'sit')]
    repeat=node(12,'repeat',TIMES=2);repeat['body']=[node(13,'wait',SECONDS=0)]
    commands.append(repeat)
    async def scenario():
        sim=Simulator();sim.start(commands);await sim.task
        assert sim.status=='completed'
        assert sim.robot.snapshot()['posture']=='伏せ'
        assert any('バッテリー: 85%' in item['message'] for item in sim.logs)
        assert [item['message'] for item in sim.logs].count('wait')==3
    asyncio.run(scenario())
