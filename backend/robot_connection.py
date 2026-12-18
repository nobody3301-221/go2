"""Read-only SDK telemetry. No SportClient construction or command publisher exists here."""
import importlib.util
import math
import re
import socket
import threading
import time
from datetime import datetime, timezone
from .adapter import MockAdapter

STALE_SECONDS = 2.0
INTERFACE_PATTERN = re.compile(r'^[A-Za-z0-9_.:-]{1,32}$')

class ConnectionErrorCode(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code

class MockRobotAdapter(MockAdapter):
    mode = 'mock'
    def telemetry(self):
        s = self.snapshot()
        return {'connected': True, 'battery': s['battery'], 'posture': s['posture'],
                'position': [s['x'], s['y']], 'heading': s['heading'],
                'motion_mode': 'mock', 'age_seconds': 0, 'error': None}

class UnitreeRobotAdapter:
    """Subscribes to Go2 status only; every motion operation raises before SDK use."""
    mode = 'unitree'
    def __init__(self, clock=time.monotonic, sdk_loader=None):
        self.clock = clock
        self.sdk_loader = sdk_loader or self._load_sdk
        self.lock = threading.Lock()
        self.interface = None
        self.high = None
        self.low = None
        self.high_seen = None
        self.low_seen = None
        self.subscribers = []
        self.initialized = False
        self.last_error = None
        self.started_at = None
        self.last_received_at = None

    @staticmethod
    def installed():
        return importlib.util.find_spec('unitree_sdk2py') is not None and importlib.util.find_spec('cyclonedds') is not None

    @staticmethod
    def _load_sdk():
        from unitree_sdk2py.core.channel import ChannelFactoryInitialize, ChannelSubscriber
        from unitree_sdk2py.idl.unitree_go.msg.dds_ import SportModeState_, LowState_
        return ChannelFactoryInitialize, ChannelSubscriber, SportModeState_, LowState_

    def connect(self, interface):
        if self.initialized:
            if self.interface == interface:
                return
            raise ConnectionErrorCode('ALREADY_INITIALIZED', 'DDSのインターフェース変更にはサーバー再起動が必要です')
        if not isinstance(interface, str) or not INTERFACE_PATTERN.fullmatch(interface):
            raise ConnectionErrorCode('INVALID_INTERFACE', 'ネットワークインターフェース名が不正です')
        if interface not in {name for _, name in socket.if_nameindex()} or interface == 'lo':
            raise ConnectionErrorCode('INTERFACE_NOT_FOUND', '指定したネットワークインターフェースが見つかりません')
        if not self.installed() and self.sdk_loader == self._load_sdk:
            raise ConnectionErrorCode('SDK_MISSING', 'Unitree SDKとCycloneDDSが必要です')
        try:
            factory, subscriber, high_type, low_type = self.sdk_loader()
            self.initialized = True  # DDS is process-global; a failed attempt must not be retried in-process.
            factory(0, interface)
            high = subscriber('rt/sportmodestate', high_type)
            high.Init(self._on_high, 10)
            low = subscriber('rt/lf/lowstate', low_type)
            low.Init(self._on_low, 10)
            self.subscribers = [high, low]
            self.interface = interface
            self.started_at = self.clock()
        except ConnectionErrorCode:
            raise
        except Exception as exc:
            sdk_code = getattr(exc, 'code', getattr(exc, 'error_code', None))
            self.last_error = {'code': 'SDK_INIT_FAILED', 'sdk_code': str(sdk_code)[:40] if sdk_code is not None else None, 'message': str(exc)[:240]}
            raise ConnectionErrorCode('SDK_INIT_FAILED', 'SDKの初期化に失敗しました') from exc

    def _on_high(self, message):
        with self.lock:
            self.high = message
            self.high_seen = self.clock()
            self.last_received_at = datetime.now(timezone.utc).isoformat()

    def _on_low(self, message):
        with self.lock:
            self.low = message
            self.low_seen = self.clock()

    @staticmethod
    def _number(value):
        return round(float(value), 3) if isinstance(value, (int, float)) and math.isfinite(value) else None

    def telemetry(self):
        with self.lock:
            high, low, high_seen, low_seen = self.high, self.low, self.high_seen, self.low_seen
        age = None if high_seen is None else max(0, self.clock() - high_seen)
        fresh = self.interface is not None and age is not None and age <= STALE_SECONDS
        battery = getattr(getattr(low, 'bms_state', None), 'soc', None)
        battery_age = None if low_seen is None else max(0, self.clock() - low_seen)
        if battery_age is None or battery_age > STALE_SECONDS:
            battery = None
        if type(battery) not in (int, float) or not math.isfinite(battery) or not 0 <= battery <= 100:
            battery = None
        position = getattr(high, 'position', None)
        position = [self._number(position[0]), self._number(position[1])] if fresh and position is not None and len(position) >= 2 else None
        yaw_speed = getattr(high, 'yaw_speed', None)
        body_height = self._number(getattr(high, 'body_height', None)) if fresh else None
        rpy = getattr(getattr(high, 'imu_state', None), 'rpy', None) if fresh else None
        orientation = [self._number(v) for v in rpy[:3]] if rpy is not None and len(rpy) >= 3 else None
        sdk_code = getattr(high, 'error_code', None) if fresh else None
        sdk_code = sdk_code if type(sdk_code) is int else None
        overdue = high_seen is not None and age > STALE_SECONDS or high_seen is None and self.started_at is not None and self.clock() - self.started_at > 10
        error = self.last_error or ({'code': 'TELEMETRY_TIMEOUT', 'message': '状態データを受信できません。通信を確認してください'} if self.interface and overdue else None)
        return {'connected': bool(fresh), 'battery': battery, 'posture': '未判定',
                'position': position, 'heading': None, 'motion_mode': getattr(high, 'mode', None) if fresh else None,
                'yaw_speed': self._number(yaw_speed) if fresh else None, 'body_height': body_height, 'orientation_rpy': orientation, 'sdk_error_code': sdk_code,
                'age_seconds': round(age, 2) if age is not None else None, 'last_received_at': self.last_received_at, 'error': error}

    def apply(self, op, args, dt=0):
        raise ConnectionErrorCode('MOTION_DISABLED', '実機への動作命令はこの版では無効です')

    def snapshot(self):
        return self.telemetry()
