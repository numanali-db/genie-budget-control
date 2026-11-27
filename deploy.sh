#!/usr/bin/env bash
# Build the UI, stage a clean source tree, render app.yaml, sync and deploy.
#   PROFILE=my-demo-workspace USAGE_TABLE=cat.genie_budget.genie_usage_daily \
#   PGHOST=ep-...database.us-east-1.cloud.databricks.com \
#   LAKEBASE_ENDPOINT=projects/genie-budget/branches/production/endpoints/primary ./deploy.sh
set -euo pipefail
cd "$(dirname "$0")"
# CHANGE ME: set to your own Databricks CLI profile (see ~/.databrickscfg), or pass PROFILE=... on the command line.
PROFILE=${PROFILE:-my-demo-workspace}
APP_NAME=${APP_NAME:-genie-budget-control}
ME=$(databricks current-user me -p "$PROFILE" -o json | python3 -c 'import sys,json;print(json.load(sys.stdin)["userName"])')
DEST=/Workspace/Users/$ME/$APP_NAME

(cd frontend && npm run build >/dev/null)
rm -rf build && mkdir -p build/backend build/frontend
cp -R backend/app build/backend/app
[ -f backend/identity_map.json ] && cp backend/identity_map.json build/backend/
cp -R frontend/dist build/frontend/dist
cp requirements.txt build/
find build -name __pycache__ -prune -exec rm -rf {} +
sed -e "s|\${USAGE_TABLE}|${USAGE_TABLE:-}|" -e "s|\${PGHOST}|${PGHOST:-}|" \
    -e "s|\${LAKEBASE_ENDPOINT}|${LAKEBASE_ENDPOINT:-}|" app.yaml > build/app.yaml

databricks sync build "$DEST" -p "$PROFILE" --full
databricks apps deploy "$APP_NAME" --source-code-path "$DEST" -p "$PROFILE"
databricks apps get "$APP_NAME" -p "$PROFILE" -o json | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d["url"], d.get("app_status",{}).get("state"))'
