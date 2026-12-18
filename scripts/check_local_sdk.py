"""Fixed, read-only SDK import/version check for the isolated local venv."""
import importlib.metadata
import json


def version(name):
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


result = {'sdk_version': version('unitree_sdk2py'),
          'dds_version': version('cyclonedds'), 'import_ok': False, 'error_type': None}
try:
    from unitree_sdk2py.core.channel import ChannelFactoryInitialize, ChannelSubscriber
    from unitree_sdk2py.go2.sport.sport_client import SportClient
    import cyclonedds
    result['import_ok'] = True
except Exception as exc:
    result['error_type'] = type(exc).__name__
print(json.dumps(result))
