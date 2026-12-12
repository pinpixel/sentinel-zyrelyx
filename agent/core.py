"""Sentinel — autonomous multi-agent operations loop (stdlib only).

Agents: Researcher (trend/anomaly analysis) -> Monitor (probes) ->
Planner (policy decisions) -> Guardian (safety gate) -> Executor (safe actions).
Every step is traced and persisted; no secret is required to run.
"""
from __future__ import annotations
import json, math, os, statistics, threading, time, urllib.request, urllib.error
from dataclasses import dataclass, field, asdict
from pathlib import Path

def now() -> float: return time.time()

@dataclass
class Target:
    id: str; name: str; url: str; expected_status: int = 200
    latency_budget_ms: float = 1500.0; enabled: bool = True

@dataclass
class Probe:
    target_id: str; ts: float; ok: bool; status: int | None
    latency_ms: float; error: str = ""

class Store:
    """JSON persistence with atomic replace; safe for single-instance deploys."""
    def __init__(self, path: str | Path):
        self.path = Path(path); self.lock = threading.Lock()
        self.data = {"targets": [], "probes": [], "incidents": [], "traces": [], "actions": []}
        if self.path.exists():
            try: self.data.update(json.loads(self.path.read_text()))
            except Exception: pass
    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1)); tmp.replace(self.path)
    def add(self, key, item, cap=2000):
        with self.lock:
            self.data[key].append(item); self.data[key] = self.data[key][-cap:]; self.save()

class MonitorAgent:
    name = "monitor"
    def probe(self, t: Target) -> Probe:
        start = time.perf_counter()
        try:
            req = urllib.request.Request(t.url, headers={"User-Agent": "SentinelAgent/1.0"})
            with urllib.request.urlopen(req, timeout=5) as r:
                r.read(2048); status = r.status
            ms = (time.perf_counter() - start) * 1000
            return Probe(t.id, now(), status == t.expected_status, status, round(ms, 1))
        except urllib.error.HTTPError as e:
            ms = (time.perf_counter() - start) * 1000
            return Probe(t.id, now(), e.code == t.expected_status, e.code, round(ms, 1), f"HTTP {e.code}")
        except Exception as e:  # DNS, timeout, refused — recorded, never raised
            ms = (time.perf_counter() - start) * 1000
            return Probe(t.id, now(), False, None, round(ms, 1), type(e).__name__)

