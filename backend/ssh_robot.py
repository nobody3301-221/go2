"""Fixed read-only SSH transport. Never accepts a remote command from the API."""
import json
from pathlib import Path
from datetime import datetime, timezone
import re
import shutil
import subprocess
import threading
import time
from .robot_connection import ConnectionErrorCode

HOST = re.compile(r'^(?=.{1,253}$)[A-Za-z0-9][A-Za-z0-9.:-]*$')
NAME = re.compile(r'^[a-z_][a-z0-9_-]{0,31}$')
IFACE = re.compile(r'^[A-Za-z0-9_.:-]{1,32}$')
REMOTE_SCRIPT = '/home/unitree/read_status.py'

class SSHRobotAdapter:
    mode = 'ssh'
    FIRST_FRAME_TIMEOUT = 10
    FRAME_TIMEOUT = 2
    def __init__(self, clock=time.monotonic, popen=subprocess.Popen):
        self.clock, self.popen = clock, popen
        self.process = None
        self.host = self.user = self.interface = None
        self.last_frame = None
        self.last_seen = None
        self.last_error = None
        self.started_at = None
        self.last_received_at = None
        self.disconnected = False
        self.lock = threading.Lock()
        self.reader = None

    @staticmethod
    def installed():
        return shutil.which('ssh') is not None

    def connect(self, host, user='unitree', interface='eth0'):
        if not self.installed():
            raise ConnectionErrorCode('SSH_MISSING', 'OpenSSHクライアントが必要です')
        if not isinstance(host, str) or not HOST.fullmatch(host) or host.startswith('-') or '..' in host:
            raise ConnectionErrorCode('INVALID_HOST', '接続先ホスト名またはIPが不正です')
        if not isinstance(user, str) or not NAME.fullmatch(user):
            raise ConnectionErrorCode('INVALID_USER', 'SSHユーザー名が不正です')
        if not isinstance(interface, str) or not IFACE.fullmatch(interface):
            raise ConnectionErrorCode('INVALID_INTERFACE', 'Orin側のIF名が不正です')
        self.close()
        # No shell=True, password, host-key bypass, user-supplied remote command, or motion API.
        control_path = str(Path.home() / '.ssh' / 'go2-studio-%C')
        command = ['ssh', '-T', '-S', control_path, '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
                   '-o', 'ConnectTimeout=5', '-o', 'ServerAliveInterval=2', '-o', 'ServerAliveCountMax=1',
                   '--', '{}@{}'.format(user, host), 'python3', '-u', REMOTE_SCRIPT, '--interface', interface]
        try:
            process = self.popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, text=True, bufsize=1)
        except OSError as exc:
            raise ConnectionErrorCode('SSH_START_FAILED', 'SSHを開始できません') from exc
        with self.lock:
            self.process = process
            self.host, self.user, self.interface = host, user, interface
            self.last_frame = self.last_seen = self.last_error = self.last_received_at = None
            self.started_at = self.clock()
            self.disconnected = False
        self.reader = threading.Thread(target=self._read, args=(process,), daemon=True)
        self.reader.start()

    def _read(self, process):
        try:
            for line in process.stdout:
                if len(line) > 8192:
                    continue
                try:
                    data = json.loads(line)
                    if isinstance(data, dict) and data.get('kind') == 'go2_status_error':
                        code = 'DDS_INIT_FAILED' if data.get('phase') == 'dds_init' else 'SDK_IMPORT_FAILED'
                        with self.lock:
                            if self.process is process:
                                self.last_error = {'code': code, 'message': '{} ({})'.format(
                                    'DDS初期化に失敗しました' if code == 'DDS_INIT_FAILED' else 'SDKの読み込みに失敗しました',
                                    str(data.get('error_type', '不明'))[:60])}
                        continue
                    if data.get('kind') != 'go2_status_v1' or type(data.get('connected')) is not bool:
                        continue
                    with self.lock:
                        if self.process is process:
                            self.last_frame = data
                            if data['connected']:
                                self.last_seen = self.clock()
                                self.last_received_at = datetime.now(timezone.utc).isoformat()
                except (ValueError, AttributeError):
                    continue
            code = process.wait()
            # stderr is SSH diagnostic text; never log credentials or the raw stream.
            with self.lock:
                if self.process is process and not self.last_error:
                    self.last_error = {'code': 'SSH_EXIT', 'message': 'SSH接続が終了しました (code {})。認証・ホスト鍵・制御ソケットを確認してください'.format(code)}
        except Exception:
            with self.lock:
                if self.process is process:
                    self.last_error = {'code': 'SSH_STREAM_ERROR', 'message': 'SSH状態受信でエラーが発生しました'}

    def telemetry(self):
        with self.lock:
            frame, seen, error = self.last_frame, self.last_seen, self.last_error
            process, started, received_at, disconnected = self.process, self.started_at, self.last_received_at, self.disconnected
        age = None if seen is None else max(0, self.clock() - seen)
        alive = bool(process and process.poll() is None)
        connected = bool(frame and frame.get('connected') and age is not None and age <= self.FRAME_TIMEOUT and alive and not error)
        if process and not alive and not error:
            error = {'code': 'SSH_EXIT', 'message': 'SSH接続が終了しました'}
        if process and alive and not error and seen is None and started is not None and self.clock() - started > self.FIRST_FRAME_TIMEOUT:
            error = {'code': 'SSH_TIMEOUT', 'message': '最初の状態データが届きません'}
        if process and alive and not error and seen is not None and age > self.FRAME_TIMEOUT:
            error = {'code': 'SSH_TIMEOUT', 'message': '実機の状態データが2秒以上届いていません'}
        if error:
            state = 'error'
        elif connected:
            state = 'receiving'
        elif process:
            state = 'connecting'
        else:
            state = 'disconnected' if disconnected else 'idle'
        frame = frame or {}
        return {'connected': connected, 'state': state, 'last_received_at': received_at,
                'battery': frame.get('battery') if connected else None,
                'posture': frame.get('posture', '未判定') if connected else '未判定',
                'position': frame.get('position') if connected else None,
                'motion_mode': frame.get('motion_mode') if connected else None,
                'body_height': frame.get('body_height') if connected else None,
                'orientation_rpy': frame.get('orientation_rpy') if connected else None,
                'sdk_error_code': frame.get('sdk_error_code') if connected else None,
                'age_seconds': round(age, 2) if age is not None else None, 'error': error}

    def snapshot(self):
        return self.telemetry()

    def apply(self, op, args, dt=0):
        raise ConnectionErrorCode('MOTION_DISABLED', 'SSH経由の動作命令は無効です')

    def close(self):
        with self.lock:
            process, reader = self.process, self.reader
            self.process = None
            self.reader = None
            self.disconnected = True
            self.last_frame = self.last_seen = self.last_error = self.last_received_at = None
            self.started_at = None
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)
        if reader and reader is not threading.current_thread():
            reader.join(timeout=2)
