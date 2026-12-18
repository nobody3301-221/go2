"""Guarded, fixed SSH transport for Orin SportClient IR execution."""
import asyncio
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from .robot_connection import ConnectionErrorCode
from .ir_expr import check_value, ExpressionError

MOTION_SCRIPT = '/home/unitree/motion_runner.py'
STDERR_LIMIT = 4096

class MotionTransportError(ConnectionErrorCode):
    def __init__(self, code, message, category, exit_code=None, stderr_excerpt=''):
        super().__init__(code, message)
        self.category = category
        self.exit_code = exit_code
        self.stderr_excerpt = stderr_excerpt

class SSHSportMotionAdapter:
    def __init__(self, host, user, interface, spawn=asyncio.create_subprocess_exec):
        self.host, self.user, self.interface = host, user, interface
        self.spawn = spawn
        self.process = None
        self.write_lock = asyncio.Lock()
        self.stderr_task = None
        self.stderr_tail = bytearray()

    async def _capture_stderr(self, stream):
        try:
            while True:
                chunk = await stream.read(1024)
                if not chunk:
                    break
                self.stderr_tail.extend(chunk)
                if len(self.stderr_tail) > STDERR_LIMIT:
                    del self.stderr_tail[:-STDERR_LIMIT]
        except (OSError, ValueError):
            pass

    def safe_stderr(self):
        value = self.stderr_tail.decode('utf-8', errors='replace')
        secret = os.getenv('GO2_MOTION_TOKEN')
        if secret:
            value = value.replace(secret, '[REDACTED]')
        if 'PRIVATE KEY' in value.upper():
            return '[秘密鍵を含む可能性があるため標準エラーを省略]'
        value = re.sub(r'(?i)(password|passphrase|token|secret|authorization)\s*[:=]\s*\S+',
                       r'\1=[REDACTED]', value)
        value = re.sub(r'(?i)\bbearer\s+\S+', 'Bearer [REDACTED]', value)
        value = re.sub(r'[\x00-\x08\x0b-\x1f\x7f]', '', value)
        return value[-2048:]

    async def connect(self):
        # Host, user and interface were validated by the read-only SSH adapter.
        control_path = str(Path.home() / '.ssh' / 'go2-studio-%C')
        argv = ['ssh', '-T', '-S', control_path, '-o', 'BatchMode=yes',
                '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=5',
                '-o', 'ServerAliveInterval=1', '-o', 'ServerAliveCountMax=1',
                '--', '{}@{}'.format(self.user, self.host), 'python3', '-u',
                MOTION_SCRIPT, '--interface', self.interface]
        child_env = {key: value for key, value in os.environ.items() if key != 'GO2_MOTION_TOKEN'}
        self.stderr_tail.clear()
        self.process = await self.spawn(*argv, stdin=asyncio.subprocess.PIPE,
                                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                                        env=child_env)
        stderr = getattr(self.process, 'stderr', None)
        if stderr is not None:
            self.stderr_task = asyncio.create_task(self._capture_stderr(stderr))

    async def send(self, message):
        async with self.write_lock:
            if not self.process or not self.process.stdin:
                raise ConnectionErrorCode('MOTION_SSH_CLOSED', '実機実行のSSH接続がありません')
            self.process.stdin.write((json.dumps(message, separators=(',', ':')) + '\n').encode('utf-8'))
            await self.process.stdin.drain()

    async def receive(self, timeout=0.3):
        if not self.process:
            raise ConnectionErrorCode('MOTION_SSH_CLOSED', '実機実行のSSH接続がありません')
        try:
            line = await asyncio.wait_for(self.process.stdout.readline(), timeout)
        except asyncio.TimeoutError:
            return None
        if not line:
            try:
                await asyncio.wait_for(self.process.wait(), 0.5)
            except asyncio.TimeoutError:
                pass
            if self.stderr_task:
                try:
                    await asyncio.wait_for(asyncio.shield(self.stderr_task), 0.2)
                except asyncio.TimeoutError:
                    pass
            exit_code = self.process.returncode
            stderr = self.safe_stderr()
            if exit_code == 255:
                code, category, message = 'MOTION_SSH_DISCONNECT', 'ssh_disconnect', 'SSH接続が異常終了しました'
            elif exit_code is not None and exit_code >= 128:
                code, category, message = 'MOTION_NATIVE_EXIT', 'native_process_exit', 'Orin側プロセスがシグナル等で異常終了しました'
            elif exit_code not in (None, 0) and ('Traceback ' in stderr or 'Error:' in stderr):
                code, category, message = 'MOTION_PYTHON_EXIT', 'python_exception', 'Orin側Pythonが例外で終了しました'
            elif exit_code not in (None, 0):
                code, category, message = 'MOTION_REMOTE_EXIT', 'remote_process_exit', 'Orin側の実行処理が異常終了しました'
            else:
                code, category, message = 'MOTION_PROTOCOL_EOF', 'protocol_error', '最終結果を受信する前に通信が終了しました'
            raise MotionTransportError(code, message, category, exit_code, stderr)
        if len(line) > 8192:
            raise MotionTransportError('MOTION_BAD_FRAME', '実機実行の応答が長すぎます', 'protocol_error')
        try:
            frame = json.loads(line)
        except (ValueError, TypeError):
            raise MotionTransportError('MOTION_BAD_FRAME', '実機実行の応答が不正です', 'protocol_error')
        if not isinstance(frame, dict) or frame.get('kind') not in ('current', 'progress', 'sdk', 'battery', 'diagnostic', 'mode', 'state_change', 'stop_diagnostic', 'variable', 'display', 'result'):
            raise MotionTransportError('MOTION_BAD_FRAME', '実機実行の応答種別が不正です', 'protocol_error')
        return frame

    async def close(self):
        process = self.process
        self.process = None
        if not process:
            return
        try:
            if process.stdin and not process.stdin.is_closing():
                process.stdin.close()
            await asyncio.wait_for(process.wait(), 2)
        except (asyncio.TimeoutError, OSError):
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), 2)
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
        finally:
            if self.stderr_task:
                if not self.stderr_task.done():
                    self.stderr_task.cancel()
                try:
                    await self.stderr_task
                except asyncio.CancelledError:
                    pass
                self.stderr_task = None

