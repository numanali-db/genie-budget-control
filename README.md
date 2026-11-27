# Genie Budget Control

A Databricks App that shows **Genie budget limits changing in real time**. It follows the
[Genie consumption guide](https://docs.databricks.com/aws/en/genie/consumption-guide):

| Guide concept | In the demo |
|---|---|
| Shared threshold (alert 80% + block 100%) | Two `SHARED`-scope budgets on `databricks-product: genie` |
| Per-user threshold (default) | `PER_USER` block budget at the **AI Explorer** limit, plus an alert-only twin at 80% |
| Per-user overrides for groups | `principal_overrides` on the `genie-tier-practitioner` and `genie-tier-power` groups |
| Phase 2 "Define tiers" (median / p75) | *Recommendations → Tier calibration* histogram, with one-click "adopt thresholds" |
| Phase 3 "Govern" | Request → approve → SCIM group move, so the new limit applies immediately |

**Key point:** because the overrides are keyed on groups, *changing a user's limit means changing their
group membership*. The budget itself isn't edited, so an approval takes effect immediately.

## Views
- **My Genie** (business user): live meter, alert and blocked banners, and a request form with a this-month or ongoing duration.
- **Overview**: shared pool, tier cards (group ids, links to the workspace group), and every user's live meter.
- **Approvals**: each request shows usage context and whether the usage model agrees. Approve makes two SCIM PATCH calls.
- **Recommendations**: upgrade and downgrade suggestions, with evidence, an LLM "Explain" (FMAPI `databricks-claude-sonnet-4-5`), and percentile-based tier calibration.
- **Budget policy**: sliders for tier thresholds and the shared pool, an impact preview, and the exact `PUT /api/2.1/accounts/{id}/budgets/{id}` payloads.
- **Activity**: an audit trail with every API call and body, stored in Lakebase, plus the production `system.billing.usage` query.

Header controls: **Live usage** (the simulated clock; spend accrues and blocked users stop accruing), speed, **Month end** (reverts temporary grants and resets month-to-date spend), and reset.

## What's real vs simulated
| Plane | Mode | Notes |
|---|---|---|
| Group membership (SCIM) | **live** when `GROUP_SYNC=live` and `identity_map.json` exists | Demo users are service principals named `Genie demo · <name>`, so no invites are emailed. The app SP is group manager of the three tier groups. |
| Account budgets | simulated by default | Exact request bodies are rendered and logged. Set `ACCOUNT_BUDGETS=live` with an account-admin SP (`ACCOUNT_CLIENT_ID/SECRET`) and run `provision.py budgets` to make it real. |
| Usage | synthetic, in UC `genie_usage_daily` | Shaped like `system.billing.usage`. The swap-in query is shown in Activity. |
| Enforcement | simulated | Real enforcement is done by the budget service, a near-real-time estimate rather than a hard cap. The app mirrors the rule "blocked as soon as the first block threshold, shared or per-user, is reached". |

Assumption: if a user is in several override groups, the app applies the highest override.

**Workspace-local vs account groups.** If the workspace SCIM API creates *workspace-local* groups (as on
some demo workspaces), they don't support the group-manager role. In that case, add the app SP to the workspace
`admins` group so it can edit membership. In a real customer setup, the tier groups must be **account groups**,
because budget `principal_overrides` reference account principal ids. Grant the app SP `roles/group.manager` on
those groups (`provision.py grant-app`) instead of workspace admin.

## Architecture
```
React/Vite UI ──▶ FastAPI (Databricks App, app SP)
                    ├─ Workspace SCIM  PATCH /api/2.0/preview/scim/v2/Groups/{tier}   (live)
                    ├─ Account Budgets PUT /api/2.1/accounts/{id}/budgets/{id}        (sim | live)
                    ├─ Lakebase Postgres: increase_requests, audit_log, kv state
                    ├─ SQL warehouse → UC <cat>.genie_budget.genie_usage_daily (≈ system.billing.usage)
                    └─ FMAPI databricks-claude-sonnet-4-5 → recommendation rationale
```
The customer ("Northwind") is fictional and all usage data is synthetic.

## Project layout
```
backend/app/          FastAPI app: main.py (routes), engine.py (enforcement, simulator, requests,
                      recommendations, calibration), integrations.py (SCIM + Budgets), store.py
                      (Lakebase/SQLite), data.py (synthetic usage generator)
backend/identity_map.example.json   shape of the generated identity map (real file is gitignored)
frontend/src/         React UI: UserPortal.jsx (My Genie), Admin.jsx (admin views), ui.jsx
setup/provision.py    creates tier groups + demo SPs, seeds the UC usage table, grants the app SP
app.yaml              Databricks App config (placeholders rendered by deploy.sh)
deploy.sh             builds the UI, stages a clean tree, syncs and deploys
```

## Prerequisites
- Databricks CLI authenticated to the target workspace (a named profile)
- Python 3.11 + [uv](https://docs.astral.sh/uv/), Node 18+
- A SQL warehouse, a Lakebase project/database, and a Unity Catalog catalog you can write to
- For `ACCOUNT_BUDGETS=live`: an account-admin service principal

## Configuration
| Variable | Where | Purpose |
|---|---|---|
| `GROUP_SYNC` | app.yaml | `live` = real SCIM PATCH on the `genie-tier-*` groups; otherwise simulated |
| `ACCOUNT_BUDGETS` | app.yaml | `sim` (default) or `live` (needs `ACCOUNT_CLIENT_ID` / `ACCOUNT_CLIENT_SECRET`) |
| `LLM_ENDPOINT` | app.yaml | FMAPI endpoint used for "Explain" |
| `DATABRICKS_WAREHOUSE_ID` | app resource `sql-warehouse` | Warehouse for usage queries |
| `USAGE_TABLE`, `PGHOST`, `LAKEBASE_ENDPOINT` | env for deploy.sh | Rendered into app.yaml at deploy time |
| `IDENTITY_MAP` | optional | Path to the identity map (default `backend/identity_map.json`) |

## Run locally
```bash
cd backend && uv venv -p 3.11 && uv pip install -r pyproject.toml
cd ../frontend && npm install && npm run build
cd ../backend && .venv/bin/uvicorn app.main:app --port 8000   # http://localhost:8000
```
For UI hot reload, run `npm run dev` in `frontend` and open http://localhost:5173 (it proxies `/api`).

## Deploy
> **Change the CLI profile first.** `deploy.sh` and `setup/provision.py` default to a placeholder profile,
> `my-demo-workspace`. Set `PROFILE` to your own Databricks CLI profile (from `~/.databrickscfg`) or change the default in both files.

```bash
export PROFILE=<your-cli-profile>
backend/.venv/bin/python setup/provision.py identity                         # groups + demo SPs
CATALOG=<cat> WAREHOUSE_ID=<id> backend/.venv/bin/python setup/provision.py usage
databricks apps create genie-budget-control -p $PROFILE                      # once; then add warehouse + Lakebase resources
APP_NAME=genie-budget-control backend/.venv/bin/python setup/provision.py grant-app
USAGE_TABLE=<cat>.genie_budget.genie_usage_daily PGHOST=<host> LAKEBASE_ENDPOINT=<path> ./deploy.sh
```

## 5-minute talk track
1. **Overview.** "Genie One, Agents and Code share one budget tag. We run the guide's three tiers as groups: a $25 default, and $75 and $250 overrides. A $1,500 shared pool is the safety net."
2. **My Genie as Priya** (Revenue Analyst, AI Explorer). Press **Live usage** to simulate her spend. The meter goes amber at 80% (the alert budget fires), then red, and Genie is paused.
3. Priya requests **AI Practitioner, this month only**, with a justification.
4. **Approvals.** The request arrives with her usage trend, and the usage model agrees with high confidence. Click **Approve**. The toast shows the two SCIM PATCH calls, her limit goes from $25 to $75, and she's unblocked immediately. Open the group in the workspace to show she really moved.
5. **Recommendations.** "Admins shouldn't wait for tickets." Maya is pushing her limit, so suggest an upgrade. Marcus and Ivy are paying for headroom they don't use, so step them down. Click **Explain** for an LLM rationale, then **Apply all high-confidence**.
6. **Tier calibration.** The guide's Phase 2: thresholds come from the observed median and p75. Click **Adopt** to show the per-user budget PUT payload with `principal_overrides`.
7. **Budget policy.** Drag the shared pool below current spend. The impact preview shows everyone would be blocked, which demonstrates the shared and per-user thresholds are independent.
8. **Month end.** Priya's temporary grant reverts automatically. **Activity** shows the full audit trail in Lakebase.
