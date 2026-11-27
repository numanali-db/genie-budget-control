"""Operational state: increase requests, audit trail, tier memberships, config.

Lakebase Postgres when PGHOST is set (Apps runtime), SQLite otherwise (local dev).
Lakebase auth follows the Apps pattern: mint a short-lived Postgres OAuth token via
POST /api/2.0/postgres/credentials and connect as the app service principal.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from typing import Any

PGHOST = os.environ.get("PGHOST")
PGDATABASE = os.environ.get("PGDATABASE", "genie_budget")
LAKEBASE_ENDPOINT = os.environ.get("LAKEBASE_ENDPOINT")
SQLITE_PATH = os.environ.get("SQLITE_PATH", os.path.join(os.path.dirname(__file__), "..", "local_state.db"))

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS increase_requests (
        id TEXT PRIMARY KEY, user_key TEXT NOT NULL, from_tier TEXT NOT NULL, to_tier TEXT NOT NULL,
        duration TEXT NOT NULL, reason TEXT, status TEXT NOT NULL, created_at TEXT NOT NULL,
        decided_at TEXT, decided_by TEXT, note TEXT, source TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS audit_log (
        id TEXT PRIMARY KEY, ts TEXT NOT NULL, actor TEXT NOT NULL, kind TEXT NOT NULL,
        summary TEXT NOT NULL, mode TEXT NOT NULL, payload TEXT)""",
]


class Store:
    def __init__(self) -> None:
        self.backend = "lakebase" if PGHOST else "sqlite"
        self._lock = threading.Lock()
        self._token: str | None = None
        self._token_exp = 0.0
        self._w = None
        for stmt in SCHEMA:
            self.execute(stmt)

    # -- connection -----------------------------------------------------------
    def _pg_conn(self):
        import psycopg2
        from databricks.sdk import WorkspaceClient

        if self._w is None:
            self._w = WorkspaceClient()
        if not self._token or time.time() > self._token_exp:
            resp = self._w.api_client.do("POST", "/api/2.0/postgres/credentials", body={"endpoint": LAKEBASE_ENDPOINT})
            self._token, self._token_exp = resp["token"], time.time() + 50 * 60
        user = os.environ.get("DATABRICKS_CLIENT_ID") or self._w.current_user.me().user_name
        last = None
        for attempt in range(3):
            try:
                return psycopg2.connect(host=PGHOST, port=5432, dbname=PGDATABASE, user=user,
                                        password=self._token, sslmode="require", connect_timeout=15)
            except psycopg2.OperationalError as e:  # scale-to-zero cold start
                last = e
                time.sleep(2 * (attempt + 1))
        raise last

    def _run(self, sql: str, params: tuple = (), fetch: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            if self.backend == "sqlite":
                conn = sqlite3.connect(SQLITE_PATH)
                conn.row_factory = sqlite3.Row
                try:
                    cur = conn.execute(sql, params)
                    rows = [dict(r) for r in cur.fetchall()] if fetch else []
                    conn.commit()
                    return rows
                finally:
                    conn.close()
            conn = self._pg_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute(sql.replace("?", "%s"), params)
                    rows = []
                    if fetch:
                        cols = [c.name for c in cur.description]
                        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
                conn.commit()
                return rows
            finally:
                conn.close()

    def execute(self, sql: str, params: tuple = ()) -> None:
        self._run(sql, params)

    def query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        return self._run(sql, params, fetch=True)

    # -- helpers ----------------------------------------------------------------
    def get_json(self, k: str, default: Any = None) -> Any:
        rows = self.query("SELECT v FROM kv WHERE k = ?", (k,))
        return json.loads(rows[0]["v"]) if rows else default

    def put_json(self, k: str, v: Any) -> None:
        self.execute("INSERT INTO kv (k, v) VALUES (?, ?) ON CONFLICT (k) DO UPDATE SET v = excluded.v",
                     (k, json.dumps(v)))

    def reset(self) -> None:
        for t in ("kv", "increase_requests", "audit_log"):
            self.execute(f"DELETE FROM {t}")
