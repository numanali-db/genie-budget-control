"""Provision the workspace side of the Genie Budget Control demo.

  uv run --project backend python setup/provision.py identity   # tier groups + demo principals -> backend/identity_map.json
  uv run --project backend python setup/provision.py usage      # seed UC table <catalog>.<schema>.genie_usage_daily
  uv run --project backend python setup/provision.py grant-app  # app SP: group manager on tier groups + Lakebase role/grants
  uv run --project backend python setup/provision.py budgets    # (account admin only) create the 4 Genie budgets

Env: PROFILE (CLI profile), CATALOG, SCHEMA, WAREHOUSE_ID, APP_NAME, LB_ENDPOINT, LB_DATABASE.
Everything is idempotent and only touches objects this script names (genie-tier-* groups,
"Genie demo · <name>" service principals, the genie_usage_daily table).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from databricks.sdk import WorkspaceClient  # noqa: E402
from databricks.sdk.service import iam  # noqa: E402

from app import data  # noqa: E402

# CHANGE ME: set to your own Databricks CLI profile (see ~/.databrickscfg), or export PROFILE=... before running.
PROFILE = os.environ.get("PROFILE", "my-demo-workspace")
MAP_PATH = os.path.join(os.path.dirname(__file__), "..", "backend", "identity_map.json")
w = WorkspaceClient(profile=PROFILE)


def load_map() -> dict:
    try:
        return json.load(open(MAP_PATH))
    except FileNotFoundError:
        return {}


def identity() -> None:
    m = load_map()
    m.update(host=w.config.host, account_id=w.config.account_id or os.environ.get("DATABRICKS_ACCOUNT_ID"),
             workspace_id=str(w.get_workspace_id()))
    m.setdefault("groups", {})
    m.setdefault("users", {})
    for tier, t in data.TIERS.items():
        found = list(w.groups.list(filter=f'displayName eq "{t["group"]}"'))
        g = found[0] if found else w.groups.create(display_name=t["group"])
        m["groups"][tier] = {"id": g.id, "display": t["group"]}
        print(f"group {t['group']:<26} {g.id}")
    sps = {sp.display_name: sp for sp in w.service_principals.list(filter='displayName sw "Genie demo"')}
    for p in data.PEOPLE:
        name = f"Genie demo · {p.name}"
        sp = sps.get(name) or w.service_principals.create(display_name=name, active=True)
        m["users"][p.key] = {"id": sp.id, "application_id": sp.application_id, "display": name}
    # Reset memberships to the story's starting tiers.
    for tier in data.TIER_ORDER:
        want = [m["users"][p.key]["id"] for p in data.PEOPLE if p.tier == tier]
        w.groups.patch(m["groups"][tier]["id"], schemas=[iam.PatchSchema.URN_IETF_PARAMS_SCIM_API_MESSAGES_2_0_PATCH_OP],
                       operations=[iam.Patch(op=iam.PatchOp.REPLACE, path="members",
                                             value=[{"value": i} for i in want])])
        print(f"  {tier:<13} {len(want)} members")
    json.dump(m, open(MAP_PATH, "w"), indent=2)
    print(f"wrote {MAP_PATH}")


def sql(stmt: str) -> None:
    r = w.statement_execution.execute_statement(warehouse_id=os.environ["WAREHOUSE_ID"], statement=stmt, wait_timeout="50s")
    if r.status.state.value != "SUCCEEDED":
        raise RuntimeError(f"{r.status.state}: {r.status.error}")


def usage() -> None:
    cat, sch = os.environ["CATALOG"], os.environ.get("SCHEMA", "genie_budget")
    table = f"{cat}.{sch}.genie_usage_daily"
    sql(f"CREATE SCHEMA IF NOT EXISTS {cat}.{sch}")
    sql(f"""CREATE OR REPLACE TABLE {table} (
        usage_date DATE, user_email STRING, user_name STRING, department STRING,
        billing_origin_product STRING, sku_name STRING, custom_tags MAP<STRING,STRING>, list_cost_usd DOUBLE)
        COMMENT 'Synthetic per-user Genie spend shaped like system.billing.usage (demo seed)'""")
    rows = data.usage_rows()
    for i in range(0, len(rows), 400):
        vals = ",".join(
            f"(DATE'{r['usage_date']}', '{r['user_email']}', '{r['user_name']}', '{r['department']}', "
            f"'GENIE', '{r['sku_name']}', map('databricks-product','genie'), {r['list_cost_usd']})"
            for r in rows[i:i + 400])
        sql(f"INSERT INTO {table} VALUES {vals}")
    print(f"seeded {len(rows)} rows into {table}")


def grant_app() -> None:
    app = w.apps.get(os.environ.get("APP_NAME", "genie-budget-control"))
    m = load_map()
    sp = next(iter(w.service_principals.list(filter=f'applicationId eq "{app.service_principal_client_id}"')))
    for tier, g in m["groups"].items():
        rs = f"accounts/{m['account_id']}/groups/{g['id']}/ruleSets/default"
        cur = w.account_access_control_proxy.get_rule_set(name=rs, etag="")
        rules = [r for r in (cur.grant_rules or []) if r.role != "roles/group.manager"]
        managers = next((r.principals for r in (cur.grant_rules or []) if r.role == "roles/group.manager"), []) or []
        principal = f"servicePrincipals/{app.service_principal_client_id}"
        if principal not in managers:
            managers.append(principal)
        from databricks.sdk.service.iam import GrantRule, RuleSetUpdateRequest
        w.account_access_control_proxy.update_rule_set(
            name=rs, rule_set=RuleSetUpdateRequest(name=rs, etag=cur.etag,
                                                   grant_rules=rules + [GrantRule(role="roles/group.manager", principals=managers)]))
        print(f"app SP is group manager of {g['display']}")
    print(f"app SP id={sp.id} client_id={app.service_principal_client_id}")


def budgets() -> None:
    from databricks.sdk import AccountClient
    from app.integrations import Budgets, Identity
    a = AccountClient(profile=os.environ.get("ACCOUNT_PROFILE", PROFILE))
    b = Budgets(Identity())
    cfg = {"tiers": {t: data.TIERS[t]["limit"] for t in data.TIER_ORDER}, "shared_pool": data.SHARED_POOL_LIMIT}
    m = load_map()
    m.setdefault("budgets", {})
    for k, body in b.payloads(cfg).items():
        body["budget"].pop("budget_configuration_id")
        r = a.api_client.do("POST", f"/api/2.1/accounts/{a.config.account_id}/budgets", body=body)
        m["budgets"][k] = r["budget"]["budget_configuration_id"]
        print(f"created budget {k}: {m['budgets'][k]}")
    json.dump(m, open(MAP_PATH, "w"), indent=2)


if __name__ == "__main__":
    {"identity": identity, "usage": usage, "grant-app": grant_app, "budgets": budgets}[sys.argv[1]]()
