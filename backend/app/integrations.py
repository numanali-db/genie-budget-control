"""The two control planes the demo drives.

* Identity (workspace SCIM): moving a user between tier groups. The per-user budget's
  principal_overrides are keyed on those groups, so membership *is* the limit.
* Budgets (account API): the shared Genie pool plus per-user block/alert budgets.

Each runs "live" (real API call) or "simulated" (same request rendered, not sent).
Every call returns an ApiCall record that the UI shows in its API console.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from typing import Any

from .data import PER_USER_ALERT_PCT, SHARED_ALERT_PCT, TIER_ORDER, TIERS

HERE = os.path.dirname(__file__)
MAP_PATH = os.environ.get("IDENTITY_MAP", os.path.join(HERE, "..", "identity_map.json"))
SCIM_PATCH = "urn:ietf:params:scim:api:messages:2.0:PatchOp"


@dataclass
class ApiCall:
    plane: str
    method: str
    path: str
    body: Any
    mode: str
    status: str = "ok"
    detail: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


def _load_map() -> dict:
    try:
        with open(MAP_PATH) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def _workspace_client():
    from databricks.sdk import WorkspaceClient
    return WorkspaceClient()


# ---------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------
class Identity:
    def __init__(self) -> None:
        self.map = _load_map()
        self.mode = "live" if os.environ.get("GROUP_SYNC", "sim") == "live" and self.map.get("groups") else "simulated"
        self.host = os.environ.get("DATABRICKS_HOST", self.map.get("host", "")).rstrip("/")
        if self.host and not self.host.startswith("http"):
            self.host = "https://" + self.host
        self._w = None

    @property
    def w(self):
        if self._w is None:
            self._w = _workspace_client()
        return self._w

    def group_id(self, tier: str) -> str:
        return self.map.get("groups", {}).get(tier, {}).get("id") or f"sim-{TIERS[tier]['group']}"

    def principal_id(self, user_key: str) -> str:
        return self.map.get("users", {}).get(user_key, {}).get("id") or f"sim-{user_key}"

    def group_url(self, tier: str) -> str | None:
        if self.mode != "live" or not self.host:
            return None
        return f"{self.host}/settings/workspace/identity-and-access/groups/{self.group_id(tier)}"

    def read_memberships(self) -> dict[str, str]:
        """Live mode: workspace groups are the source of truth for each user's tier."""
        if self.mode != "live":
            return {}
        by_principal = {v["id"]: k for k, v in self.map.get("users", {}).items()}
        found: dict[str, str] = {}
        for tier in TIER_ORDER:  # higher tiers win if someone sits in two groups
            g = self.w.api_client.do("GET", f"/api/2.0/preview/scim/v2/Groups/{self.group_id(tier)}")
            for m in g.get("members", []) or []:
                if m.get("value") in by_principal:
                    found[by_principal[m["value"]]] = tier
        return found

    def move(self, user_key: str, from_tier: str, to_tier: str) -> list[ApiCall]:
        pid = self.principal_id(user_key)
        calls = [
            ApiCall("identity", "PATCH", f"/api/2.0/preview/scim/v2/Groups/{self.group_id(to_tier)}",
                    {"schemas": [SCIM_PATCH], "Operations": [{"op": "add", "path": "members", "value": [{"value": pid}]}]},
                    self.mode, detail=f"add {user_key} to {TIERS[to_tier]['group']}"),
            ApiCall("identity", "PATCH", f"/api/2.0/preview/scim/v2/Groups/{self.group_id(from_tier)}",
                    {"schemas": [SCIM_PATCH], "Operations": [{"op": "remove", "path": f'members[value eq "{pid}"]'}]},
                    self.mode, detail=f"remove {user_key} from {TIERS[from_tier]['group']}"),
        ]
        if self.mode == "live":
            for c in calls:
                try:
                    self.w.api_client.do(c.method, c.path, body=c.body)
                except Exception as e:  # surface, don't crash the demo
                    c.status, c.detail = "error", f"{c.detail}: {e}"
        return calls


