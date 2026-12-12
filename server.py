#!/usr/bin/env python3
"""Sentinel dashboard + API. Stdlib only: `python3 server.py` (PORT env, default 8080)."""
import json, os, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from agent.core import Sentinel, Store

ROOT = Path(__file__).parent
store = Store(os.environ.get("SENTINEL_STATE", ROOT / "state.json"))
sentinel = Sentinel(store)
_flaky = {"n": 0}

def seed(port):
    if not store.data["targets"]:
        sentinel.add_target("Sentinel self-health", f"http://127.0.0.1:{port}/health")
        sentinel.add_target("Demo flaky service", f"http://127.0.0.1:{port}/demo/flaky")

DASHBOARD = """<!doctype html><meta charset=utf-8><title>Sentinel — Autonomous Ops Agent</title>
<style>body{font-family:system-ui;background:#0b1020;color:#e6e9f5;margin:0;padding:24px}
.card{background:#151b33;border:1px solid #26305a;border-radius:12px;padding:16px;margin:12px 0}
button,input{background:#1d2650;color:#fff;border:1px solid #3a4780;border-radius:8px;padding:8px 12px}
.ok{color:#4ade80}.bad{color:#f87171}small{color:#9aa5c7}li{margin:4px 0}</style>
<h1>🛡️ Sentinel — Autonomous Multi-Agent Ops</h1>
<p>Researcher → Monitor → Planner → Guardian → Executor. Every decision traced &amp; guard-railed.</p>
<div class=card><button onclick="run()">▶ Run autonomous cycle</button>
<input id=n placeholder="Target name"><input id=u placeholder="https://example.com" size=32>
<button onclick="add()">Add target</button> <span id=msg></span></div>
<div class=card><h3>Targets &amp; latest probes</h3><ul id=targets></ul></div>
<div class=card><h3>Incidents</h3><ul id=inc></ul></div>
<div class=card><h3>Agent trace (latest)</h3><ul id=trace></ul></div>
<script>
async function j(u,o){return (await fetch(u,o)).json()}
async function refresh(){const s=await j('/api/state');
 targets.innerHTML=s.targets.map(t=>{const p=[...s.probes].reverse().find(x=>x.target_id==t.id);
  return `<li><b>${t.name}</b> <small>${t.url}</small> — ${p?`<span class=${p.ok?'ok':'bad'}>${p.ok?'UP':'DOWN'} ${p.status??''} ${p.latency_ms}ms</span>`:'not probed yet'}</li>`}).join('');
 inc.innerHTML=s.incidents.slice(-8).reverse().map(i=>`<li>${i.closed?'✅ resolved':'🔴 OPEN'} [${i.severity}] ${i.reason}</li>`).join('')||'<li>none</li>';
 trace.innerHTML=s.traces.slice(-15).reverse().map(t=>`<li><b>${t.agent}</b> — ${t.summary}</li>`).join('');}
async function run(){msg.textContent='running…';await j('/api/run',{method:'POST'});msg.textContent='cycle done';refresh()}
async function add(){await j('/api/targets',{method:'POST',headers:{'Content-Type':'application/json'},
 body:JSON.stringify({name:n.value,url:u.value})});refresh()}
refresh();setInterval(refresh,5000);
</script>"""

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else (json.dumps(body) if ctype == "application/json" else body).encode()
        self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        if self.path == "/": return self._send(200, DASHBOARD, "text/html; charset=utf-8")
        if self.path == "/health": return self._send(200, {"ok": True, "ts": time.time()})
        if self.path == "/demo/flaky":  # deterministic demo: fails 2 of every 5 hits
            _flaky["n"] += 1
            return self._send(500 if _flaky["n"] % 5 in (3, 4) else 200, {"hit": _flaky["n"]})
        if self.path == "/api/state":
            d = store.data
            return self._send(200, {k: d[k][-100:] for k in d})
        if self.path == "/api/traces": return self._send(200, store.data["traces"][-100:])
        return self._send(404, {"error": "not found"})
    def do_POST(self):
        body = {}
        try: body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        except Exception: pass
        if self.path == "/api/run": return self._send(200, sentinel.run_cycle())
        if self.path == "/api/targets":
            try:
                t = sentinel.add_target(str(body.get("name", "")), str(body.get("url", "")),
                                        float(body.get("latency_budget_ms", 1500)))
                return self._send(201, {"id": t.id, "name": t.name, "url": t.url})
            except (ValueError, TypeError) as e: return self._send(400, {"error": str(e)})
        return self._send(404, {"error": "not found"})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080")); seed(port)
    interval = float(os.environ.get("SENTINEL_INTERVAL_S", "60"))
    if interval > 0: sentinel.start_loop(interval)
    print(f"Sentinel on http://0.0.0.0:{port} (autonomous cycle every {interval}s)")
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
