#!/usr/bin/env python3
"""
Local web UI for fetching DocOnline fulfilled appointments.

Usage:
  python3 server.py          # opens http://localhost:8765 in your browser

No third-party packages required.
"""
from __future__ import annotations

import io
import json
import os
import queue
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Dict
from urllib import parse

# Import core logic from fetch_appointments
from fetch_appointments import (
    login,
    fetch_fulfilled_in_range,
    write_csv,
    prompt_date_range,
)
import datetime

PORT = 8765

# Active jobs: job_id -> {"queue": Queue, "csv_path": str|None, "done": bool}
_jobs: Dict[str, Any] = {}
_jobs_lock = threading.Lock()

# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------

HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>DocOnline Appointments Exporter</title>
<style>
  *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #f0f4f8; min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: 24px; }
  .card { background: #fff; border-radius: 12px; box-shadow: 0 4px 24px rgba(0,0,0,.08); width: 100%; max-width: 520px; padding: 36px 40px; }
  h1 { font-size: 1.4rem; font-weight: 700; color: #1a202c; margin-bottom: 6px; }
  .subtitle { font-size: .85rem; color: #718096; margin-bottom: 28px; }
  .section-title { font-size: .7rem; font-weight: 700; text-transform: uppercase; letter-spacing: .08em; color: #a0aec0; margin: 20px 0 10px; }
  .field { margin-bottom: 14px; }
  label { display: block; font-size: .82rem; font-weight: 600; color: #4a5568; margin-bottom: 5px; }
  input { width: 100%; padding: 9px 12px; border: 1.5px solid #e2e8f0; border-radius: 7px; font-size: .9rem; color: #2d3748; outline: none; transition: border-color .15s; }
  input:focus { border-color: #4299e1; }
  .row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  button[type=submit] { margin-top: 22px; width: 100%; padding: 11px; background: #3182ce; color: #fff; border: none; border-radius: 8px; font-size: .95rem; font-weight: 600; cursor: pointer; transition: background .15s; }
  button[type=submit]:hover { background: #2b6cb0; }
  button[type=submit]:disabled { background: #90cdf4; cursor: not-allowed; }
  #progress-wrap { margin-top: 24px; display: none; }
  #progress-wrap h2 { font-size: .82rem; font-weight: 700; text-transform: uppercase; letter-spacing: .06em; color: #718096; margin-bottom: 8px; }
  #log { background: #1a202c; color: #e2e8f0; border-radius: 8px; padding: 14px 16px; font-family: "SF Mono", Menlo, monospace; font-size: .78rem; line-height: 1.6; height: 220px; overflow-y: auto; white-space: pre-wrap; word-break: break-all; }
  .log-info  { color: #90cdf4; }
  .log-warn  { color: #f6e05e; }
  .log-error { color: #fc8181; }
  .log-done  { color: #68d391; font-weight: 700; }
  #download-wrap { margin-top: 18px; display: none; text-align: center; }
  #download-btn { display: inline-block; padding: 10px 28px; background: #38a169; color: #fff; border-radius: 8px; font-size: .9rem; font-weight: 600; text-decoration: none; transition: background .15s; }
  #download-btn:hover { background: #2f855a; }
  #error-msg { color: #e53e3e; font-size: .84rem; margin-top: 10px; display: none; }
</style>
</head>
<body>
<div class="card">
  <h1>DocOnline Appointments</h1>
  <p class="subtitle">Export fulfilled appointments to CSV</p>

  <form id="form">
    <div class="section-title">Login</div>
    <div class="field">
      <label for="email">Email</label>
      <input type="email" id="email" name="email" placeholder="doctor@example.com" required autocomplete="username">
    </div>
    <div class="field">
      <label for="password">Password</label>
      <input type="password" id="password" name="password" placeholder="••••••••" required autocomplete="current-password">
    </div>

    <div class="section-title">Date Range</div>
    <div class="row">
      <div class="field">
        <label for="start_date">Start Date</label>
        <input type="date" id="start_date" name="start_date" required>
      </div>
      <div class="field">
        <label for="end_date">End Date</label>
        <input type="date" id="end_date" name="end_date" required>
      </div>
    </div>

    <div id="error-msg"></div>
    <button type="submit" id="submit-btn">Fetch Appointments</button>
  </form>

  <div id="progress-wrap">
    <h2>Progress</h2>
    <div id="log"></div>
  </div>

  <div id="download-wrap">
    <a id="download-btn" href="#">⬇ Download CSV</a>
  </div>
</div>

<script>
const form = document.getElementById('form');
const submitBtn = document.getElementById('submit-btn');
const progressWrap = document.getElementById('progress-wrap');
const logEl = document.getElementById('log');
const downloadWrap = document.getElementById('download-wrap');
const downloadBtn = document.getElementById('download-btn');
const errorMsg = document.getElementById('error-msg');

// Default date range: last 7 days
const today = new Date();
const weekAgo = new Date(today); weekAgo.setDate(today.getDate() - 7);
document.getElementById('end_date').value = today.toISOString().slice(0, 10);
document.getElementById('start_date').value = weekAgo.toISOString().slice(0, 10);

function appendLog(text, cls) {
  const span = document.createElement('span');
  if (cls) span.className = cls;
  span.textContent = text + '\\n';
  logEl.appendChild(span);
  logEl.scrollTop = logEl.scrollHeight;
}

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  errorMsg.style.display = 'none';

  const start = document.getElementById('start_date').value;
  const end   = document.getElementById('end_date').value;
  if (end < start) {
    errorMsg.textContent = 'End date must be on or after start date.';
    errorMsg.style.display = 'block';
    return;
  }

  submitBtn.disabled = true;
  submitBtn.textContent = 'Working…';
  progressWrap.style.display = 'block';
  downloadWrap.style.display = 'none';
  logEl.innerHTML = '';

  const payload = {
    email:      document.getElementById('email').value,
    password:   document.getElementById('password').value,
    start_date: start,
    end_date:   end,
  };

  // Start job
  const startResp = await fetch('/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const { job_id } = await startResp.json();

  // Stream progress via SSE
  const es = new EventSource('/progress?job_id=' + job_id);
  es.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === 'log') {
      const cls = msg.level === 'ERROR' ? 'log-error' : msg.level === 'WARNING' ? 'log-warn' : 'log-info';
      appendLog(msg.text, cls);
    } else if (msg.type === 'done') {
      appendLog('\\n✓ Done — ' + msg.count + ' records written to ' + msg.filename, 'log-done');
      downloadBtn.href = '/download?job_id=' + job_id;
      downloadBtn.download = msg.filename;
      downloadWrap.style.display = 'block';
      submitBtn.disabled = false;
      submitBtn.textContent = 'Fetch Appointments';
      es.close();
    } else if (msg.type === 'error') {
      appendLog('\\n✗ ' + msg.text, 'log-error');
      submitBtn.disabled = false;
      submitBtn.textContent = 'Fetch Appointments';
      es.close();
    }
  };
});
</script>
</body>
</html>
"""

# ---------------------------------------------------------------------------
# Job runner (runs in a background thread)
# ---------------------------------------------------------------------------

def run_job(job_id: str, email: str, password: str, start: datetime.date, end: datetime.date) -> None:
    q: queue.Queue = _jobs[job_id]["queue"]

    def log(msg: str, level: str = "INFO") -> None:
        q.put({"type": "log", "level": level, "text": msg})

    # Monkey-patch logging to forward to our queue
    import logging as _logging

    class QueueHandler(_logging.Handler):
        def emit(self, record: _logging.LogRecord) -> None:
            level = record.levelname  # INFO / WARNING / ERROR
            log(self.format(record), level)

    root = _logging.getLogger()
    handler = QueueHandler()
    handler.setFormatter(_logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
    root.addHandler(handler)

    try:
        log(f"Logging in as {email}…")
        auth_headers = login(email, password)
        log(f"Fetching fulfilled appointments from {start.strftime('%d-%m-%Y')} to {end.strftime('%d-%m-%Y')}…")
        records = fetch_fulfilled_in_range(auth_headers, start, end)

        if not records:
            q.put({"type": "error", "text": "No fulfilled appointments found in that date range."})
            return

        filename = f"appointments_{start.strftime('%d%m%Y')}_{end.strftime('%d%m%Y')}.csv"
        csv_path = os.path.join(os.path.dirname(__file__), filename)
        log(f"Fetching details for {len(records)} records…")
        write_csv(records, csv_path, auth_headers)

        with _jobs_lock:
            _jobs[job_id]["csv_path"] = csv_path
            _jobs[job_id]["done"] = True

        q.put({"type": "done", "count": len(records), "filename": filename})

    except SystemExit as e:
        q.put({"type": "error", "text": f"Process exited with code {e.code}"})
    except Exception as e:
        q.put({"type": "error", "text": str(e)})
    finally:
        root.removeHandler(handler)


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # silence default access log
        pass

    def send_headers(self, status: int, content_type: str, extra: Dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()

    def do_GET(self) -> None:
        parsed = parse.urlparse(self.path)
        path = parsed.path
        qs = dict(parse.parse_qsl(parsed.query))

        if path == "/" or path == "":
            self.send_headers(200, "text/html; charset=utf-8")
            self.wfile.write(HTML.encode())

        elif path == "/progress":
            job_id = qs.get("job_id", "")
            with _jobs_lock:
                job = _jobs.get(job_id)
            if not job:
                self.send_headers(404, "text/plain")
                self.wfile.write(b"Job not found")
                return

            self.send_headers(200, "text/event-stream", {
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            })

            q: queue.Queue = job["queue"]
            while True:
                try:
                    msg = q.get(timeout=30)
                    data = json.dumps(msg)
                    self.wfile.write(f"data: {data}\n\n".encode())
                    self.wfile.flush()
                    if msg["type"] in ("done", "error"):
                        break
                except queue.Empty:
                    # Send a keep-alive comment
                    self.wfile.write(b": keep-alive\n\n")
                    self.wfile.flush()

        elif path == "/download":
            job_id = qs.get("job_id", "")
            with _jobs_lock:
                job = _jobs.get(job_id)
            if not job or not job.get("csv_path"):
                self.send_headers(404, "text/plain")
                self.wfile.write(b"File not ready")
                return
            csv_path = job["csv_path"]
            filename = os.path.basename(csv_path)
            try:
                with open(csv_path, "rb") as f:
                    data = f.read()
                self.send_headers(200, "text/csv; charset=utf-8", {
                    "Content-Disposition": f'attachment; filename="{filename}"',
                    "Content-Length": str(len(data)),
                })
                self.wfile.write(data)
            except OSError:
                self.send_headers(500, "text/plain")
                self.wfile.write(b"Could not read file")

        else:
            self.send_headers(404, "text/plain")
            self.wfile.write(b"Not found")

    def do_POST(self) -> None:
        if self.path == "/start":
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length).decode())

            email = body.get("email", "").strip()
            password = body.get("password", "")
            start_str = body.get("start_date", "")
            end_str = body.get("end_date", "")

            try:
                start = datetime.date.fromisoformat(start_str)
                end = datetime.date.fromisoformat(end_str)
            except ValueError:
                self.send_headers(400, "application/json")
                self.wfile.write(json.dumps({"error": "Invalid date format"}).encode())
                return

            job_id = f"{int(time.time() * 1000)}"
            with _jobs_lock:
                _jobs[job_id] = {"queue": queue.Queue(), "csv_path": None, "done": False}

            threading.Thread(
                target=run_job,
                args=(job_id, email, password, start, end),
                daemon=True,
            ).start()

            self.send_headers(200, "application/json")
            self.wfile.write(json.dumps({"job_id": job_id}).encode())
        else:
            self.send_headers(404, "text/plain")
            self.wfile.write(b"Not found")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    server = HTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://localhost:{PORT}"
    print(f"Starting local server at {url}")
    print("Press Ctrl+C to stop.\n")
    threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")


if __name__ == "__main__":
    main()