# ---------------------------------------------------------------------------
# Budgets
# ---------------------------------------------------------------------------
def _alert(threshold: float, scope: str, actions: list[dict], overrides: list[dict] | None = None) -> dict:
    a = {
        "quantity_threshold": f"{threshold:.2f}",
        "quantity_type": "LIST_PRICE_DOLLARS_USD",
        "time_period": "MONTH",
        "trigger_type": "CUMULATIVE_SPENDING_EXCEEDED",
        "scope_type": f"ALERT_CONFIGURATION_SCOPE_TYPE_{scope}",
        "action_configurations": actions,
    }
    if overrides:
        a["principal_overrides"] = overrides
    return a


class Budgets:
    """Four budgets, as the consumption guide recommends: shared alert + shared block,
    per-user alert + per-user block (a budget holds exactly one alert configuration)."""

    KEYS = ["shared_alert", "shared_block", "per_user_alert", "per_user_block"]

    def __init__(self, identity: Identity) -> None:
        self.identity = identity
        self.map = identity.map
        self.account_id = os.environ.get("DATABRICKS_ACCOUNT_ID", self.map.get("account_id", "<account-id>"))
        self.workspace_id = os.environ.get("DATABRICKS_WORKSPACE_ID", self.map.get("workspace_id"))
        self.notify = os.environ.get("BUDGET_NOTIFY_EMAIL", "genie-admins@northwind-demo.com")
        live = os.environ.get("ACCOUNT_BUDGETS", "sim") == "live" and self.map.get("budgets")
        self.mode = "live" if live else "simulated"
        self._a = None

    @property
    def a(self):
        if self._a is None:
            from databricks.sdk import AccountClient
            self._a = AccountClient(
                host=os.environ.get("DATABRICKS_ACCOUNT_HOST", "https://accounts.cloud.databricks.com"),
                account_id=self.account_id,
                client_id=os.environ.get("ACCOUNT_CLIENT_ID"),
                client_secret=os.environ.get("ACCOUNT_CLIENT_SECRET"),
            )
        return self._a

    def budget_id(self, key: str) -> str:
        return self.map.get("budgets", {}).get(key) or f"sim-genie-{key.replace('_', '-')}"

    def _filter(self) -> dict:
        f: dict[str, Any] = {"tags": [{"key": "databricks-product", "value": {"operator": "IN", "values": ["genie"]}}]}
        if self.workspace_id:
            f["workspace_id"] = {"operator": "IN", "values": [int(self.workspace_id)]}
        return f

    def payloads(self, cfg: dict) -> dict[str, dict]:
        tiers, pool = cfg["tiers"], cfg["shared_pool"]
        email = [{"action_type": "EMAIL_NOTIFICATION", "target": self.notify}]
        block = [{"action_type": "BLOCK_USAGE"}]
        base = tiers["explorer"]  # default per-user threshold

        def overrides(scale: float) -> list[dict]:
            return [{"principal_id": self.identity.group_id(t), "override_threshold": f"{tiers[t] * scale:.2f}"}
                    for t in TIER_ORDER[1:]]

        specs = {
            "shared_alert": ("Genie · shared pool · alert 80%", _alert(pool * SHARED_ALERT_PCT, "SHARED", email)),
            "shared_block": ("Genie · shared pool · block", _alert(pool, "SHARED", block + email)),
            "per_user_alert": ("Genie · per-user · alert 80%",
                               _alert(base * PER_USER_ALERT_PCT, "PER_USER", email, overrides(PER_USER_ALERT_PCT))),
            "per_user_block": ("Genie · per-user · block", _alert(base, "PER_USER", block, overrides(1.0))),
        }
        return {k: {"budget": {"budget_configuration_id": self.budget_id(k), "display_name": name,
                               "alert_configurations": [alert], "filter": self._filter()}}
                for k, (name, alert) in specs.items()}

    def apply(self, cfg: dict, keys: list[str]) -> list[ApiCall]:
        bodies = self.payloads(cfg)
        calls = []
        for k in keys:
            c = ApiCall("budgets", "PUT", f"/api/2.1/accounts/{self.account_id}/budgets/{self.budget_id(k)}",
                        bodies[k], self.mode, detail=bodies[k]["budget"]["display_name"])
            if self.mode == "live":
                try:
                    self.a.api_client.do(c.method, c.path, body=c.body)
                except Exception as e:
                    c.status, c.detail = "error", f"{c.detail}: {e}"
            calls.append(c)
        return calls
