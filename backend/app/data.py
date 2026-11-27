"""Deterministic synthetic Genie usage for the demo.

Each user gets daily list-price spend from 2026-07-01 up to "today". The shape is
modelled on system.billing.usage rows tagged `databricks-product: genie`
(identity_metadata.run_as -> user_email). The same generator feeds the local app
and the UC table written by setup/seed_uc.py, so both always agree.
"""
from __future__ import annotations

import calendar
import random
from dataclasses import dataclass, field
from datetime import date, timedelta

TODAY = date(2026, 10, 16)
HISTORY_START = date(2026, 7, 1)
DOMAIN = "northwind-demo.com"

# Tier ladder. "explorer" is the per-user default threshold (no override);
# the other two are principal_overrides keyed on their group's principal id.
TIERS = {
    "explorer": {"group": "genie-tier-explorer", "label": "AI Explorer", "persona": "AI beginners", "limit": 25.0},
    "practitioner": {"group": "genie-tier-practitioner", "label": "AI Practitioner", "persona": "AI practitioners", "limit": 75.0},
    "power": {"group": "genie-tier-power", "label": "AI Power User", "persona": "AI power users", "limit": 250.0},
}
TIER_ORDER = ["explorer", "practitioner", "power"]

SHARED_POOL_LIMIT = 1500.0
SHARED_ALERT_PCT = 0.8
PER_USER_ALERT_PCT = 0.8


@dataclass
class Person:
    key: str
    name: str
    title: str
    dept: str
    tier: str
    # list-price $ per month: Jul, Aug, Sep, Oct (Oct = full-month run-rate)
    monthly: tuple[float, float, float, float]
    live_rate: float = 1.0  # multiplier on how fast they burn during the live simulation
    daily: dict[str, float] = field(default_factory=dict)

    @property
    def email(self) -> str:
        return f"{self.key}@{DOMAIN}"


# Archetypes are chosen so every recommendation rule fires at least once.
PEOPLE: list[Person] = [
    # hero: growing explorer who hits the wall during the demo
    Person("priya.shah", "Priya Shah", "Revenue Analyst", "Commercial", "explorer", (8.4, 15.9, 24.1, 39.0), live_rate=5.0),
    Person("tom.okafor", "Tom Okafor", "Finance Analyst", "Finance", "explorer", (12.2, 21.5, 23.8, 44.0), live_rate=3.0),
    Person("lena.fischer", "Lena Fischer", "Ops Planner", "Operations", "explorer", (4.1, 6.3, 5.2, 7.0)),
    Person("sam.reid", "Sam Reid", "HR Partner", "People", "explorer", (1.2, 0.0, 2.4, 1.5)),
    Person("aisha.khan", "Aisha Khan", "Marketing Manager", "Marketing", "explorer", (9.5, 11.0, 13.2, 14.0)),
    Person("diego.ramos", "Diego Ramos", "Procurement Lead", "Operations", "explorer", (3.0, 2.2, 4.8, 3.9)),
    Person("hannah.lee", "Hannah Lee", "Customer Success", "Commercial", "explorer", (0.0, 0.6, 0.9, 0.4)),
    Person("omar.haddad", "Omar Haddad", "Sales Director", "Commercial", "explorer", (14.8, 17.1, 19.9, 21.0)),
    Person("grace.wu", "Grace Wu", "Legal Counsel", "Legal", "explorer", (0.0, 0.0, 0.0, 0.0)),
    Person("ben.carter", "Ben Carter", "Supply Analyst", "Operations", "explorer", (6.2, 7.8, 8.1, 9.0)),
    # practitioners
    Person("maya.patel", "Maya Patel", "Senior BI Developer", "Data", "practitioner", (61.0, 70.2, 73.9, 92.0), live_rate=2.5),
    Person("jonas.berg", "Jonas Berg", "Pricing Manager", "Commercial", "practitioner", (38.0, 42.5, 45.1, 44.0)),
    Person("chloe.martin", "Chloe Martin", "FP&A Lead", "Finance", "practitioner", (52.0, 48.7, 55.3, 57.0)),
    Person("ravi.iyer", "Ravi Iyer", "Network Planner", "Operations", "practitioner", (8.0, 6.1, 4.9, 5.5)),
    Person("zoe.adams", "Zoe Adams", "Insights Manager", "Marketing", "practitioner", (33.2, 29.8, 36.0, 31.0)),
    Person("kenji.sato", "Kenji Sato", "Risk Analyst", "Finance", "practitioner", (11.4, 9.0, 12.6, 10.0)),
    Person("nora.walsh", "Nora Walsh", "Product Manager", "Digital", "practitioner", (44.0, 51.3, 49.8, 53.0)),
    # power users
    Person("marcus.chen", "Marcus Chen", "Head of Analytics", "Data", "power", (212.0, 48.0, 31.0, 22.0)),
    Person("elena.rossi", "Elena Rossi", "Lead Data Scientist", "Data", "power", (188.0, 205.0, 221.0, 236.0), live_rate=2.0),
    Person("felix.braun", "Felix Braun", "Analytics Engineer", "Data", "power", (140.0, 162.0, 151.0, 170.0)),
    Person("ivy.nguyen", "Ivy Nguyen", "ML Engineer", "Data", "power", (22.0, 18.0, 16.5, 14.0)),
    Person("leo.martins", "Leo Martins", "Revenue Mgmt Lead", "Commercial", "power", (120.0, 131.0, 118.0, 125.0)),
    Person("sofia.garcia", "Sofia Garcia", "Data Product Owner", "Digital", "power", (95.0, 88.0, 102.0, 99.0)),
    Person("arjun.mehta", "Arjun Mehta", "Strategy Director", "Strategy", "power", (60.0, 71.0, 66.0, 64.0)),
]


