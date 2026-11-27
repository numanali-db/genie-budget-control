from __future__ import annotations

import os
import threading
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import data
from .engine import Engine
from .integrations import Budgets

app = FastAPI(title="Genie Budget Control")
engine = Engine()
LLM_ENDPOINT = os.environ.get("LLM_ENDPOINT", "databricks-claude-sonnet-4-5")
DIST = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "dist")


def _ticker() -> None:
    while True:
        time.sleep(2)
        try:
            engine.tick()
        except Exception as e:  # keep ticking through transient DB blips
            print("tick failed:", e)


threading.Thread(target=_ticker, daemon=True).start()


def actor(req: Request) -> str:
    return req.headers.get("x-forwarded-email") or "genie-admin@northwind-demo.com"


def guard(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except (ValueError, KeyError, IndexError) as e:
        raise HTTPException(400, str(e))


class IncreaseReq(BaseModel):
    user_key: str
    to_tier: str
    duration: str = "this_month"
    reason: str = ""


class Decision(BaseModel):
    approve: bool
    note: str = ""


class Move(BaseModel):
    user_key: str
    to_tier: str
    reason: str = ""


class Policy(BaseModel):
    tiers: dict[str, float] | None = None
    shared_pool: float | None = None


class SimCtl(BaseModel):
    running: bool | None = None
    speed: float | None = None


@app.get("/api/overview")
def overview():
    return engine.overview()


@app.get("/api/users/{key}")
def user(key: str):
    if key not in engine.people:
        raise HTTPException(404, "unknown user")
    out = engine.user_view(key)
    out["daily"] = [{"date": d, "spend": round(v, 2)} for d, v in sorted(engine.people[key].daily.items())]
    out["requests"] = [r for r in engine.list_requests() if r["user_key"] == key]
    out["recommendation"] = engine.recommend_one(key)
    return out


@app.post("/api/users/{key}/ask")
def ask(key: str):
    return guard(engine.ask_genie, key)


@app.post("/api/requests")
def create_request(body: IncreaseReq):
    return guard(engine.create_request, body.user_key, body.to_tier, body.duration, body.reason)


@app.get("/api/requests")
def list_requests(status: str | None = None):
    return engine.list_requests(status)


@app.post("/api/requests/{rid}/decision")
def decide(rid: str, body: Decision, req: Request):
    return guard(engine.decide, rid, body.approve, actor(req), body.note)


@app.get("/api/recommendations")
def recommendations():
    return {"items": engine.recommendations(), "calibration": engine.calibration()}


@app.post("/api/recommendations/apply")
def apply_rec(body: Move, req: Request):
    calls = guard(engine.set_tier, body.user_key, body.to_tier, actor(req), why=body.reason or "usage recommendation")
    return {"api_calls": [c.as_dict() for c in calls], "user": engine.user_view(body.user_key)}


@app.post("/api/recommendations/{key}/explain")
def explain(key: str):
    rec = engine.recommend_one(key)
    if not rec:
        raise HTTPException(404, "no recommendation for this user")
    p = engine.people[key]
    prompt = (
        "You are a Databricks platform admin assistant. In 2-3 short sentences, explain to an admin why "
        f"{p.name} ({p.title}, {p.dept}) should move from the {rec['from_tier']} to the {rec['to_tier']} Genie "
        f"budget tier. Monthly Genie spend Jul-Sep: {rec['history']}; projected this month: ${rec['projection']}. "
        f"Tier limits: {engine.config['tiers']}. Evidence: {rec['evidence']}. Be concrete, no preamble."
    )
    try:
        from databricks.sdk import WorkspaceClient
        w = WorkspaceClient()
        r = w.api_client.do("POST", f"/serving-endpoints/{LLM_ENDPOINT}/invocations",
                            body={"messages": [{"role": "user", "content": prompt}], "max_tokens": 220})
        return {"text": r["choices"][0]["message"]["content"], "source": LLM_ENDPOINT}
    except Exception as e:
        verb = "move up to" if rec["kind"] == "upgrade" else "step down to"
        return {"text": f"{p.name} should {verb} {rec['to_tier']}: " + "; ".join(rec["evidence"]) + ".",
                "source": f"rule-based (LLM unavailable: {type(e).__name__})"}


@app.get("/api/policy")
def policy():
    return {"config": engine.config, "payloads": engine.budgets.payloads(engine.config), "mode": engine.budgets.mode,
            "keys": Budgets.KEYS, "tiers": {t: data.TIERS[t] for t in data.TIER_ORDER},
            "group_ids": {t: engine.identity.group_id(t) for t in data.TIER_ORDER}}


@app.post("/api/policy")
def update_policy(body: Policy, req: Request):
    calls = guard(engine.update_policy, body.tiers, body.shared_pool, actor(req))
    return {"api_calls": [c.as_dict() for c in calls], "config": engine.config}


@app.get("/api/audit")
def audit():
    return engine.audit_log()


@app.post("/api/sim")
def sim(body: SimCtl):
    with engine.lock:
        if body.running is not None:
            engine.sim["running"] = body.running
        if body.speed is not None:
            engine.sim["speed"] = max(0.25, min(8.0, body.speed))
        engine.save("sim")
    return engine.sim


@app.post("/api/sim/month-end")
def month_end(req: Request):
    return engine.month_end(actor(req))


@app.post("/api/reset")
def reset():
    engine.reset()
    return {"ok": True}


@app.get("/api/sql")
def production_sql():
    """The query the app would run against real system tables instead of the seed table."""
    return {"sql": PRODUCTION_SQL}


PRODUCTION_SQL = """-- Per-user Genie list-price spend by month (replaces the synthetic seed table)
SELECT
  u.identity_metadata.run_as                      AS user_email,
  date_trunc('MONTH', u.usage_date)               AS month,
  SUM(u.usage_quantity * lp.pricing.effective_list.default) AS list_cost_usd
FROM system.billing.usage u
JOIN system.billing.list_prices lp
  ON u.sku_name = lp.sku_name AND u.cloud = lp.cloud
 AND u.usage_start_time >= lp.price_start_time
 AND (lp.price_end_time IS NULL OR u.usage_start_time < lp.price_end_time)
WHERE u.custom_tags['databricks-product'] = 'genie'
  AND u.sku_name <> 'GENIE_FREE_USAGE'          -- free Genie One / Agents usage doesn't count
  AND u.usage_date >= add_months(date_trunc('MONTH', current_date()), -3)
GROUP BY ALL
ORDER BY month, list_cost_usd DESC"""


if os.path.isdir(DIST):
    app.mount("/assets", StaticFiles(directory=os.path.join(DIST, "assets")), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = os.path.join(DIST, path)
        return FileResponse(f if path and os.path.isfile(f) else os.path.join(DIST, "index.html"))
