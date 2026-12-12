"""Lazy SQLAlchemy/MySQL access. No DDL, migrations or queries on app import."""

from __future__ import annotations

import os
import secrets
import ssl
import time
from contextlib import contextmanager
from functools import lru_cache

from flask import has_request_context, request
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import URL

from app.core.config import is_local_dev, local_db_host, local_db_tls_required, required
from app.core.tracing import emit_trace, snapshot_correlation

_ALLOWED_ENVS = ("dev", "tst", "prd")
_TX_INFO_KEY = "kallah_tx"
_TRACED_ENGINES_ATTR = "_kallah_tx_tracing_attached"


def _tx_duration_ms(tx_state: dict) -> float:
    return round((time.monotonic_ns() - int(tx_state.get("start_ns") or 0)) / 1_000_000, 2)


def _emit_tx_event(event_name: str, tx_state: dict, **extra) -> None:
    corr = dict(tx_state.get("corr") or {})
    corr.update(extra)
    emit_trace(
        event_name,
        stage="database",
        tx_id=tx_state.get("tx_id"),
        duration_ms=_tx_duration_ms(tx_state),
        **corr,
    )


def attach_transaction_tracing(engine) -> None:
    """Attach transaction lifecycle listeners with post-commit completion truth.

    Important: SQLAlchemy's ``commit`` event fires *before* DBAPI commit()
    finishes on the wire. Therefore ``commit`` only marks ``commit_attempted``;
    ``db_commit_confirmed`` is emitted ONLY AFTER the transaction completes
    cleanly without raising (either on exit from ``begin_transaction()`` /
    ``transaction()`` or on clean pool ``checkin`` for direct ``engine.begin()``
    callers). If DBAPI commit raises, ``db_commit_failed`` is emitted instead.
    """
    if getattr(engine, _TRACED_ENGINES_ATTR, False):
        return
    setattr(engine, _TRACED_ENGINES_ATTR, True)

    @event.listens_for(engine, "begin")
    def _on_begin(conn):
        conn.info[_TX_INFO_KEY] = {
            "tx_id": secrets.token_hex(8),
            "start_ns": time.monotonic_ns(),
            "corr": snapshot_correlation(),
            "commit_attempted": False,
            "outcome": None,
        }

    @event.listens_for(engine, "commit")
    def _on_commit(conn):
        tx_state = conn.info.get(_TX_INFO_KEY)
        if tx_state is not None:
            # Refresh correlation snapshot in case operation_uid/change_seq were
            # populated during the transaction, but DO NOT confirm commit yet.
            tx_state["corr"] = {**tx_state.get("corr", {}), **snapshot_correlation()}
            tx_state["commit_attempted"] = True

    @event.listens_for(engine, "rollback")
    def _on_rollback(conn):
        tx_state = conn.info.pop(_TX_INFO_KEY, None)
        if tx_state is not None and tx_state.get("outcome") is None:
            tx_state["corr"] = {**tx_state.get("corr", {}), **snapshot_correlation()}
            tx_state["outcome"] = "rolled_back"
            _emit_tx_event(
                "db_rollback",
                tx_state,
                tx_outcome="rolled_back",
                commit_confirmed=False,
            )

    @event.listens_for(engine, "handle_error")
    def _on_handle_error(exc_context):
        conn = getattr(exc_context, "connection", None)
        if conn is None:
            return
        tx_state = conn.info.get(_TX_INFO_KEY)
        if tx_state is not None and tx_state.get("commit_attempted") and tx_state.get("outcome") is None:
            tx_state["outcome"] = "commit_failed"
            orig = getattr(exc_context, "original_exception", None) or getattr(
                exc_context, "sqlalchemy_exception", None
            )
            _emit_tx_event(
                "db_commit_failed",
                tx_state,
                tx_outcome="commit_failed",
                commit_confirmed=False,
                error_code=type(orig).__name__ if orig is not None else "COMMIT_ERROR",
            )
            conn.info.pop(_TX_INFO_KEY, None)

    @event.listens_for(engine, "checkin")
    def _on_checkin(_dbapi_connection, connection_record):
        # Fallback for direct engine.begin() callers outside begin_transaction():
        # checkin runs only after commit() returned and connection closed cleanly.
        tx_state = connection_record.info.pop(_TX_INFO_KEY, None)
        if tx_state is not None and tx_state.get("commit_attempted") and tx_state.get("outcome") is None:
            tx_state["outcome"] = "committed"
            _emit_tx_event(
                "db_commit_confirmed",
                tx_state,
                tx_outcome="committed",
                commit_confirmed=True,
            )


def current_db_env() -> str:
    """Resolve active DB sector (dev / tst / prd) from X-Kallah-Env header or default."""
    pinned = os.getenv("KALLAH_DEPLOY_ENV")
    if pinned:
        if pinned not in _ALLOWED_ENVS:
            raise RuntimeError("Invalid hosting sector")
        return pinned
    default_env = os.getenv("DB_DEFAULT_ENV", "dev").strip().lower()
    if default_env not in _ALLOWED_ENVS:
        default_env = "dev"
    if has_request_context():
        raw = (request.headers.get("X-Kallah-Env") or "").strip().lower()
        if raw in _ALLOWED_ENVS:
            return raw
    return default_env


