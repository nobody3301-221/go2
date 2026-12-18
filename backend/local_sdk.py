"""Isolated local SDK workers. Browser input never selects a program or command."""
import asyncio
import json
import os
import socket
import subprocess
import threading
from pathlib import Path

from .robot_connection import ConnectionErrorCode
from .ssh_robot import SSHRobotAdapter
from .motion_service import SSHSportMotionAdapter, MotionTransportError

ROOT = Path(__file__).resolve().parent.parent
SDK_PYTHON = ROOT / '.venv-sdk' / 'bin' / 'python'
STATUS_SCRIPT = ROOT / 'orin' / 'read_status.py'
MOTION_SCRIPT_LOCAL = ROOT / 'orin' / 'motion_runner.py'
CHECK_SCRIPT = ROOT / 'scripts' / 'check_local_sdk.py'
LOCAL_INTERFACE = 'enp193s0'


def sdk_environment():
    # Only runtime paths are inherited; ROS 2 and approval settings stay out.
    allowed = ('PATH', 'HOME', 'LANG', 'LC_ALL', 'CYCLONEDDS_HOME', 'LD_LIBRARY_PATH',
               'GO2_CONFIRMED_FREE_WALK_MODE', 'GO2_CONFIRMED_FREE_WALK_FIELD',
               'GO2_ADMIN_CONFIRMED_WALK_ERROR_CODE_1002',
               'GO2_ENABLE_GESTURES', 'GO2_CONFIRMED_SIT_ERROR_CODE',
               'GO2_CONFIRMED_RISE_SIT_ERROR_CODE')
    return {key: os.environ[key] for key in allowed if key in os.environ}


async def inspect_local_sdk():
    if not SDK_PYTHON.is_file():
        return {'import_ok': False, 'sdk_version': None, 'dds_version': None,
                'error_type': 'SDK_VENV_MISSING', 'dds_receiving': False}
    try:
        process = await asyncio.create_subprocess_exec(str(SDK_PYTHON), str(CHECK_SCRIPT),
                                                       stdout=asyncio.subprocess.PIPE,
                                                       stderr=subprocess.DEVNULL, cwd=str(ROOT),
                                                       env=sdk_environment())
    except OSError:
        return {'import_ok': False, 'sdk_version': None, 'dds_version': None,
                'error_type': 'SDK_START_FAILED', 'dds_receiving': False}
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(), 5)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        return {'import_ok': False, 'sdk_version': None, 'dds_version': None,
                'error_type': 'SDK_IMPORT_TIMEOUT', 'dds_receiving': False}
    try:
        result = json.loads(stdout[:2048])
        if not isinstance(result, dict) or type(result.get('import_ok')) is not bool:
            raise ValueError()
        result['dds_receiving'] = False
        return result
    except (ValueError, TypeError):
        return {'import_ok': False, 'sdk_version': None, 'dds_version': None,
                'error_type': 'SDK_DIAGNOSTIC_FAILED', 'dds_receiving': False}


class LocalSDKRobotAdapter(SSHRobotAdapter):
    """Read-only status stream in a separate local SDK process."""
    mode = 'local'

    @staticmethod
    def installed():
        return SDK_PYTHON.is_file()

    def connect(self, interface, host=None, user=None):
        if interface != LOCAL_INTERFACE:
            raise ConnectionErrorCode('LOCAL_INTERFACE_REQUIRED',
                                      '学校PC側の有線IF enp193s0 を指定してください')
        try:
            interfaces = {name for _, name in socket.if_nameindex()}
        except OSError as exc:
            raise ConnectionErrorCode('INTERFACE_CHECK_FAILED', '学校PC側の有線IFを確認できません') from exc
        if interface not in interfaces:
            raise ConnectionErrorCode('INTERFACE_NOT_FOUND', '学校PC側の有線IFが見つかりません')
        if not self.installed():
            raise ConnectionErrorCode('LOCAL_SDK_MISSING', '.venv-sdk にSDK環境がありません')
        self.close()
        try:
            process = self.popen([str(SDK_PYTHON), '-u', str(STATUS_SCRIPT),
                                  '--interface', LOCAL_INTERFACE],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, text=True, bufsize=1,
                                 cwd=str(ROOT), env=sdk_environment())
        except OSError as exc:
            raise ConnectionErrorCode('LOCAL_SDK_START_FAILED', 'ローカルSDK状態取得を開始できません') from exc
        with self.lock:
            self.process = process
            self.interface = interface
            self.host = self.user = None
            self.last_frame = self.last_seen = self.last_error = self.last_received_at = None
            self.started_at = self.clock()
            self.disconnected = False
        self.reader = threading.Thread(target=self._read, args=(process,), daemon=True)
        self.reader.start()

    def telemetry(self):
        result = super().telemetry()
        error = result.get('error')
        if error and error['code'].startswith('SSH_'):
            error['code'] = error['code'].replace('SSH_', 'LOCAL_SDK_', 1)
            error['message'] = 'ローカルSDK状態取得プロセスが終了または応答停止しました'
        with self.lock:
            frame = self.last_frame or {}
        result['sdk_version'] = frame.get('sdk_version')
        result['dds_version'] = frame.get('dds_version')
        return result


class LocalSDKMotionAdapter(SSHSportMotionAdapter):
    """Runs the fixed, IR-only motion runner locally; native failures stay isolated."""
    async def connect(self):
        if self.interface != LOCAL_INTERFACE or not SDK_PYTHON.is_file() or not MOTION_SCRIPT_LOCAL.is_file():
            raise MotionTransportError('LOCAL_SDK_UNAVAILABLE', 'ローカルSDK設定が不正です', 'sdk_unavailable')
        self.stderr_tail.clear()
        # -m includes ROOT on sys.path, so the fixed runner can import backend.ir_expr.
        self.process = await self.spawn(str(SDK_PYTHON), '-u', '-m', 'orin.motion_runner',
                                        '--interface', LOCAL_INTERFACE,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, cwd=str(ROOT), env=sdk_environment())
        stderr = getattr(self.process, 'stderr', None)
        if stderr is not None:
            self.stderr_task = asyncio.create_task(self._capture_stderr(stderr))

    async def receive(self, timeout=0.3):
        try:
            return await super().receive(timeout)
        except MotionTransportError as exc:
            labels = {
                'ssh_disconnect': ('LOCAL_SDK_EXIT', 'sdk_process_exit', 'ローカルSDKプロセスが異常終了しました'),
                'native_process_exit': ('LOCAL_NATIVE_EXIT', 'native_process_exit', 'ローカルSDKプロセスがシグナル等で異常終了しました'),
                'python_exception': ('LOCAL_PYTHON_EXIT', 'python_exception', 'ローカルSDKランナーがPython例外で終了しました'),
                'remote_process_exit': ('LOCAL_PROCESS_EXIT', 'sdk_process_exit', 'ローカルSDKランナーが異常終了しました'),
                'protocol_error': ('LOCAL_PROTOCOL_ERROR', 'protocol_error', 'ローカルSDKランナーの応答が不正または不足しています')}
            code, category, message = labels[exc.category]
            raise MotionTransportError(code, message, category,
                                       exc.exit_code, exc.stderr_excerpt) from exc
