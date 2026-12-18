"""Go2 read-only telemetry stream for Python 3.8 on the robot."""
import argparse
import importlib.metadata
import json
import re
import sys
import threading
import time

latest = {'high': None, 'low': None, 'high_at': None, 'low_at': None}
lock = threading.Lock()

def package_version(name):
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return '不明'

def on_high(message):
    with lock:
        latest['high'] = message
        latest['high_at'] = time.monotonic()

def on_low(message):
    with lock:
        latest['low'] = message
        latest['low_at'] = time.monotonic()

def number(value):
    try:
        value = float(value)
        return round(value, 3) if value == value and abs(value) != float('inf') else None
    except (TypeError, ValueError):
        return None

def frame():
    with lock:
        high, low = latest['high'], latest['low']
        high_at, low_at = latest['high_at'], latest['low_at']
    now = time.monotonic()
    fresh = high_at is not None and now - high_at < 2.0
    low_fresh = low_at is not None and now - low_at < 2.0
    position = getattr(high, 'position', None) if fresh else None
    rpy = getattr(getattr(high, 'imu_state', None), 'rpy', None) if fresh else None
    battery = getattr(getattr(low, 'bms_state', None), 'soc', None) if low_fresh else None
    if not isinstance(battery, int) or not 0 <= battery <= 100:
        battery = None
    return {'kind': 'go2_status_v1', 'connected': bool(fresh), 'battery': battery,
            'posture': '未判定', 'position': [number(position[0]), number(position[1])] if position is not None and len(position) >= 2 else None,
            'motion_mode': int(high.mode) if fresh else None,
            'body_height': number(getattr(high, 'body_height', None)) if fresh else None,
            'orientation_rpy': [number(v) for v in rpy[:3]] if rpy is not None and len(rpy) >= 3 else None,
            'sdk_error_code': int(high.error_code) if fresh else None,
            'age_seconds': round(now - high_at, 2) if high_at is not None else None}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--interface', default='eth0')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,32}', args.interface):
        parser.error('invalid interface')
    phase = 'sdk_import'
    try:
        from unitree_sdk2py.core.channel import ChannelFactoryInitialize, ChannelSubscriber
        from unitree_sdk2py.idl.unitree_go.msg.dds_ import SportModeState_, LowState_
        phase = 'dds_init'
        ChannelFactoryInitialize(0, args.interface)
        high = ChannelSubscriber('rt/sportmodestate', SportModeState_)
        high.Init(on_high, 10)
        low = ChannelSubscriber('rt/lf/lowstate', LowState_)
        low.Init(on_low, 10)
    except Exception as exc:
        print(json.dumps({'kind': 'go2_status_error', 'phase': phase,
                          'error_type': type(exc).__name__}), flush=True)
        return
    versions = {'sdk_version': package_version('unitree_sdk2py'),
                'dds_version': package_version('cyclonedds')}
    while True:
        print(json.dumps(dict(frame(), **versions), ensure_ascii=False), flush=True)
        time.sleep(0.5)

if __name__ == '__main__':
    main()
