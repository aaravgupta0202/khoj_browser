"""Stands in for llama.cpp's server and for a hosted service, so the assistant can be tested without either."""
import http.server
import json
import sys
import time

KEY = {"value": ""}
SEEN = []


class Handler(http.server.BaseHTTPRequestHandler):
    def reply(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            return self.reply(200, {})
        if KEY["value"] and self.headers.get("Authorization") != f"Bearer {KEY['value']}":
            return self.reply(401, {"error": {"message": "bad key"}})
        self.reply(200, {"data": [{"id": "models/beta"}, {"id": "alpha"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append(body)
        if KEY["value"] and self.headers.get("Authorization") != f"Bearer {KEY['value']}":
            return self.reply(401, {"error": {"message": "bad key"}})
        ask = body["messages"][-1]["content"]
        if ask == "limit":
            return self.reply(429, {"error": {"message": "slow down"}})
        if sum(len(m["content"]) for m in body["messages"]) > 9000:
            return self.reply(400, {"error": {"message": "the request exceeds the available context size"}})
        if ask == "die":
            import os
            os._exit(1)
        self.send_response(200)
        self.end_headers()
        parts = [{"reasoning_content": "hmm "}, {"content": "Hello "}, {"content": "**wörld** 😀"}]
        if ask == "forever":
            parts = [{"content": "x "}] * 2000
        try:
            for p in parts:
                self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": p}]}, ensure_ascii=False).encode() + b"\n\n")
                self.wfile.flush()
                time.sleep(0.02)
            self.wfile.write(b"data: [DONE]\n\n")
        except OSError:
            pass

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    import os
    KEY["value"] = os.environ["LLAMA_API_KEY"]
    if "broken" in sys.argv[2]:
        print("error: failed to allocate buffer", file=sys.stderr)
        sys.exit(1)
    http.server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