def _resolve_db_name(env: str) -> str:
    pinned = os.getenv("KALLAH_DEPLOY_ENV")
    if pinned:
        if env != pinned:
            raise RuntimeError("Cross-environment database access denied")
        return required("DB_NAME")
    if env == "dev":
        return (os.getenv("DB_NAME_DEV") or "").strip() or required("DB_NAME")
    if env == "tst":
        return (os.getenv("DB_NAME_TST") or "").strip() or "dnatechy_kallah_tst"
    if env == "prd":
        return (os.getenv("DB_NAME_PRD") or "").strip() or "dnatechy_kallah_prd"
    return required("DB_NAME")


@lru_cache(maxsize=4)
def _get_engine_for_db(db_name: str):
    if os.getenv("DB_PROVIDER", "mysql").lower() != "mysql":
        raise RuntimeError("Only MySQL is implemented; provider switch needs implementation.")
    tz = os.getenv("DB_TIMEZONE", "+00:00")
    if tz not in ("+00:00", "+05:30"):
        raise RuntimeError("DB_TIMEZONE must be an approved offset.")
    url = URL.create(
        "mysql+pymysql",
        username=required("DB_USER"),
        password=required("DB_PASSWORD"),
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "3306")),
        database=db_name,
        query={"charset": os.getenv("DB_CHARSET", "utf8mb4")},
    )
    connect_args = {"connect_timeout": 5, "read_timeout": 10, "write_timeout": 10}
    # LOCAL DEV uses verified TLS by default over a LAN. The existing
    # hosted database path remains unchanged; a local-only opt-in may allow
    # non-TLS traffic on a trusted private network.
    local_ca = os.getenv("KALLAH_LOCAL_DEV_DB_CA")
    require_local_tls = local_db_tls_required()
    if is_local_dev():
        local_db_host(url.host)
        if os.getenv("KALLAH_DEPLOY_ENV") != "dev" or db_name != "dnatechy_kallah":
            raise RuntimeError("Local debug database must be DEV")
    if local_ca or require_local_tls:
        if os.getenv("KALLAH_DEPLOY_ENV") != "dev" or db_name != "dnatechy_kallah":
            raise RuntimeError("Local debug database must be DEV")
        connect_args["ssl"] = ssl.create_default_context(cafile=local_ca or None)
    engine = create_engine(
        url,
        pool_size=int(os.getenv("DB_POOL_SIZE", "2")),
        max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "1")),
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_timeout=5,
        connect_args=connect_args,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def configure_session(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        try:
            if require_local_tls:
                cursor.execute("SHOW SESSION STATUS LIKE 'Ssl_cipher'")
                row = cursor.fetchone()
                if not row or not row[1]:
                    raise RuntimeError("Local DEV MariaDB TLS is required but not active")
            cursor.execute("SET time_zone = %s", (tz,))
        finally:
            cursor.close()

    attach_transaction_tracing(engine)
    return engine


def get_engine():
    """Return the cached SQLAlchemy engine for the request's X-Kallah-Env (dev/tst/prd)."""
    return _get_engine_for_db(_resolve_db_name(current_db_env()))


@contextmanager
def begin_transaction(engine=None):
    """Execute a transaction and confirm commit ONLY AFTER DBAPI commit succeeds."""
    target = engine if engine is not None else get_engine()
    attach_transaction_tracing(target)
    tx_state: dict | None = None
    try:
        with target.begin() as connection:
            tx_state = connection.info.get(_TX_INFO_KEY)
            if tx_state is None:
                tx_state = {
                    "tx_id": secrets.token_hex(8),
                    "start_ns": time.monotonic_ns(),
                    "corr": snapshot_correlation(),
                    "commit_attempted": False,
                    "outcome": None,
                }
                connection.info[_TX_INFO_KEY] = tx_state
            yield connection
            tx_state["corr"] = {**tx_state.get("corr", {}), **snapshot_correlation()}
    except Exception as exc:
        if tx_state is not None and tx_state.get("outcome") is None:
            tx_state["corr"] = {**tx_state.get("corr", {}), **snapshot_correlation()}
            if tx_state.get("commit_attempted"):
                tx_state["outcome"] = "commit_failed"
                _emit_tx_event(
                    "db_commit_failed",
                    tx_state,
                    tx_outcome="commit_failed",
                    commit_confirmed=False,
                    error_code=type(exc).__name__,
                )
            else:
                tx_state["outcome"] = "rolled_back"
                _emit_tx_event(
                    "db_rollback",
                    tx_state,
                    tx_outcome="rolled_back",
                    commit_confirmed=False,
                    error_code=type(exc).__name__,
                )
        raise
    else:
        # Reached ONLY AFTER target.begin().__exit__ completed DBAPI commit() cleanly.
        if tx_state is not None and tx_state.get("outcome") is None:
            tx_state["outcome"] = "committed"
            _emit_tx_event(
                "db_commit_confirmed",
                tx_state,
                tx_outcome="committed",
                commit_confirmed=True,
            )


@contextmanager
def transaction():
    """Use a shared transaction for all writes in one business operation."""
    with begin_transaction() as connection:
        yield connection


def check_database() -> bool:
    """Read-only probe; never disclose SQL credentials to API consumers."""
    with get_engine().connect() as connection:
        return connection.execute(text("SELECT 1")).scalar_one() == 1
