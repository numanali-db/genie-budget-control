# Tasks

- [x] Research consumption guide + Budgets API shape (SDK 0.139: PER_USER scope, BLOCK_USAGE, principal_overrides)
- [x] Backend: engine (enforcement, simulator, requests, recommendations, calibration), SCIM + Budgets integrations, Lakebase/SQLite store
- [x] Frontend: My Genie, Overview, Approvals, Recommendations, Budget policy, Activity
- [x] Local end-to-end test (block → request → approve → unblocked; policy payloads; recommendations)
- [x] Re-auth the demo workspace CLI profile (refresh token expired)
- [x] `provision.py identity`: tier groups + 24 demo SPs
- [x] `provision.py usage`: UC seed table
- [x] Lakebase project `genie-budget` + database `genie_budget` + app SP role
- [x] Create app, attach warehouse resource, `grant-app`, `deploy.sh`
- [x] Remote validation (API-level with bearer token: block → request → approve → live SCIM moves; LLM explain; reset restores groups). Browser click-through pending — test browser not logged in
- [ ] Optional: account-admin SP → `ACCOUNT_BUDGETS=live`
