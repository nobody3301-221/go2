import ast
import json
import queue
import threading
import time
from unittest.mock import patch
import pytest
from backend.ssh_robot import SSHRobotAdapter, REMOTE_SCRIPT
from backend.robot_connection import ConnectionErrorCode
from backend.connection_service import ConnectionService

class Stream:
    def __init__(self): self.q=queue.Queue()
    def __iter__(self):
        while True:
            item=self.q.get()
            if item is None: return
            yield item
    def send(self,item): self.q.put(json.dumps(item)+'\n')

class FakeProcess:
    def __init__(self): self.stdout=Stream();self.exit_code=None
    def poll(self): return self.exit_code
    def wait(self,timeout=None):
        while self.exit_code is None: time.sleep(.001)
        return self.exit_code
    def terminate(self): self.exit_code=0;self.stdout.q.put(None)
    def kill(self): self.terminate()

def test_ssh_fixed_command_status_and_timeout():
    proc=FakeProcess();calls=[];now=[0.0]
    def spawn(argv,**kwargs): calls.append((argv,kwargs));return proc
    adapter=SSHRobotAdapter(clock=lambda:now[0],popen=spawn)
    with patch.object(adapter,'installed',return_value=True):
        adapter.connect('192.168.123.18','unitree','eth0')
    assert adapter.telemetry()['state']=='connecting'
    assert adapter.telemetry()['error'] is None
    argv,kwargs=calls[0]
    assert argv[-5:]==['python3','-u',REMOTE_SCRIPT,'--interface','eth0']
    assert argv[-7]=='--' and argv[-6]=='unitree@192.168.123.18'
    assert 'BatchMode=yes' in argv and 'StrictHostKeyChecking=yes' in argv
    assert kwargs['stdin'] is not None and 'shell' not in kwargs
    proc.stdout.send({'kind':'go2_status_v1','connected':True,'battery':68,'position':[1.0,2.0], 'motion_mode':2,'body_height':.3,'orientation_rpy':[0,0,0], 'sdk_error_code':0})
    for _ in range(100):
        if adapter.telemetry()['connected']: break
        time.sleep(.005)
    assert adapter.telemetry()['battery']==68
    assert adapter.telemetry()['last_received_at'] is not None
    assert adapter.telemetry()['state']=='receiving'
    now[0]=3.0
    proc.stdout.send({'kind':'go2_status_v1','connected':False,'battery':None})
    for _ in range(100):
        if adapter.last_frame and not adapter.last_frame['connected']:break
        time.sleep(.005)
    assert adapter.telemetry()['error']['code']=='SSH_TIMEOUT'
    assert adapter.telemetry()['state']=='error'
    with pytest.raises(ConnectionErrorCode) as e: adapter.apply('move',{},1)
    assert e.value.code=='MOTION_DISABLED'
    adapter.close()
    assert adapter.telemetry()['state']=='disconnected'
    assert not adapter.reader

def test_first_frame_grace_period_and_sdk_code_are_separate():
    proc=FakeProcess();now=[0.0]
    adapter=SSHRobotAdapter(clock=lambda:now[0],popen=lambda *a,**kw:proc)
    with patch.object(adapter,'installed',return_value=True):adapter.connect('192.168.123.18')
    now[0]=9.9
    assert adapter.telemetry()['state']=='connecting'
    assert adapter.telemetry()['error'] is None
    proc.stdout.send({'kind':'go2_status_v1','connected':False,'battery':None})
    for _ in range(100):
        if adapter.last_frame is not None:break
        time.sleep(.005)
    now[0]=10.1
    assert adapter.telemetry()['error']['code']=='SSH_TIMEOUT'
    proc.stdout.send({'kind':'go2_status_v1','connected':True,'battery':58,'sdk_error_code':100})
    for _ in range(100):
        if adapter.telemetry()['connected']:break
        time.sleep(.005)
    result=adapter.telemetry()
    assert result['state']=='receiving'
    assert result['sdk_error_code']==100
    assert result['error'] is None
    adapter.close()

