#!/usr/bin/python3
import json
import socket
import sys

SOCKET = "/run/hermes-ui/control.sock"
# Workspace changes load and settle components before answering.
SLOW = {"apply_workspace_change", "undo", "workspace_status", "workspace_overview"}


def request(action, value=None):
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(200 if action in SLOW or action.startswith("set_") else 15)
        client.connect(SOCKET)
        client.sendall((json.dumps({"action": action, "value": value}) + "\n").encode())
        answer = json.loads(client.makefile("rb").readline(8 << 20))
    if "error" in answer:
        raise ValueError(answer["error"])
    return answer["result"]


if __name__ == "__main__":
    print(request(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
