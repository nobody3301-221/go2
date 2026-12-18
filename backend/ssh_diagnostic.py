"""Local, read-only check of Go2 Studio SSH multiplexing sockets."""
from pathlib import Path
import socket
import stat


def inspect_control_sockets(directory=None):
    directory = Path(directory) if directory is not None else Path.home() / '.ssh'
    stale = live = 0
    try:
        candidates = list(directory.glob('go2-studio-*'))[:50]
    except OSError:
        candidates = []
    for path in candidates:
        try:
            if not stat.S_ISSOCK(path.lstat().st_mode):
                continue
            probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            probe.settimeout(0.2)
            try:
                if probe.connect_ex(str(path)) == 0:
                    live += 1
                else:
                    stale += 1
            finally:
                probe.close()
        except OSError:
            stale += 1
    return {'stale_socket_count': stale, 'live_socket_count': live,
            'note': '候補の検査です。認証の有効性や接続先は確定できません。アプリはソケットを削除しません。'}
