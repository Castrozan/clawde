import json
import socket

from hub.hub_errors import HubError

SOCKET_TIMEOUT_SECONDS = 300


def send_request(socket_path: str, request: dict) -> dict:
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    connection.settimeout(SOCKET_TIMEOUT_SECONDS)
    try:
        connection.connect(socket_path)
        with connection.makefile("rwb") as stream:
            stream.write((json.dumps(request) + "\n").encode())
            stream.flush()
            line = stream.readline()
    except OSError as failure:
        raise HubError(f"hub not reachable at {socket_path}: {failure}") from failure
    finally:
        connection.close()
    if not line:
        raise HubError("hub closed the connection without answering")
    return json.loads(line)
