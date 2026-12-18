"""shopperScout · Grocery Offers Compare web app.

    python3 app.py            # then open http://127.0.0.1:8765

GET  /                 the app
GET  /data.js          latest report data
GET  /api/agents       agent roster + last run
POST /api/run          start a scout job (body: {"location": ["UAE","Sharjah","Muweilah"]})
GET  /api/events       Server-Sent Events: every agent update of the current/last job
"""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import scouts

ROOT = Path(__file__).parent
DASH = ROOT / "dashboard"
PORT = int(os.environ.get("PORT", 8765))


class Job:
    def __init__(self):
        self.lock = threading.Condition()
        self.events = []
        self.running = False
        self.id = 0

    def emit(self, agent, **fields):
        with self.lock:
            self.events.append({"seq": len(self.events), "t": time.time(), "agent": agent, **fields})
            self.lock.notify_all()

    def start(self, location):
        with self.lock:
            if self.running:
                return False
            self.running = True
            self.id += 1
            self.events = []
        threading.Thread(target=self._run, args=(location,), daemon=True).start()
        return True

    def _run(self, location):
        self.emit("job", status="working", task=f"Scout job #{self.id} for {' › '.join(location)}")
        for a in scouts.AGENTS:
            self.emit(a["id"], status="queued", task="Waiting", progress=0)
        try:
            import importlib
            import build
            importlib.reload(build)
            importlib.reload(scouts)  # pick up edits to the agents without restarting the app
            result = scouts.run_job(location, self.emit)
            self.emit("job", status="done", task="Job finished", result=result)
        except Exception as e:  # surface any crash to the UI
            self.emit("job", status="error", task=f"Job failed: {e}")
        finally:
            with self.lock:
                self.running = False
                self.lock.notify_all()


JOB = Job()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            return self.send(200, (DASH / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/data.js":
            return self.send(200, (DASH / "data.js").read_bytes(), "text/javascript; charset=utf-8")
        if path == "/api/agents":
            last = ROOT / "cache" / "last_run.json"
            return self.send(200, json.dumps({
                "agents": scouts.AGENTS, "running": JOB.running,
                "locations": [list(k) for k in scouts.LOCATIONS],
                "last_run": json.loads(last.read_text()) if last.exists() else None,
            }))
        if path == "/api/events":
            return self.stream()
        self.send(404, '{"error":"not found"}')

    def do_POST(self):
        if self.path != "/api/run":
            return self.send(404, '{"error":"not found"}')
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        loc = body.get("location") or ["UAE", "Sharjah", "Muweilah"]
        if tuple(loc) not in scouts.LOCATIONS:
            return self.send(400, json.dumps({"error": f"No scouts for {' / '.join(loc)} yet"}))
        started = JOB.start(loc)
        self.send(202, json.dumps({"started": started, "job": JOB.id}))

    def stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        sent = 0
        try:
            while True:
                with JOB.lock:
                    if sent >= len(JOB.events) and JOB.running:
                        JOB.lock.wait(timeout=15)
                    batch = JOB.events[sent:]
                    running = JOB.running
                if batch:
                    for ev in batch:
                        self.wfile.write(f"data: {json.dumps(ev)}\n\n".encode())
                    sent += len(batch)
                else:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
                if not running and sent >= len(JOB.events):
                    self.wfile.write(b"event: end\ndata: {}\n\n")
                    self.wfile.flush()
                    return
        except (BrokenPipeError, ConnectionResetError):
            return


if __name__ == "__main__":
    print(f"shopperScout on http://127.0.0.1:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
