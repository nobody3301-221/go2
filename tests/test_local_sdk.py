import asyncio
import json
import subprocess
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend import local_sdk
from backend.app import app, connection
from backend.local_sdk import LocalSDKRobotAdapter, LocalSDKMotionAdapter
from backend.motion_service import RealExecutionService, MotionTransportError
from backend.robot_connection import ConnectionErrorCode


def node(index, op, **args):
    return {'id': 'b{}'.format(index), 'op': op, 'args': args, 'body': []}


def test_local_status_uses_fixed_read_only_script_and_interface(monkeypatch, tmp_path):
    python = tmp_path / 'python'
    python.touch()
    monkeypatch.setattr(local_sdk, 'SDK_PYTHON', python)
    monkeypatch.setattr(local_sdk.socket, 'if_nameindex', lambda: [(1, 'enp193s0')])
    calls = []
    class Process:
        stdout = []
        def poll(self): return 0
        def wait(self): return 0
    def popen(argv, **kwargs):
        calls.append((argv, kwargs))
        return Process()
    adapter = LocalSDKRobotAdapter(popen=popen)
    adapter._read = lambda process: None
    with pytest.raises(ConnectionErrorCode):
        adapter.connect('eth0')
    adapter.connect('enp193s0', 'ignored-host', 'ignored-user')
    argv, kwargs = calls[0]
    assert argv == [str(python), '-u', str(local_sdk.STATUS_SCRIPT), '--interface', 'enp193s0']
    assert kwargs['stdin'] == subprocess.DEVNULL
    assert kwargs['env'].get('GO2_MOTION_TOKEN') is None


def test_admin_confirmed_1002_setting_reaches_fixed_runner_without_token(monkeypatch):
    monkeypatch.setenv('GO2_ADMIN_CONFIRMED_WALK_ERROR_CODE_1002','1')
    monkeypatch.setenv('GO2_MOTION_TOKEN','private-token')
    environment=local_sdk.sdk_environment()
    assert environment['GO2_ADMIN_CONFIRMED_WALK_ERROR_CODE_1002']=='1'
    assert 'GO2_MOTION_TOKEN' not in environment


def test_local_interface_check_error_is_reported(monkeypatch):
    def denied(): raise PermissionError('denied')
    monkeypatch.setattr(local_sdk.socket, 'if_nameindex', denied)
    with pytest.raises(ConnectionErrorCode) as error:
        LocalSDKRobotAdapter().connect('enp193s0')
    assert error.value.code == 'INTERFACE_CHECK_FAILED'


def test_local_dds_init_error_is_distinct_from_sdk_import_error():
    for phase, expected in [('dds_init', 'DDS_INIT_FAILED'),
                            ('sdk_import', 'SDK_IMPORT_FAILED')]:
        class Process:
            stdout = [json.dumps({'kind': 'go2_status_error', 'phase': phase,
                                  'error_type': 'RuntimeError'})]
            def poll(self): return 1
            def wait(self): return 1
        adapter = LocalSDKRobotAdapter()
        process = Process()
        adapter.process = process
        adapter._read(process)
        result = adapter.telemetry()
        assert not result['connected'] and result['error']['code'] == expected


def test_local_telemetry_requires_actual_fresh_dds_frame():
    adapter = LocalSDKRobotAdapter()
    assert not adapter.telemetry()['connected']
    class Process:
        def poll(self): return None
    with adapter.lock:
        adapter.process = Process()
        adapter.interface = 'enp193s0'
        adapter.last_frame = {'connected': True, 'battery': 58, 'sdk_version': '1.0.1', 'dds_version': '0.10.2'}
        adapter.last_seen = time.monotonic()
    result = adapter.telemetry()
    assert result['connected'] and result['battery'] == 58
    assert result['sdk_version'] == '1.0.1' and result['dds_version'] == '0.10.2'
    adapter.last_seen -= 3
    assert not adapter.telemetry()['connected']


def test_local_sdk_diagnostic_without_sdk_is_read_only(monkeypatch, tmp_path):
    monkeypatch.setattr(local_sdk, 'SDK_PYTHON', tmp_path/'missing-python')
    with TestClient(app) as client:
        result = client.get('/api/connection/local-diagnostic').json()
    assert result['import_ok'] is False and result['dds_receiving'] is False
    assert result['error_type'] == 'SDK_VENV_MISSING'


def test_local_motion_requires_admin_flags_and_approval(monkeypatch):
    monkeypatch.setattr(connection, 'mode', 'local')
    monkeypatch.setenv('GO2_ENABLE_MOTION', '1')
    monkeypatch.setenv('GO2_MOTION_TOKEN', 'admin-only')
    monkeypatch.delenv('GO2_ENABLE_LOCAL_MOTION', raising=False)
    project = {'version': 1, 'name': 'test', 'workspace': {'blocks': {'languageVersion': 0,
                'blocks': [{'type': 'go_start', 'id': 'start'}]}}}
    payload = {'project': project, 'approval_token': 'admin-only'}
    with TestClient(app) as client:
        assert client.post('/api/run-real', json=payload).status_code == 403
        monkeypatch.setenv('GO2_ENABLE_LOCAL_MOTION', '1')
        payload['approval_token'] = 'wrong'
        assert client.post('/api/run-real', json=payload).status_code == 403
        payload['approval_token'] = 'admin-only'
        # No DDS status was received, so even approved requests are rejected.
        assert client.post('/api/run-real', json=payload).status_code == 409


