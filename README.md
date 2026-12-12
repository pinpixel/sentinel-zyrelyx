# Sentinel — Autonomous Multi-Agent Operations

An autonomous agent system that watches real services and acts on its own —
researching history, probing targets, deciding by policy, passing a safety
guardian, and executing only allow-listed actions. Every step is traced.

Built for the Zyrelyx Global AI Hackathon. **Zero dependencies** (Python 3.11+
stdlib only), no API key required, deploys anywhere a container runs.

## The loop (5 agents, one cycle)
1. **Researcher** — error rate, p95 latency, trend (stable/degrading/improving),
   anomaly score from probe history.
2. **Monitor** — real HTTP probes (status, latency, error class), timeouts contained.
3. **Planner** — deterministic, auditable policy: open/escalate/resolve incident,
   recommend scaling, or observe — always with a stated reason.
4. **Guardian** — safety gate: only allow-listed, non-destructive actions execute;
   external webhook notification is suppressed unless explicitly configured with
   an https allow-listed host (`SENTINEL_WEBHOOK_URL` + `SENTINEL_WEBHOOK_HOSTS`).
5. **Executor** — performs approved actions, persists incidents/actions/traces.

Cycles run autonomously on an interval (`SENTINEL_INTERVAL_S`, default 60s)
or on demand from the dashboard / `POST /api/run`.

## Run
```bash
python3 server.py            # dashboard http://localhost:8080
python3 -m unittest discover -s tests -v
docker build -t sentinel . && docker run -p 8080:8080 sentinel
```
Seeded demo: a self-health target plus a deterministic flaky service
(`/demo/flaky`, fails 2 of 5 hits) so judges see incident open → escalate →
auto-resolve without any external setup.

## API
| Route | Purpose |
|---|---|
| `GET /` | live dashboard |
| `GET /health` | health check |
| `GET /api/state` | targets, probes, incidents, traces, actions |
| `POST /api/run` | run one autonomous cycle now |
| `POST /api/targets` | `{"name","url","latency_budget_ms"}` add a monitored service |

## Design choices
- **Deterministic planner over black box**: decisions are reproducible and
  explainable from traces — critical for ops automation trust.
- **Guardrails first**: no destructive action type exists in the allow-list;
  a compromised planner still cannot delete or exfiltrate.
- **Failure containment**: probe/DNS/timeout errors are data, never crashes;
  state persists atomically (tmp-file replace).
- **Optional LLM seam**: `PlannerAgent.decide` is the single integration point
  for an LLM advisor; the policy layer remains the authority.

## Architecture
`agent/core.py` (5 agents + store + orchestrator) · `server.py` (dashboard/API)
· `tests/` · `Dockerfile` · `render.yaml` (one-click free deploy)