def test_reconnect_joins_old_reader_and_discards_old_frame():
    processes=[]
    def spawn(*a,**kw):
        proc=FakeProcess();processes.append(proc);return proc
    adapter=SSHRobotAdapter(popen=spawn)
    with patch.object(adapter,'installed',return_value=True):
        adapter.connect('192.168.123.18')
        old_reader=adapter.reader
        processes[0].stdout.send({'kind':'go2_status_v1','connected':True,'battery':21})
        for _ in range(100):
            if adapter.telemetry()['connected']:break
            time.sleep(.005)
        adapter.connect('192.168.123.18')
    assert not old_reader.is_alive()
    assert processes[0].poll() is not None
    assert adapter.telemetry()['battery'] is None
    assert adapter.telemetry()['state']=='connecting'
    processes[1].stdout.send({'kind':'go2_status_v1','connected':True,'battery':58})
    for _ in range(100):
        if adapter.telemetry()['connected']:break
        time.sleep(.005)
    assert adapter.telemetry()['battery']==58
    adapter.close()

def test_ssh_rejects_injection_and_missing_binary():
    calls=[];adapter=SSHRobotAdapter(popen=lambda *a,**kw:calls.append(a))
    with patch.object(adapter,'installed',return_value=True):
        for host in ['-oProxyCommand=evil','bad host','host;id','a..b']:
            with pytest.raises(ConnectionErrorCode):adapter.connect(host)
        with pytest.raises(ConnectionErrorCode):adapter.connect('192.168.123.18','unitree;id')
        with pytest.raises(ConnectionErrorCode):adapter.connect('192.168.123.18','unitree','eth0;id')
    assert calls==[]
    with patch.object(adapter,'installed',return_value=False):
        with pytest.raises(ConnectionErrorCode) as e: adapter.connect('192.168.123.18')
    assert e.value.code=='SSH_MISSING'

def test_ssh_exit_is_error():
    proc=FakeProcess();adapter=SSHRobotAdapter(popen=lambda *a,**kw:proc)
    with patch.object(adapter,'installed',return_value=True):adapter.connect('go2.local')
    proc.terminate();adapter.reader.join(timeout=1)
    assert adapter.telemetry()['error']['code']=='SSH_EXIT'
    assert not adapter.telemetry()['connected']

def test_remote_script_python38_syntax_and_readonly():
    source=open('orin/read_status.py',encoding='utf-8').read()
    ast.parse(source,feature_version=(3,8))
    assert 'ChannelSubscriber' in source and 'rt/sportmodestate' in source
    assert 'ChannelPublisher' not in source and 'SportClient' not in source

def test_connection_service_ssh_mode_blocks_run(tmp_path):
    import asyncio
    from fastapi.testclient import TestClient
    from backend.app import app, connection
    from tests.test_backend import project, wait
    ssh = SSHRobotAdapter(popen=lambda *a, **kw: FakeProcess())
    old = (connection.ssh, connection.enabled, connection.mode, connection.log_path)
    connection.ssh = ssh
    connection.enabled = True
    connection.mode = 'mock'
    connection.log_path = tmp_path / 'events.jsonl'
    try:
        with patch.object(ssh, 'installed', return_value=True):
            with TestClient(app) as client:
                response = client.post('/api/connection/mode', json={'mode':'ssh','host':'192.168.123.18','user':'unitree','interface':'eth0'})
                assert response.status_code == 200
                assert response.json()['mode'] == 'ssh'
                assert client.post('/api/run', json=project(wait(0))).status_code == 403
                disconnected=client.post('/api/connection/disconnect')
                assert disconnected.status_code == 200
                assert disconnected.json()['telemetry']['state'] == 'disconnected'
                assert client.post('/api/run', json=project(wait(0))).status_code == 403
                reconnected=client.post('/api/connection/mode',json={'mode':'ssh','host':'192.168.123.18','user':'unitree','interface':'eth0'})
                assert reconnected.status_code == 200
                assert reconnected.json()['telemetry']['state'] == 'connecting'
                assert client.post('/api/connection/mode', json={'mode':'mock'}).status_code == 200
                assert client.post('/api/run', json=project(wait(0))).status_code == 200
                client.post('/api/stop')
    finally:
        ssh.close()
        connection.ssh, connection.enabled, connection.mode, connection.log_path = old
