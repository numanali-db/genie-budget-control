"""Demo state machine: live spend, enforcement, requests, recommendations."""
from __future__ import annotations

import calendar
import os
import random
import statistics
import threading
import uuid
from datetime import datetime, timezone

from . import data
from .data import PEOPLE, SHARED_POOL_LIMIT, TIER_ORDER, TIERS
from .integrations import ApiCall, Budgets, Identity
from .store import Store

PREV_MONTHS = ["2026-07", "2026-08", "2026-09"]
CUR_MONTH = data.TODAY.isoformat()[:7]
HOURS_PER_TICK = 0.75  # each 2s tick advances the simulated clock by 45 minutes


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class Engine:
    def __init__(self) -> None:
        self.store = Store()
        self.identity = Identity()
        self.budgets = Budgets(self.identity)
        self.lock = threading.RLock()
        self.rng = random.Random(7)
        self.people = {p.key: p for p in PEOPLE}
        self.usage_source = self.load_usage()
        self.load()

    def load_usage(self) -> str:
        """Read per-user daily spend from the UC table when configured; else keep the in-app seed."""
        table, wh = os.environ.get("USAGE_TABLE"), os.environ.get("DATABRICKS_WAREHOUSE_ID")
        if not (table and wh):
            return "in-app seed"
        try:
            from databricks.sdk import WorkspaceClient
            r = WorkspaceClient().statement_execution.execute_statement(
                warehouse_id=wh, wait_timeout="50s",
                statement=f"SELECT split(user_email, '@')[0], CAST(usage_date AS STRING), SUM(list_cost_usd) "
                          f"FROM {table} WHERE custom_tags['databricks-product'] = 'genie' GROUP BY ALL")
            rows = r.result.data_array or []
            for p in self.people.values():
                p.daily = {}
            for key, d, v in rows:
                if key in self.people:
                    self.people[key].daily[d] = float(v)
            return f"{table} ({len(rows)} rows)"
        except Exception as e:
            print("UC usage load failed, using in-app seed:", e)
            return "in-app seed (UC read failed)"

    # ------------------------------------------------------------------ state
    def default_config(self) -> dict:
        return {"tiers": {t: TIERS[t]["limit"] for t in TIER_ORDER}, "shared_pool": SHARED_POOL_LIMIT}

    def load(self) -> None:
        s = self.store
        self.config = s.get_json("config") or self.default_config()
        self.mtd = s.get_json("mtd") or {k: data.mtd(p) for k, p in self.people.items()}
        self.tier = s.get_json("tiers") or {k: p.tier for k, p in self.people.items()}
        self.temp = s.get_json("temp_grants") or {}  # user_key -> tier to revert to at month end
        self.sim = s.get_json("sim") or {"running": False, "hours": 0.0, "speed": 1.0}
        live = self.identity.read_memberships()
        if live:  # workspace groups win over anything we cached
            self.tier.update(live)

    def save(self, *keys: str) -> None:
        for k in keys or ("config", "mtd", "tiers", "temp_grants", "sim"):
            self.store.put_json(k, {"config": self.config, "mtd": self.mtd, "tiers": self.tier,
                                    "temp_grants": self.temp, "sim": self.sim}[k])

    def reset(self) -> None:
        with self.lock:
            self.store.reset()
            self.load()
            calls = []
            for k, p in self.people.items():  # live mode: put workspace groups back to the story's start
                if self.tier[k] != p.tier:
                    calls += self.identity.move(k, self.tier[k], p.tier)
                    self.tier[k] = p.tier
            self.save()
            self.audit("system", "reset", "Demo reset to start-of-story state", self.identity.mode, calls)

    # ------------------------------------------------------------ enforcement
    def limit(self, key: str) -> float:
        return float(self.config["tiers"][self.tier[key]])

    def shared_spend(self) -> float:
        return round(sum(self.mtd.values()), 2)

    def status(self, key: str) -> str:
        if self.shared_spend() >= self.config["shared_pool"]:
            return "blocked_shared"
        used, lim = self.mtd[key], self.limit(key)
        if used >= lim:
            return "blocked"
        if used >= lim * data.PER_USER_ALERT_PCT:
            return "warning"
        return "ok"

    def user_view(self, key: str) -> dict:
        p = self.people[key]
        months = data.month_totals(p)
        lim = self.limit(key)
        return {
            "key": key, "name": p.name, "email": p.email, "title": p.title, "dept": p.dept,
            "tier": self.tier[key], "tier_label": TIERS[self.tier[key]]["label"],
            "group": TIERS[self.tier[key]]["group"], "group_url": self.identity.group_url(self.tier[key]),
            "mtd": round(self.mtd[key], 2), "limit": lim, "pct": round(self.mtd[key] / lim, 4) if lim else 0,
            "status": self.status(key), "projection": self.projection(key),
            "history": [{"month": m, "spend": months.get(m, 0.0)} for m in PREV_MONTHS],
            "temporary": key in self.temp,
        }

    def projection(self, key: str) -> float:
        return round(self.mtd[key] / data.elapsed_fraction(self.sim["hours"]), 2)

    # -------------------------------------------------------------- simulation
    def tick(self) -> None:
        """Advance the clock; spend accrues only while a user isn't blocked."""
        with self.lock:
            if not self.sim["running"]:
                return
            hours = HOURS_PER_TICK * self.sim["speed"]
            self.sim["hours"] += hours
            days_in = calendar.monthrange(data.TODAY.year, data.TODAY.month)[1]
            for k, p in self.people.items():
                if self.status(k).startswith("blocked"):
                    continue
                hourly = p.monthly[3] / (days_in * 10)  # ~10 active hours/day
                burn = hourly * hours * p.live_rate * self.rng.uniform(0.4, 1.6)
                self.mtd[k] = round(self.mtd[k] + burn, 4)
            self.save("mtd", "sim")

    def ask_genie(self, key: str) -> dict:
        with self.lock:
            st = self.status(key)
            if st.startswith("blocked"):
                reason = ("the shared Genie pool for this workspace is exhausted" if st == "blocked_shared"
                          else f"you've reached your {TIERS[self.tier[key]]['label']} limit of ${self.limit(key):.0f}/month")
                return {"ok": False, "blocked": True, "message": f"Genie usage is paused: {reason}."}
            cost = round(self.rng.uniform(0.35, 0.95), 2)
            self.mtd[key] = round(self.mtd[key] + cost, 4)
            self.save("mtd")
            return {"ok": True, "cost": cost, "status": self.status(key)}

    # ---------------------------------------------------------------- requests
    def create_request(self, key: str, to_tier: str, duration: str, reason: str, source: str = "user") -> dict:
        with self.lock:
            from_tier = self.tier[key]
            if TIER_ORDER.index(to_tier) <= TIER_ORDER.index(from_tier) and source == "user":
                raise ValueError("Requested tier must be higher than the current tier")
            pending = self.store.query("SELECT id FROM increase_requests WHERE user_key = ? AND status = 'pending'", (key,))
            if pending:
                raise ValueError("There is already a pending request for this user")
            rid = uuid.uuid4().hex[:10]
            self.store.execute(
                "INSERT INTO increase_requests (id, user_key, from_tier, to_tier, duration, reason, status, created_at, source)"
                " VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
                (rid, key, from_tier, to_tier, duration, reason, now(), source))
            self.audit(self.people[key].email, "request",
                       f"{self.people[key].name} requested {TIERS[to_tier]['label']} ({duration})", "simulated", [])
            return self.get_request(rid)

    def get_request(self, rid: str) -> dict:
        r = self.store.query("SELECT * FROM increase_requests WHERE id = ?", (rid,))[0]
        r["user"] = self.user_view(r["user_key"])
        r["recommendation"] = self.recommend_one(r["user_key"])
        return r

    def list_requests(self, status: str | None = None) -> list[dict]:
        sql = "SELECT id FROM increase_requests"
        params: tuple = ()
        if status:
            sql += " WHERE status = ?"
            params = (status,)
        rows = self.store.query(sql + " ORDER BY created_at DESC", params)
        return [self.get_request(r["id"]) for r in rows]

    def decide(self, rid: str, approve: bool, admin: str, note: str = "") -> dict:
        with self.lock:
            r = self.store.query("SELECT * FROM increase_requests WHERE id = ?", (rid,))[0]
            if r["status"] != "pending":
                raise ValueError("Request already decided")
            calls: list[ApiCall] = []
            if approve:
                calls = self.set_tier(r["user_key"], r["to_tier"], admin, temporary=r["duration"] == "this_month",
                                      why=f"approved request {rid}")
            self.store.execute("UPDATE increase_requests SET status = ?, decided_at = ?, decided_by = ?, note = ? WHERE id = ?",
                               ("approved" if approve else "denied", now(), admin, note, rid))
            if not approve:
                self.audit(admin, "deny", f"Denied {self.people[r['user_key']].name}'s request" + (f": {note}" if note else ""),
                           "simulated", [])
            out = self.get_request(rid)
            out["api_calls"] = [c.as_dict() for c in calls]
            return out

    def set_tier(self, key: str, tier: str, actor: str, temporary: bool = False, why: str = "") -> list[ApiCall]:
        with self.lock:
            old = self.tier[key]
            if old == tier:
                return []
            before = self.limit(key)
            calls = self.identity.move(key, old, tier)
            if any(c.status == "error" for c in calls):
                self.audit(actor, "error", f"Group move failed for {self.people[key].name}", self.identity.mode, calls)
                return calls
            if temporary:
                self.temp.setdefault(key, old)
            else:
                self.temp.pop(key, None)
            self.tier[key] = tier
            self.save("tiers", "temp_grants")
            self.audit(actor, "group_move",
                       f"{self.people[key].name}: {TIERS[old]['group']} → {TIERS[tier]['group']} "
                       f"(limit ${before:.0f} → ${self.limit(key):.0f}){' · ' + why if why else ''}",
                       self.identity.mode, calls)
            return calls

    # ------------------------------------------------------------ budget policy
    def update_policy(self, tiers: dict | None, shared_pool: float | None, actor: str) -> list[ApiCall]:
        with self.lock:
            keys = []
            if tiers:
                vals = [float(tiers.get(t, self.config["tiers"][t])) for t in TIER_ORDER]
                if vals != sorted(vals):
                    raise ValueError("Tier limits must increase from Explorer to Power User")
                self.config["tiers"] = dict(zip(TIER_ORDER, vals))
                keys += ["per_user_alert", "per_user_block"]
            if shared_pool is not None:
                self.config["shared_pool"] = float(shared_pool)
                keys += ["shared_alert", "shared_block"]
            calls = self.budgets.apply(self.config, keys)
            if not any(c.status == "error" for c in calls):
                self.save("config")
            summary = ", ".join(f"{TIERS[t]['label']} ${self.config['tiers'][t]:.0f}" for t in TIER_ORDER)
            self.audit(actor, "budget_update", f"Budgets updated · {summary} · shared pool ${self.config['shared_pool']:.0f}",
                       self.budgets.mode, calls)
            return calls

    def month_end(self, actor: str) -> dict:
        """Roll the month: revert temporary grants and reset month-to-date spend."""
        with self.lock:
            reverted = []
            for key, back in list(self.temp.items()):
                self.set_tier(key, back, actor, why="temporary grant expired at month end")
                reverted.append(key)
            self.temp = {}
            self.mtd = {k: 0.0 for k in self.people}
            self.sim["hours"] = 0.0
            self.save()
            self.audit(actor, "month_end", f"Month rolled over · {len(reverted)} temporary grant(s) reverted", "simulated", [])
            return {"reverted": reverted}

    # --------------------------------------------------------- recommendations
    def recommend_one(self, key: str) -> dict | None:
        p = self.people[key]
        months = data.month_totals(p)
        hist = [months.get(m, 0.0) for m in PREV_MONTHS]
        proj = self.projection(key)
        tiers = self.config["tiers"]
        cur = self.tier[key]
        lim = tiers[cur]
        # Size for the busier of the last two months and this month's run-rate, plus 25% headroom.
        need = max(max(hist[1:]), proj) * 1.25
        fit = next((t for t in TIER_ORDER if tiers[t] >= need), TIER_ORDER[-1])
        ci, fi = TIER_ORDER.index(cur), TIER_ORDER.index(fit)
        months_near = sum(1 for h in hist if h >= 0.8 * lim)
        trend = "rising" if hist[2] > hist[0] * 1.3 and proj >= hist[2] else "falling" if proj < hist[0] * 0.5 else "steady"
        if fi > ci:
            evidence = []
            if proj >= lim:
                evidence.append(f"on track for ${proj:.0f} this month vs a ${lim:.0f} limit")
            if months_near:
                evidence.append(f"{months_near} of the last 3 months at ≥80% of limit")
            if trend == "rising":
                evidence.append(f"usage up {((hist[2] or 0.01) / (hist[0] or 0.01) - 1) * 100:.0f}% since July")
            if not evidence:
                evidence.append(f"peak month ${max(hist):.0f} leaves little headroom")
            conf = "high" if (proj >= lim and months_near >= 2) or (proj >= lim and trend == "rising") else "medium"
            return self._rec(key, "upgrade", cur, fit, conf, evidence, hist, proj)
        if fi < ci:
            # Only downgrade on sustained low use; one quiet month isn't enough.
            if max(hist[1:]) * 1.25 > tiers[fit] or proj * 1.25 > tiers[fit]:
                return None
            evidence = [f"last two months ${hist[1]:.0f} and ${hist[2]:.0f} against a ${lim:.0f} limit",
                        f"projected ${proj:.0f} this month ({proj / lim * 100:.0f}% of limit)"]
            if trend == "falling":
                evidence.append(f"down from ${hist[0]:.0f} in July")
            conf = "high" if max(hist[1:] + [proj]) < 0.3 * lim else "medium"
            return self._rec(key, "downgrade", cur, fit, conf, evidence, hist, proj)
        return None

    def _rec(self, key, kind, cur, to, conf, evidence, hist, proj) -> dict:
        tiers = self.config["tiers"]
        return {"user_key": key, "kind": kind, "from_tier": cur, "to_tier": to, "confidence": conf,
                "evidence": evidence, "history": hist, "projection": proj,
                "limit_change": tiers[to] - tiers[cur]}

    def recommendations(self) -> list[dict]:
        out = []
        for k in self.people:
            r = self.recommend_one(k)
            if r:
                r["user"] = self.user_view(k)
                out.append(r)
        order = {"high": 0, "medium": 1}
        return sorted(out, key=lambda r: (r["kind"] != "upgrade", order[r["confidence"]], -abs(r["limit_change"])))

    def calibration(self) -> dict:
        """Phase 2 of the consumption guide: derive tier thresholds from observed spend."""
        monthly = sorted(v for p in self.people.values()
                         for m, v in data.month_totals(p).items() if m in PREV_MONTHS)
        active = [v for v in monthly if v > 0.5]
        q = statistics.quantiles(active, n=20)
        p50, p75, p95 = statistics.median(active), q[14], q[18]

        def nice(x: float) -> float:
            return float(max(5, round(x / 5) * 5))

        by_tier = {t: [round(v, 2) for k, p in self.people.items() if self.tier[k] == t
                       for m, v in data.month_totals(p).items() if m in PREV_MONTHS] for t in TIER_ORDER}
        return {
            "percentiles": {"p50": round(p50, 2), "p75": round(p75, 2), "p95": round(p95, 2)},
            "suggested": {"explorer": nice(p50), "practitioner": nice(p75), "power": nice(p95 * 1.1)},
            "current": self.config["tiers"],
            "distribution": monthly,
            "by_tier": by_tier,
            "active_user_months": len(active),
        }

    # ------------------------------------------------------------------- audit
    def audit(self, actor: str, kind: str, summary: str, mode: str, calls: list[ApiCall]) -> None:
        self.store.execute("INSERT INTO audit_log (id, ts, actor, kind, summary, mode, payload) VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (uuid.uuid4().hex[:12], now(), actor, kind, summary, mode,
                            __import__("json").dumps([c.as_dict() for c in calls])))

    def audit_log(self, limit: int = 60) -> list[dict]:
        import json
        rows = self.store.query("SELECT * FROM audit_log ORDER BY ts DESC, id DESC LIMIT ?", (limit,))
        for r in rows:
            r["calls"] = json.loads(r.pop("payload") or "[]")
        return rows

    # ---------------------------------------------------------------- overview
    def overview(self) -> dict:
        with self.lock:
            users = [self.user_view(k) for k in self.people]
            counts = {s: sum(1 for u in users if u["status"] == s) for s in ("ok", "warning", "blocked", "blocked_shared")}
            tiers = {t: {**{k: TIERS[t][k] for k in ("group", "label", "persona")}, "limit": self.config["tiers"][t],
                         "members": sum(1 for u in users if u["tier"] == t),
                         "spend": round(sum(u["mtd"] for u in users if u["tier"] == t), 2),
                         "group_id": self.identity.group_id(t), "group_url": self.identity.group_url(t)}
                     for t in TIER_ORDER}
            pending = self.store.query("SELECT COUNT(*) AS n FROM increase_requests WHERE status = 'pending'")[0]["n"]
            return {
                "users": users, "counts": counts, "tiers": tiers, "pending": pending,
                "shared": {"spend": self.shared_spend(), "limit": self.config["shared_pool"],
                           "alert_at": self.config["shared_pool"] * data.SHARED_ALERT_PCT},
                "sim": {**self.sim, "clock": self.sim_clock()},
                "modes": {"identity": self.identity.mode, "budgets": self.budgets.mode, "store": self.store.backend,
                          "usage": self.usage_source},
            }

    def sim_clock(self) -> str:
        base = datetime(data.TODAY.year, data.TODAY.month, data.TODAY.day, 9, 0)
        from datetime import timedelta
        return (base + timedelta(hours=self.sim["hours"])).strftime("%a %d %b · %H:%M")
