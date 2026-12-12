"""Database access.

By default an embedded PostgreSQL 16 + pgvector server runs from ``var/pg`` (no Docker, no install, no
internet). Set ``P2P_DATABASE_URL`` to use any other Postgres with pgvector.

Two privilege levels:
* the application connection (read/write), used by ingestion, matching and approvals;
* ``agent_connection()``: a READ ONLY transaction running as the ``p2p_agent`` role, which only has
  SELECT on business tables. Whatever SQL the LLM writes, the database itself refuses to change data.
"""
from __future__ import annotations

import contextlib
import subprocess
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import Iterator

import pandas as pd
import psycopg
from psycopg.rows import dict_row
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from p2p import workspace
from p2p.config import settings

SCHEMA_FILE = Path(__file__).with_name("schema.sql")
AGENT_ROLE = "p2p_agent"
AGENT_TABLES = [
    "fx_rates", "sites", "suppliers", "products", "contracts", "contract_prices", "purchase_orders",
    "po_lines", "goods_receipts", "gr_lines", "invoices", "invoice_lines", "match_exceptions", "sales",
    "inventory", "documents", "doc_chunks", "forecasts", "forecast_accuracy", "secop_contracts",
]


_init_lock = threading.Lock()
_uri_cache: list[str] = []


def _start_embedded(pgserver, pgdir: str, wait_s: float = 120):
    """Start or attach to the embedded server. After a power cut Postgres replays its log before accepting
    connections, which can take longer than the 10 s pgserver allows, so keep trying until it is ready."""
    deadline = time.monotonic() + wait_s
    while True:
        try:
            return pgserver.get_server(pgdir, cleanup_mode=None)  # keeps running between processes
        except (subprocess.TimeoutExpired, AssertionError):
            if time.monotonic() > deadline:
                raise
            time.sleep(2)


def _server_uri() -> str:
    """Starts (or attaches to) the embedded server once per process; thread-safe for concurrent API requests."""
    if _uri_cache:
        return _uri_cache[0]
    with _init_lock:
        if not _uri_cache:
            if settings.database_url:
                _uri_cache.append(settings.database_url)
            else:
                import pgserver  # imported lazily: not needed with an external database

                pgdir = settings.data_dir / "pg"
                pgdir.mkdir(parents=True, exist_ok=True)
                srv = _start_embedded(pgserver, str(pgdir))
                _uri_cache.append(srv.get_uri())
    return _uri_cache[0]


def _uri(db: str | None = None) -> str:
    """Connection string of one database; by default, the active company's."""
    base = _server_uri()
    db = db or workspace.database()
    if settings.database_url:
        if db != workspace.DATABASES["demo"]:
            raise RuntimeError("Loading your own company needs the embedded database.")
        return base
    return base.rsplit("/", 1)[0] + "/" + db


def ensure_database() -> None:
    """Create the database, schema and read-only agent role (idempotent)."""
    if not settings.database_url:
        with psycopg.connect(_uri("postgres"), autocommit=True) as c:
            if not c.execute("select 1 from pg_database where datname=%s", (workspace.database(),)).fetchone():
                c.execute(f"create database {workspace.database()}")
    with psycopg.connect(_uri(), autocommit=True) as c:
        c.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
        if not c.execute("select 1 from pg_roles where rolname=%s", (AGENT_ROLE,)).fetchone():
            c.execute(f"create role {AGENT_ROLE} nologin")
        c.execute(f"revoke all on all tables in schema public from {AGENT_ROLE}")
        c.execute(f"grant usage on schema public to {AGENT_ROLE}")
        c.execute(f"grant select on {', '.join(AGENT_TABLES)} to {AGENT_ROLE}")


def drop_database() -> None:
    if settings.database_url:
        raise RuntimeError("Refusing to drop an external database.")
    with psycopg.connect(_uri("postgres"), autocommit=True) as c:
        c.execute(f"drop database if exists {workspace.database()} with (force)")


@contextlib.contextmanager
def connection() -> Iterator[psycopg.Connection]:
    """Read/write application connection; commits on success, rolls back on error."""
    with psycopg.connect(_uri(), row_factory=dict_row) as c:
        yield c


@contextlib.contextmanager
def agent_connection(timeout_ms: int = 5000) -> Iterator[psycopg.Connection]:
    """Read-only, least-privilege connection for LLM-generated SQL."""
    with psycopg.connect(_uri(), row_factory=dict_row) as c:
        c.execute("begin transaction read only")
        c.execute(f"set local role {AGENT_ROLE}")
        c.execute(f"set local statement_timeout = {int(timeout_ms)}")
        try:
            yield c
        finally:
            c.rollback()


@lru_cache(maxsize=4)
def _engine(db: str) -> Engine:
    return create_engine(_uri(db).replace("postgresql://", "postgresql+psycopg://"), pool_pre_ping=True)


def engine() -> Engine:
    with _init_lock:
        pass  # make sure the server URI is fully initialised before the first engine is cached
    _server_uri()
    return _engine(workspace.database())


def read_df(sql: str, params: dict | None = None) -> pd.DataFrame:
    from sqlalchemy import text

    with engine().connect() as c:
        return pd.read_sql(text(sql), c, params=params)


def audit(conn: psycopg.Connection, actor: str, action: str, entity: str, entity_id: str | None = None,
          details: dict | None = None) -> None:
    from psycopg.types.json import Jsonb

    conn.execute(
        "insert into audit_log(actor, action, entity, entity_id, details) values (%s,%s,%s,%s,%s)",
        (actor, action, entity, entity_id, Jsonb(details or {})),
    )
