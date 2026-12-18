import socket
from backend.ssh_diagnostic import inspect_control_sockets


def test_socket_diagnostic_read_only(tmp_path):
    live_path=tmp_path/'go2-studio-live'
    stale_path=tmp_path/'go2-studio-stale'
    live=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
    stale=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
    try:
        live.bind(str(live_path));live.listen(2)
        stale.bind(str(stale_path));stale.close()
        result=inspect_control_sockets(tmp_path)
        assert result['live_socket_count']==1
        assert result['stale_socket_count']==1
        assert stale_path.exists() and live_path.exists()
    finally:
        live.close()