class ResearcherAgent:
    """Turns probe history into evidence: error rate, p95, trend, anomaly score."""
    name = "researcher"
    def analyze(self, probes: list[dict], budget_ms: float) -> dict:
        if not probes:
            return {"samples": 0, "error_rate": 0.0, "p95_ms": 0.0, "trend": "no-data", "anomaly": 0.0}
        recent = probes[-20:]
        err = sum(1 for p in recent if not p["ok"]) / len(recent)
        lat = sorted(p["latency_ms"] for p in recent)
        p95 = lat[min(len(lat) - 1, math.ceil(0.95 * len(lat)) - 1)]
        half = max(1, len(recent) // 2)
        early = statistics.mean(p["latency_ms"] for p in recent[:half])
        late = statistics.mean(p["latency_ms"] for p in recent[-half:])
        trend = "degrading" if late > early * 1.5 + 50 else "improving" if late < early * 0.66 else "stable"
        anomaly = round(min(1.0, err * 0.7 + max(0.0, p95 / max(budget_ms, 1) - 1) * 0.3), 3)
        return {"samples": len(recent), "error_rate": round(err, 3), "p95_ms": round(p95, 1),
                "trend": trend, "anomaly": anomaly}

class PlannerAgent:
    """Deterministic policy planner — auditable decisions, no black box."""
    name = "planner"
    def decide(self, target: Target, probe: Probe, research: dict, open_incident: bool) -> list[dict]:
        acts = []
        if not probe.ok and not open_incident:
            acts.append({"type": "open_incident", "severity": "high",
                         "reason": f"probe failed ({probe.error or probe.status})"})
        if not probe.ok and research["error_rate"] >= 0.5:
            acts.append({"type": "escalate", "severity": "critical",
                         "reason": f"error_rate={research['error_rate']} over {research['samples']} samples"})
        if probe.ok and probe.latency_ms > target.latency_budget_ms:
            acts.append({"type": "recommend_scale", "severity": "medium",
                         "reason": f"latency {probe.latency_ms}ms > budget {target.latency_budget_ms}ms, trend={research['trend']}"})
        if probe.ok and open_incident and research["error_rate"] < 0.2:
            acts.append({"type": "resolve_incident", "severity": "info",
                         "reason": "probe healthy and error rate recovered"})
        if not acts:
            acts.append({"type": "observe", "severity": "info", "reason": "within policy bounds"})
        return acts

class GuardianAgent:
    """Safety gate: only allow-listed, non-destructive actions may execute.
    External notification requires explicit env opt-in + https allow-list host."""
    name = "guardian"
    ALLOWED = {"open_incident", "escalate", "recommend_scale", "resolve_incident", "observe", "notify"}
    def check(self, action: dict) -> tuple[bool, str]:
        if action["type"] not in self.ALLOWED:
            return False, f"action {action['type']} not allow-listed"
        if action["type"] == "notify":
            url = os.environ.get("SENTINEL_WEBHOOK_URL", "")
            hosts = [h.strip() for h in os.environ.get("SENTINEL_WEBHOOK_HOSTS", "").split(",") if h.strip()]
            if not url.startswith("https://") or not any(f"//{h}/" in url or url.endswith(h) for h in hosts):
                return False, "webhook not configured/allow-listed; notification suppressed"
        return True, "within guardrails"

class ExecutorAgent:
    name = "executor"
    def __init__(self, store: Store): self.store = store
    def execute(self, target: Target, action: dict) -> dict:
        rec = {"ts": now(), "target_id": target.id, **action, "executed": True}
        if action["type"] == "open_incident":
            self.store.add("incidents", {"id": f"inc-{int(now()*1000)}", "target_id": target.id,
                "opened": now(), "closed": None, "severity": action["severity"], "reason": action["reason"]})
        elif action["type"] == "resolve_incident":
            with self.store.lock:
                for inc in reversed(self.store.data["incidents"]):
                    if inc["target_id"] == target.id and inc["closed"] is None:
                        inc["closed"] = now(); break
                self.store.save()
        elif action["type"] == "notify":  # only reached if Guardian approved
            req = urllib.request.Request(os.environ["SENTINEL_WEBHOOK_URL"],
                data=json.dumps(rec).encode(), headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=5).read(512)
        self.store.add("actions", rec)
        return rec

class Sentinel:
    def __init__(self, store: Store):
        self.store, self.monitor, self.researcher = store, MonitorAgent(), ResearcherAgent()
        self.planner, self.guardian, self.executor = PlannerAgent(), GuardianAgent(), ExecutorAgent(store)
        self._stop = threading.Event()
    def targets(self) -> list[Target]:
        return [Target(**t) for t in self.store.data["targets"]]
    def add_target(self, name: str, url: str, budget: float = 1500.0) -> Target:
        if not url.startswith(("http://", "https://")): raise ValueError("url must be http(s)")
        t = Target(id=f"t-{int(now()*1000)}", name=name[:80] or url, url=url, latency_budget_ms=budget)
        self.store.add("targets", asdict(t)); return t
    def _trace(self, cycle, agent, target_id, summary, detail):
        self.store.add("traces", {"cycle": cycle, "ts": now(), "agent": agent,
                                  "target_id": target_id, "summary": summary, "detail": detail})
    def run_cycle(self) -> dict:
        cycle = f"c-{int(now()*1000)}"; results = []
        for t in self.targets():
            if not t.enabled: continue
            history = [p for p in self.store.data["probes"] if p["target_id"] == t.id]
            research = self.researcher.analyze(history, t.latency_budget_ms)
            self._trace(cycle, "researcher", t.id, f"anomaly={research['anomaly']} trend={research['trend']}", research)
            probe = self.monitor.probe(t)
            self.store.add("probes", asdict(probe))
            self._trace(cycle, "monitor", t.id, f"ok={probe.ok} status={probe.status} {probe.latency_ms}ms", asdict(probe))
            research = self.researcher.analyze(history + [asdict(probe)], t.latency_budget_ms)
            open_inc = any(i["target_id"] == t.id and i["closed"] is None for i in self.store.data["incidents"])
            for action in self.planner.decide(t, probe, research, open_inc):
                self._trace(cycle, "planner", t.id, f"{action['type']}: {action['reason']}", action)
                allowed, why = self.guardian.check(action)
                self._trace(cycle, "guardian", t.id, f"{'allow' if allowed else 'block'} {action['type']} — {why}", {})
                if allowed:
                    rec = self.executor.execute(t, action)
                    self._trace(cycle, "executor", t.id, f"executed {action['type']}", rec)
                    results.append(rec)
                if action["type"] == "escalate":  # planner may request notify; guardian decides
                    note = {"type": "notify", "severity": "critical", "reason": action["reason"]}
                    allowed, why = self.guardian.check(note)
                    self._trace(cycle, "guardian", t.id, f"{'allow' if allowed else 'block'} notify — {why}", {})
                    if allowed: results.append(self.executor.execute(t, note))
        return {"cycle": cycle, "actions": results}
    def loop(self, interval_s: float):
        while not self._stop.wait(interval_s):
            try: self.run_cycle()
            except Exception as e: self._trace("loop", "guardian", "-", f"cycle error contained: {type(e).__name__}", {})
    def start_loop(self, interval_s: float):
        threading.Thread(target=self.loop, args=(interval_s,), daemon=True).start()
