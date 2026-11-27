# DEMO: Genie Budget Control

**Use case:** platform admins govern Genie spend using the consumption guide's three-tier model. Users who hit their limit request more, admins approve in one click (a group move, so the change is instant), and a usage model proposes tier changes before anyone has to ask.

**Brand:** Databricks palette (Navy #1B3139, Lava #FF3621, Oat #F9F7F4, Green #00A972). The customer is fictional ("Northwind") and all usage data is synthetic.

## Architecture
```
React/Vite UI ──▶ FastAPI (Databricks App, app SP)
                    ├─ Workspace SCIM  PATCH /api/2.0/preview/scim/v2/Groups/{tier}   (live)
                    ├─ Account Budgets PUT /api/2.1/accounts/{id}/budgets/{id}        (sim | live)
                    ├─ Lakebase Postgres: increase_requests, audit_log, kv state
                    ├─ SQL warehouse → UC <cat>.genie_budget.genie_usage_daily (≈ system.billing.usage)
                    └─ FMAPI databricks-claude-sonnet-4-5 → recommendation rationale
```
See README.md for views, the real-vs-simulated table, deploy steps and the talk track.