def _month_days(y: int, m: int) -> list[date]:
    return [date(y, m, d) for d in range(1, calendar.monthrange(y, m)[1] + 1)]


def _generate(p: Person) -> None:
    rng = random.Random(f"genie-{p.key}")
    months = [(2026, 7), (2026, 8), (2026, 9), (2026, 10)]
    for (y, m), total in zip(months, p.monthly):
        days = [d for d in _month_days(y, m) if d.weekday() < 5]
        weights = [rng.uniform(0.3, 1.7) for _ in days]
        s = sum(weights)
        for d, w in zip(days, weights):
            if d >= TODAY:
                continue
            p.daily[d.isoformat()] = round(total * w / s, 4)


for _p in PEOPLE:
    _generate(_p)


def month_totals(p: Person) -> dict[str, float]:
    out: dict[str, float] = {}
    for d, v in p.daily.items():
        out[d[:7]] = round(out.get(d[:7], 0.0) + v, 2)
    return out


def mtd(p: Person) -> float:
    prefix = TODAY.isoformat()[:7]
    return round(sum(v for d, v in p.daily.items() if d.startswith(prefix)), 2)


def usage_rows() -> list[dict]:
    """Rows in a system.billing.usage-like shape (for the UC seed table)."""
    rows = []
    for p in PEOPLE:
        for d, v in sorted(p.daily.items()):
            if v <= 0:
                continue
            rows.append({
                "usage_date": d,
                "workspace_id": None,
                "user_email": p.email,
                "user_name": p.name,
                "department": p.dept,
                "billing_origin_product": "GENIE",
                "sku_name": "GENIE_CODE_PAYG",
                "product_tag": "genie",
                "list_cost_usd": v,
            })
    return rows


def elapsed_fraction(sim_hours: float = 0.0) -> float:
    """Share of the current month elapsed, nudged forward by simulated hours."""
    days_in = calendar.monthrange(TODAY.year, TODAY.month)[1]
    elapsed = (TODAY.day - 1) + 0.5 + sim_hours / 24.0
    return min(1.0, elapsed / days_in)


def history_window() -> list[str]:
    d, out = HISTORY_START, []
    while d < TODAY:
        out.append(d.isoformat())
        d += timedelta(days=1)
    return out
