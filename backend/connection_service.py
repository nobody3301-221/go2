"""Single-process mode and read-only connection manager."""
import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from .robot_connection import MockRobotAdapter, UnitreeRobotAdapter, ConnectionErrorCode
from .ssh_robot import SSHRobotAdapter
from .local_sdk import LocalSDKRobotAdapter
from .walk_mode import confirmed_walk_mode, confirmed_walk_field

class ConnectionService:
    def __init__(self, log_path, real=None, enabled=None, ssh=None, local=None):
        self.log_path = Path(log_path)
        self.real = real or UnitreeRobotAdapter()
        self.ssh = ssh or SSHRobotAdapter()
        self.local = local or LocalSDKRobotAdapter()
        self.mock = MockRobotAdapter()
        self.enabled = (os.getenv('GO2_ENABLE_READONLY') == '1') if enabled is None else enabled
        self.mode = 'mock'
        self.lock = asyncio.Lock()
        self.stop_requested = False
        self.last_logged_error = None

    def log(self, event, code=None, message=None):
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        record = {'time': datetime.now(timezone.utc).isoformat(), 'event': event,
                  'code': code, 'message': message}
        with self.log_path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + '\n')

    def status(self):
        telemetry = self.mock.telemetry() if self.mode == 'mock' else (self.ssh.telemetry() if self.mode == 'ssh' else self.local.telemetry() if self.mode == 'local' else self.real.telemetry())
        if self.mode == 'mock':
            telemetry['state'] = 'receiving'
        elif self.mode == 'unitree':
            telemetry['state'] = 'error' if telemetry['error'] else ('receiving' if telemetry['connected'] else 'connecting')
        error = telemetry['error']
        if error and error['code'] != self.last_logged_error:
            self.log('connection_error', error['code'], error['message'] + (f" (SDK code: {error['sdk_code']})" if error.get('sdk_code') else ''))
            self.last_logged_error = error['code']
        if not error:
            self.last_logged_error = None
        local_motion = self.mode == 'local' and os.getenv('GO2_ENABLE_LOCAL_MOTION') == '1'
        walk_mode = confirmed_walk_mode()
        walk_field = confirmed_walk_field()
        return {'mode': self.mode, 'read_only_available': self.enabled,
                'sdk_installed': self.local.installed() if self.mode == 'local' else self.real.installed(), 'ssh_available': self.ssh.installed(), 'interface': self.ssh.interface if self.mode == 'ssh' else self.local.interface if self.mode == 'local' else self.real.interface, 'host': self.ssh.host if self.mode == 'ssh' else None,
                'user': self.ssh.user if self.mode == 'ssh' else None,
                'motion_allowed': local_motion and os.getenv('GO2_ENABLE_MOTION') == '1' and bool(os.getenv('GO2_MOTION_TOKEN')),
                'gesture_allowed': local_motion and os.getenv('GO2_ENABLE_MOTION') == '1' and os.getenv('GO2_ENABLE_GESTURES') == '1' and bool(os.getenv('GO2_MOTION_TOKEN')),
                'confirmed_walk_mode': walk_mode,
                'confirmed_walk_field': walk_field,
                'walk_mode_ready': self.mode == 'local' and telemetry.get('connected') is True and walk_mode is not None and walk_field is not None and telemetry.get('motion_mode' if walk_field == 'mode' else 'sdk_error_code') == walk_mode,
                'stop_requested': self.stop_requested,
                'telemetry': telemetry}

    async def select(self, mode, interface=None, host=None, user=None):
        async with self.lock:
            if mode == 'mock':
                if self.mode == 'ssh': self.ssh.close()
                if self.mode == 'local': self.local.close()
                self.mode = 'mock'
                self.log('mode_mock')
                return self.status()
            if mode not in ('unitree', 'ssh', 'local'):
                raise ConnectionErrorCode('INVALID_MODE', 'モードが不正です')
            if not self.enabled:
                raise ConnectionErrorCode('READONLY_DISABLED', '読み取り専用接続はサーバーで無効です')
            if mode == 'ssh':
                self.ssh.connect(host, user or 'unitree', interface or 'eth0')
                if self.mode == 'local': self.local.close()
                self.mode = 'ssh'
                self.log('mode_ssh_readonly', message='host={} interface={}'.format(host, interface or 'eth0'))
                return self.status()
            if mode == 'local':
                self.local.connect(interface or 'enp193s0')
                if self.mode == 'ssh': self.ssh.close()
                self.mode = 'local'
                self.log('mode_local_readonly', message='interface=enp193s0')
                return self.status()
            if self.mode == 'ssh': self.ssh.close()
            if self.mode == 'local': self.local.close()
            self.real.connect(interface)
            self.mode = 'unitree'
            self.log('mode_unitree_readonly', message=f'interface={interface}')
            return self.status()

    def request_stop(self):
        self.stop_requested = True
        self.log('stop_requested', message='停止要求を記録。実機の停止確認は別途必要')

    async def disconnect(self):
        async with self.lock:
            if self.mode == 'ssh':
                self.ssh.close()
            elif self.mode == 'local':
                self.local.close()
                self.mode = 'mock'
            elif self.mode == 'unitree':
                # DDS subscribers cannot be safely reinitialized in this process.
                self.mode = 'mock'
            self.log('connection_disconnected')
            return self.status()