def test_ssh_motion_api_stays_disabled_even_with_local_flags(monkeypatch):
    monkeypatch.setattr(connection, 'mode', 'ssh')
    monkeypatch.setenv('GO2_ENABLE_MOTION', '1')
    monkeypatch.setenv('GO2_ENABLE_LOCAL_MOTION', '1')
    monkeypatch.setenv('GO2_MOTION_TOKEN', 'admin-only')
    project = {'version': 1, 'name': 'test', 'workspace': {'blocks': {'languageVersion': 0,
                'blocks': [{'type': 'go_start', 'id': 'start'}]}}}
    with TestClient(app) as client:
        assert client.post('/api/run-real', json={'project': project,
                           'approval_token': 'admin-only'}).status_code == 403


def test_local_motion_process_is_fixed_and_isolated(monkeypatch, tmp_path):
    python = tmp_path / 'python'
    python.touch()
    monkeypatch.setattr(local_sdk, 'SDK_PYTHON', python)
    monkeypatch.setenv('GO2_MOTION_TOKEN', 'secret-test-token')
    calls = []
    async def spawn(*argv, **kwargs):
        calls.append((argv, kwargs))
        return SimpleNamespace(stderr=None)
    async def scenario():
        adapter = LocalSDKMotionAdapter(None, None, 'enp193s0', spawn)
        await adapter.connect()
        argv, kwargs = calls[0]
        assert argv == (str(python), '-u', '-m', 'orin.motion_runner', '--interface', 'enp193s0')
        assert kwargs['cwd'] == str(local_sdk.ROOT)
        assert kwargs['stderr'] == subprocess.PIPE
        assert kwargs['env'].get('GO2_MOTION_TOKEN') is None
        with pytest.raises(MotionTransportError):
            await LocalSDKMotionAdapter(None, None, 'eth0', spawn).connect()
    asyncio.run(scenario())


def test_fixed_runner_module_imports_from_project_root_without_sdk_or_dds():
    import sys
    result = subprocess.run([sys.executable, '-m', 'orin.motion_runner', '--help'],
                            cwd=str(local_sdk.ROOT), capture_output=True, text=True, timeout=5)
    assert result.returncode == 0
    assert '--interface' in result.stdout


def test_local_motion_rejects_missing_fixed_runner(monkeypatch, tmp_path):
    python = tmp_path / 'python'
    python.touch()
    monkeypatch.setattr(local_sdk, 'SDK_PYTHON', python)
    monkeypatch.setattr(local_sdk, 'MOTION_SCRIPT_LOCAL', tmp_path / 'missing_runner.py')
    async def scenario():
        adapter = LocalSDKMotionAdapter(None, None, 'enp193s0')
        with pytest.raises(MotionTransportError) as error:
            await adapter.connect()
        assert error.value.code == 'LOCAL_SDK_UNAVAILABLE'
    asyncio.run(scenario())


def test_local_native_exit_is_not_labeled_as_orin_or_success():
    class Stdout:
        async def readline(self): return b''
    class Process:
        stdout = Stdout()
        returncode = 139
        async def wait(self): return 139
    async def scenario():
        adapter = LocalSDKMotionAdapter(None, None, 'enp193s0')
        adapter.process = Process()
        with pytest.raises(MotionTransportError) as error:
            await adapter.receive()
        assert error.value.category == 'native_process_exit'
        assert error.value.code == 'LOCAL_NATIVE_EXIT'
        assert 'ローカルSDK' in str(error.value)
    asyncio.run(scenario())


def test_local_motion_uses_mock_worker_and_rejects_duplicate_or_stale(tmp_path):
    class Telemetry:
        host = user = None
        interface = 'enp193s0'
        fresh = True
        def telemetry(self):
            return {'connected': self.fresh, 'age_seconds': .05 if self.fresh else 3, 'battery': 58}
    source = Telemetry()
    class Worker:
        def __init__(self, *args):
            self.args = args
            self.sent = []
            self.done = False
        async def connect(self): pass
        async def send(self, frame): self.sent.append(frame)
        async def receive(self):
            await asyncio.sleep(.01)
            if not self.done and self.sent and self.sent[-1]['kind'] == 'stop':
                self.done = True
                return {'kind': 'result', 'status': 'stopped', 'stop_command_sent': True}
            return None
        async def close(self): pass
    workers = []
    def worker_factory(*args):
        worker = Worker(*args)
        workers.append(worker)
        return worker
    async def scenario():
        connection = SimpleNamespace(mode='local', local=source)
        service = RealExecutionService(connection, tmp_path/'local.jsonl', local_adapter_factory=worker_factory)
        ir = [node(0, 'start'), node(1, 'wait', SECONDS=.1)]
        await service.start(ir, 2)
        with pytest.raises(ValueError):
            await service.start(ir, 2)
        await asyncio.sleep(.01)
        assert workers[0].args == (None, None, 'enp193s0')
        assert workers[0].sent[0] == {'kind': 'start', 'ir': ir}
        stopped = await service.stop()
        assert stopped['status'] == 'stopped' and not stopped['halt_confirmed']
        source.fresh = False
        with pytest.raises(ValueError):
            await service.start(ir, 2)
        assert json.loads((tmp_path/'local.jsonl').read_text().splitlines()[-1])['status'] == 'stopped'
    asyncio.run(scenario())
