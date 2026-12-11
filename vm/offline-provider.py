"""Loopback-only scripted inference fixture for the disposable integration VM."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import time

SOURCE = '#include <stdio.h>\nint main(void) { puts("Night Shift"); return 0; }\n'


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        if self.path != "/v1/models":
            return self.send_error(404)
        self.send_json({"object": "list", "data": [{"id": "offline-integration", "object": "model"}]})

    def send_json(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            return self.send_error(404)
        size = int(self.headers.get("Content-Length", 0))
        if not 0 < size <= 4_000_000:
            return self.send_error(413)
        request = json.loads(self.rfile.read(size))
        messages = request["messages"]
        message = {"role": "assistant", "content": "Hermes OS offline integration fixture is ready."}
        reason = "stop"
        if messages[-1]["role"] == "tool":
            message["content"] = "Offline tool result: " + str(messages[-1]["content"])[:300]
        else:
            prompt = str(messages[-1].get("content", "")).lower()
            operation = "undo_change" if "undo" in prompt else "apply_source" if "night shift" in prompt else None
            offered = [t.get("function", {}).get("name", "") for t in request.get("tools", [])]
            print("fixture operation=%s tools=%d apply_visible=%s undo_visible=%s" %
                  (operation, len(offered), any(n.endswith("apply_source") for n in offered),
                   any(n.endswith("undo_change") for n in offered)), flush=True)
            for tool in request.get("tools", []):
                name = tool.get("function", {}).get("name", "")
                if operation and name.endswith(operation):
                    args = {"source": SOURCE} if operation == "apply_source" else {}
                    message = {"role": "assistant", "content": None, "tool_calls": [
                        {"id": "call_os", "type": "function", "function": {
                            "name": name, "arguments": json.dumps(args)}}]}
                    reason = "tool_calls"
                    break
        body = {"id": "chatcmpl-os", "created": int(time.time()), "model": "offline-integration"}
        if not request.get("stream"):
            return self.send_json(dict(body, object="chat.completion", choices=[
                {"index": 0, "message": message, "finish_reason": reason}]))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for call in message.get("tool_calls", []):
            call["index"] = 0
        for delta, finish in [(message, None), ({}, reason)]:
            chunk = dict(body, object="chat.completion.chunk", choices=[
                {"index": 0, "delta": delta, "finish_reason": finish}])
            self.wfile.write(("data: " + json.dumps(chunk) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8088), Handler).serve_forever()