class RealExecutionService:
    STOP_WAIT_SECONDS = 4
    RUN_LIMIT_SECONDS = 30
    def __init__(self, connection, log_path, adapter_factory=SSHSportMotionAdapter, local_adapter_factory=None):
        self.connection = connection
        self.log_path = Path(log_path)
        self.adapter_factory = adapter_factory
        self.local_adapter_factory = local_adapter_factory
        self.lock = asyncio.Lock()
        self.task = None
        self.adapter = None
        self.status = 'idle'
        self.current = None
        self.done = self.total = 0
        self.error = None
        self.logs = []
        self.stop_command_sent = False
        self.halt_confirmed = False
        self.stop_requested = False
        self.diagnostic = None
        self.last_remote_event = None
        self.failure_event = None
        self.mode_switch = None
        self.stop_diagnostic = None
        self.state_timeline = []
        self.variables = {}
        self.variable_names = {}
        self.visible_variables = {}
        self.display_text = ''

    def active(self):
        return self.task is not None and not self.task.done()

    def snapshot(self):
        return {'status': self.status, 'current': self.current, 'completed_steps': self.done,
                'total_steps': self.total, 'error': self.error, 'logs': self.logs[-100:],
                'stop_requested': self.stop_requested,
                'stop_command_sent': self.stop_command_sent, 'halt_confirmed': self.halt_confirmed,
                'diagnostic': self.diagnostic, 'last_remote_event': self.last_remote_event,
                'mode_switch': self.mode_switch, 'stop_diagnostic': self.stop_diagnostic,
                'state_timeline': self.state_timeline[-100:],
                'variables': self.variables, 'variable_names': self.variable_names,
                'visible_variables': self.visible_variables, 'display_text': self.display_text}

    def log(self, message):
        self.logs.append({'time': datetime.now(timezone.utc).isoformat(), 'message': message})

    def _persist(self):
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(self.snapshot(), ensure_ascii=False) + '\n')
        except OSError:
            self.log('実機実行ログを保存できませんでした')

    async def start(self, ir, steps):
        async with self.lock:
            if self.active():
                raise ValueError('実機プログラムを実行中です')
            source = self.connection.local if self.connection.mode == 'local' else self.connection.ssh
            telemetry = source.telemetry()
            if self.connection.mode not in ('local', 'ssh') or not telemetry['connected'] or telemetry['age_seconds'] is None or telemetry['age_seconds'] > 1:
                raise ValueError('新しい実機状態を受信してから実行してください')
            battery = telemetry['battery']
            if type(battery) is not int or battery < 20:
                raise ValueError('バッテリー状態を確認できません')
            self.status, self.current, self.done, self.total = 'running', None, 0, steps
            self.error, self.logs, self.stop_requested = None, [], False
            self.diagnostic = self.last_remote_event = self.failure_event = None
            self.mode_switch = self.stop_diagnostic = None
            self.state_timeline = []
            self.variables = {}
            self.variable_names = {}
            self.visible_variables = {}
            self.display_text = ''
            self.stop_command_sent = self.halt_confirmed = False
            self.task = asyncio.create_task(self._run(ir))
            return self.snapshot()

    async def _run(self, ir):
        adapter = None
        started = time.monotonic()
        try:
            if self.connection.mode == 'local':
                if self.local_adapter_factory is None:
                    from .local_sdk import LocalSDKMotionAdapter
                    factory = LocalSDKMotionAdapter
                else:
                    factory = self.local_adapter_factory
                source = self.connection.local
            else:
                factory = self.adapter_factory
                source = self.connection.ssh
            adapter = factory(source.host, source.user, source.interface)
            self.adapter = adapter
            await asyncio.wait_for(adapter.connect(), 7)
            if self.stop_requested:
                self.status = 'stopped'
                self.log('開始前の停止要求により実機命令を送信しませんでした')
                return
            await asyncio.wait_for(adapter.send({'kind': 'start', 'ir': ir}), 2)
            while True:
                if time.monotonic() - started > self.RUN_LIMIT_SECONDS:
                    raise ConnectionErrorCode('MOTION_TIMEOUT', '実機実行の監視時間を超えました')
                telemetry = source.telemetry()
                if not telemetry['connected'] or telemetry['age_seconds'] is None or telemetry['age_seconds'] > 1:
                    raise ConnectionErrorCode('MOTION_STATE_STALE', '実機状態の受信が途絶えました')
                await asyncio.wait_for(adapter.send({'kind': 'stop' if self.stop_requested else 'heartbeat'}), 1)
                frame = await adapter.receive()
                if frame is None:
                    continue
                kind = frame['kind']
                if kind == 'current':
                    self.current = frame.get('id')
                    self.log('命令: {}'.format(frame.get('op')))
                elif kind == 'progress':
                    self.done = min(self.total, max(0, int(frame.get('done', 0))))
                elif kind == 'sdk':
                    self.log('SDK {} code={}'.format(frame.get('method'), frame.get('code')))
                elif kind == 'battery':
                    self.log('バッテリー: {}%'.format(frame.get('value')))
                elif kind == 'display':
                    value=frame.get('text')
                    if isinstance(value,str) and len(value)<=200:
                        self.display_text=value
                        if value:self.log('画面表示: '+value)
                elif kind == 'variable':
                    key=frame.get('id')
                    value=frame.get('value')
                    try:check_value(value)
                    except ExpressionError:continue
                    if isinstance(key,str) and len(key)<=100:
                        self.variables[key]=value
                        name=frame.get('name')
                        if isinstance(name,str) and len(name)<=40:self.variable_names[key]=name
                        if frame.get('visible') is True:
                            self.visible_variables[key]=value
                            self.log('変数 {} = {}'.format(self.variable_names.get(key,key),value))
                        else:self.visible_variables.pop(key,None)
                elif kind == 'mode':
                    self.mode_switch = {'phase': str(frame.get('phase', ''))[:30],
                                        'mode': frame.get('mode') if type(frame.get('mode')) is int else None,
                                        'field': frame.get('field') if frame.get('field') in ('mode','error_code') else None,
                                        'raw_mode': frame.get('raw_mode') if type(frame.get('raw_mode')) is int else None,
                                        'error_code': frame.get('error_code') if type(frame.get('error_code')) is int else None,
                                        'expected': frame.get('expected') if type(frame.get('expected')) is int else None,
                                        'age_seconds': frame.get('age_seconds') if type(frame.get('age_seconds')) in (int,float) else None,
                                        'received_at': str(frame.get('received_at'))[:40] if frame.get('received_at') else None}
                    self.log('歩行モード診断: {} mode={} error_code={} 判定値={} 確認値={} DDS受信={}'.format(
                        self.mode_switch['phase'], self.mode_switch['raw_mode'], self.mode_switch['error_code'],
                        self.mode_switch['mode'], self.mode_switch['expected'], self.mode_switch['received_at']))
                elif kind == 'state_change':
                    value = {key: frame.get(key) if type(frame.get(key)) is int else None for key in
                             ('mode', 'error_code', 'previous_mode', 'previous_error_code', 'sequence')}
                    value['received_at'] = str(frame.get('received_at'))[:40] if frame.get('received_at') else None
                    value['observed_monotonic'] = frame.get('observed_monotonic') if type(frame.get('observed_monotonic')) in (int,float) else None
                    value['body_height'] = frame.get('body_height') if type(frame.get('body_height')) in (int,float) else None
                    self.state_timeline.append(value)
                    self.state_timeline = self.state_timeline[-100:]
                    self.log('DDS変化: {} mode {}→{} error_code {}→{} 胴体高さ={} monotonic={}'.format(
                        value['received_at'], value['previous_mode'], value['mode'],
                        value['previous_error_code'], value['error_code'], value['body_height'],
                        value['observed_monotonic']))
                elif kind == 'stop_diagnostic':
                    self.stop_diagnostic = {'phase': str(frame.get('phase', ''))[:30],
                                            'reason': str(frame.get('reason', ''))[:40],
                                            'mode': frame.get('mode') if type(frame.get('mode')) is int else None,
                                            'field': frame.get('field') if frame.get('field') in ('mode','error_code') else None,
                                            'raw_mode': frame.get('raw_mode') if type(frame.get('raw_mode')) is int else None,
                                            'error_code': frame.get('error_code') if type(frame.get('error_code')) is int else None,
                                            'sdk_code': frame.get('sdk_code') if type(frame.get('sdk_code')) is int else None,
                                            'age_seconds': frame.get('age_seconds') if type(frame.get('age_seconds')) in (int,float) else None,
                                            'received_at': str(frame.get('received_at'))[:40] if frame.get('received_at') else None,
                                            'halt_confirmed': False}
                    self.log('停止診断: 理由={} 前後={} モード={} SDK={} 状態更新={}'.format(
                        self.stop_diagnostic['reason'], self.stop_diagnostic['phase'],
                        self.stop_diagnostic['mode'], self.stop_diagnostic['sdk_code'], self.stop_diagnostic['received_at']))
                elif kind == 'diagnostic':
                    self.last_remote_event = {'phase': str(frame.get('phase', ''))[:40],
                                              'method': str(frame.get('method', ''))[:40],
                                              'error_type': str(frame.get('error_type', ''))[:60]}
                    if self.last_remote_event['phase'] in ('command_exception', 'python_exception', 'dds_exception', 'sdk_init_exception'):
                        self.failure_event = self.last_remote_event
                    self.log('SDK診断: {} {}'.format(self.last_remote_event['phase'], self.last_remote_event['method']))
                elif kind == 'result':
                    self.status = frame.get('status') if frame.get('status') in ('completed', 'stopped', 'error', 'rejected') else 'error'
                    self.error = frame.get('message') or None
                    self.stop_command_sent = frame.get('stop_command_sent') is True
                    self.halt_confirmed = False
                    if self.status in ('error', 'rejected'):
                        category = {'dds_exception': 'dds_error', 'sdk_init_exception': 'sdk_init_error',
                                    'command_exception': 'sdk_command_error', 'python_exception': 'python_exception'}
                        result_category = ('final_stop_failed' if frame.get('program_completed') is True and frame.get('stop_request_failed') is True
                                           else 'local_result_error' if self.connection.mode == 'local' else 'remote_result_error')
                        self.diagnostic = {'category': category.get(self.failure_event['phase'], result_category) if self.failure_event else result_category,
                                           'exit_code': None, 'stderr': '', 'last_event': self.last_remote_event,
                                           'failure_event': self.failure_event}
                    self.log('終了: {}'.format(self.status))
                    break
        except (Exception, asyncio.CancelledError) as exc:
            self.status = 'error'
            self.error = ('{}: {}'.format(exc.code, exc) if isinstance(exc, ConnectionErrorCode)
                          else str(exc))[:240]
            self.diagnostic = {'category': getattr(exc, 'category', 'execution_error'),
                               'exit_code': getattr(exc, 'exit_code', None),
                               'stderr': getattr(exc, 'stderr_excerpt', ''),
                               'last_event': self.last_remote_event, 'failure_event': self.failure_event}
            self.log('実機実行を中断: {}'.format(self.error))
            self.log('診断: 種別={} 終了コード={} 最後のOrinイベント={}'.format(
                self.diagnostic['category'], self.diagnostic['exit_code'], self.last_remote_event))
            if self.diagnostic['stderr']:
                self.log('標準エラー（マスク済み）: {}'.format(self.diagnostic['stderr']))
            if adapter is not None:
                try:
                    await asyncio.wait_for(adapter.send({'kind': 'stop'}), 1)
                except Exception:
                    self.log('停止要求を送信できませんでした')
        finally:
            self.current = None
            if adapter is not None:
                try:
                    await adapter.close()
                except Exception as exc:
                    self.status = 'error'
                    self.error = '実機実行プロセスの後処理に失敗しました: {}'.format(type(exc).__name__)
                    self.log(self.error)
            self.adapter = None
            self._persist()

    async def stop(self):
        if self.active():
            if not self.stop_requested:
                self.stop_requested = True
                self.status = 'stopping'
                self.log('実機停止を要求しました')
            try:
                await asyncio.wait_for(asyncio.shield(self.task), self.STOP_WAIT_SECONDS)
            except asyncio.TimeoutError:
                self.log('停止結果をまだ確認できません。監視を継続します')
                self.error = '停止結果を確認できません。リモコン等で機体を確認してください'
        return self.snapshot()
