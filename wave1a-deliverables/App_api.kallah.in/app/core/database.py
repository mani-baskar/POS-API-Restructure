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
    try:
        return round((time.monotonic_ns() - int(tx_state.get("start_ns") or 0)) / 1_000_000, 2)
    except Exception:
        return 0.0


def _safe_emit_tx_event(event_name: str, tx_state: dict, **extra) -> None:
    """Emit a transaction trace event with strict failure isolation.

    Diagnostic failures MUST NEVER alter business transaction outcomes.
    """
    try:
        corr = dict(tx_state.get("corr") or {})
        corr.update(extra)
        emit_trace(
            event_name,
            stage="database",
            tx_id=tx_state.get("tx_id"),
            duration_ms=_tx_duration_ms(tx_state),
            **corr,
        )
    except Exception:
        pass


def _safe_refresh_corr(tx_state: dict) -> None:
    try:
        latest = snapshot_correlation()
        base = dict(tx_state.get("corr") or {})
        base.update(latest)
        tx_state["corr"] = base
    except Exception:
        pass


def _new_tx_state(*, dbapi_wrapped: bool) -> dict:
    try:
        corr = snapshot_correlation()
    except Exception:
        corr = {}
    return {
        "tx_id": secrets.token_hex(8),
        "start_ns": time.monotonic_ns(),
        "corr": corr,
        "dbapi_wrapped": dbapi_wrapped,
        "outcome": None,
    }


class _TracedDBAPIConnection:
    """Transparent DBAPI connection proxy recording true post-DBAPI commit/rollback truth.

    - ``db_commit_confirmed`` is emitted ONLY AFTER ``self._raw.commit()`` returns
      without raising.
    - ``db_commit_failed`` is emitted if ``self._raw.commit()`` raises, and the
      original exception is re-raised untouched.
    - ``db_rollback`` is emitted after ``self._raw.rollback()`` succeeds for an
      active transaction.
    - ``db_rollback_failed`` is emitted if ``self._raw.rollback()`` raises for an
      active transaction, and the original exception is re-raised untouched.
    - ``db_connection_invalidated`` is emitted if the connection is closed or
      invalidated while a transaction has not been confirmed.
    - Every telemetry operation is strictly failure-isolated so diagnostic errors
      never alter DBAPI call outcomes.
    """

    def __init__(self, raw_conn, conn_rec) -> None:
        object.__setattr__(self, "_raw", raw_conn)
        object.__setattr__(self, "_conn_rec", conn_rec)

    def _pop_active_tx(self) -> dict | None:
        try:
            info = getattr(self._conn_rec, "info", None)
            if isinstance(info, dict):
                return info.pop(_TX_INFO_KEY, None)
        except Exception:
            pass
        return None

    def _peek_active_tx(self) -> dict | None:
        try:
            info = getattr(self._conn_rec, "info", None)
            if isinstance(info, dict):
                return info.get(_TX_INFO_KEY)
        except Exception:
            pass
        return None

    def commit(self):
        tx_state = self._peek_active_tx()
        try:
            result = self._raw.commit()
        except Exception as exc:
            try:
                popped = self._pop_active_tx() or tx_state
                if popped is not None and popped.get("outcome") is None:
                    _safe_refresh_corr(popped)
                    popped["outcome"] = "commit_failed"
                    _safe_emit_tx_event(
                        "db_commit_failed",
                        popped,
                        tx_outcome="commit_failed",
                        commit_confirmed=False,
                        error_code=type(exc).__name__,
                    )
            except Exception:
                pass
            raise
        try:
            popped = self._pop_active_tx() or tx_state
            if popped is not None and popped.get("outcome") is None:
                _safe_refresh_corr(popped)
                popped["outcome"] = "committed"
                _safe_emit_tx_event(
                    "db_commit_confirmed",
                    popped,
                    tx_outcome="committed",
                    commit_confirmed=True,
                )
        except Exception:
            pass
        return result

    def rollback(self):
        tx_state = self._peek_active_tx()
        try:
            result = self._raw.rollback()
        except Exception as exc:
            try:
                popped = self._pop_active_tx() or tx_state
                if popped is not None and popped.get("outcome") is None:
                    _safe_refresh_corr(popped)
                    popped["outcome"] = "rollback_failed"
                    _safe_emit_tx_event(
                        "db_rollback_failed",
                        popped,
                        tx_outcome="rollback_failed",
                        commit_confirmed=False,
                        error_code=type(exc).__name__,
                    )
            except Exception:
                pass
            raise
        try:
            popped = self._pop_active_tx() or tx_state
            if popped is not None and popped.get("outcome") is None:
                _safe_refresh_corr(popped)
                popped["outcome"] = "rolled_back"
                _safe_emit_tx_event(
                    "db_rollback",
                    popped,
                    tx_outcome="rolled_back",
                    commit_confirmed=False,
                )
        except Exception:
            pass
        return result

    def close(self):
        try:
            popped = self._pop_active_tx()
            if popped is not None and popped.get("outcome") is None:
                _safe_refresh_corr(popped)
                popped["outcome"] = "invalidated"
                _safe_emit_tx_event(
                    "db_connection_invalidated",
                    popped,
                    tx_outcome="invalidated",
                    commit_confirmed=False,
                    error_code="CONNECTION_CLOSED",
                )
        except Exception:
            pass
        return self._raw.close()

    def __getattr__(self, name: str):
        return getattr(self._raw, name)

    def __setattr__(self, name: str, value):
        return setattr(self._raw, name, value)


def _wrap_conn_record(conn_rec, fairy=None) -> bool:
    """Wrap a pool ConnectionRecord's DBAPI connection in-place if not yet wrapped."""
    try:
        if conn_rec is None:
            return False
        raw = getattr(conn_rec, "dbapi_connection", None)
        if raw is None:
            return False
        if isinstance(raw, _TracedDBAPIConnection):
            if fairy is not None and getattr(fairy, "dbapi_connection", None) is not raw:
                fairy.dbapi_connection = raw
            return True
        wrapped = _TracedDBAPIConnection(raw, conn_rec)
        conn_rec.dbapi_connection = wrapped
        if fairy is not None:
            fairy.dbapi_connection = wrapped
        return True
    except Exception:
        return False


def attach_transaction_tracing(engine) -> None:
    """Attach failure-isolated DBAPI-level transaction lifecycle tracing to ``engine``.

    Does NOT use pool ``checkin`` as proof of commit. True commit confirmation is
    emitted strictly after ``DBAPI.commit()`` returns without raising. Handles:
    - Direct ``engine.begin()`` and ``begin_transaction()``
    - Explicit ``conn.begin()`` / ``conn.commit()`` and multiple sequential
      transactions on a single checked-out connection
    - DBAPI commit exceptions (``db_commit_failed``)
    - Rollbacks (``db_rollback``) and DBAPI rollback failures (``db_rollback_failed``)
    - Connection invalidation / soft invalidation / unconfirmed close
      (``db_connection_invalidated``)
    """
    if getattr(engine, _TRACED_ENGINES_ATTR, False):
        return
    setattr(engine, _TRACED_ENGINES_ATTR, True)

    @event.listens_for(engine, "connect")
    def _on_connect(_dbapi_connection, connection_record):
        _wrap_conn_record(connection_record)

    @event.listens_for(engine, "begin")
    def _on_begin(conn):
        try:
            fairy = getattr(conn, "connection", None)
            conn_rec = getattr(fairy, "_connection_record", None) if fairy is not None else None
            wrapped = _wrap_conn_record(conn_rec, fairy=fairy)
            conn.info[_TX_INFO_KEY] = _new_tx_state(dbapi_wrapped=wrapped)
        except Exception:
            pass

    @event.listens_for(engine, "commit")
    def _on_commit(conn):
        try:
            tx_state = conn.info.get(_TX_INFO_KEY)
            if tx_state is not None:
                # Refresh correlation snapshot right before DBAPI commit() runs,
                # capturing operation_uid/change_seq populated during the tx.
                # NEVER mark commit_confirmed here; wait for DBAPI commit() return.
                _safe_refresh_corr(tx_state)
        except Exception:
            pass

    @event.listens_for(engine, "rollback")
    def _on_rollback(conn):
        try:
            tx_state = conn.info.get(_TX_INFO_KEY)
            if tx_state is not None:
                _safe_refresh_corr(tx_state)
        except Exception:
            pass

    def _handle_invalidation(_dbapi_connection, connection_record, exception):
        try:
            info = getattr(connection_record, "info", None)
            if not isinstance(info, dict):
                return
            tx_state = info.pop(_TX_INFO_KEY, None)
            if tx_state is not None and tx_state.get("outcome") is None:
                _safe_refresh_corr(tx_state)
                tx_state["outcome"] = "invalidated"
                _safe_emit_tx_event(
                    "db_connection_invalidated",
                    tx_state,
                    tx_outcome="invalidated",
                    commit_confirmed=False,
                    error_code=type(exception).__name__ if exception is not None else "CONNECTION_INVALIDATED",
                )
        except Exception:
            pass

    @event.listens_for(engine, "invalidate")
    def _on_invalidate(dbapi_connection, connection_record, exception):
        _handle_invalidation(dbapi_connection, connection_record, exception)

    @event.listens_for(engine, "soft_invalidate")
    def _on_soft_invalidate(dbapi_connection, connection_record, exception):
        _handle_invalidation(dbapi_connection, connection_record, exception)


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
    """Execute a transaction with DBAPI-level post-commit confirmation tracing."""
    target = engine if engine is not None else get_engine()
    try:
        attach_transaction_tracing(target)
    except Exception:
        pass
    with target.begin() as connection:
        yield connection


@contextmanager
def transaction():
    """Use a shared transaction for all writes in one business operation."""
    with begin_transaction() as connection:
        yield connection


def check_database() -> bool:
    """Read-only probe; never disclose SQL credentials to API consumers."""
    with get_engine().connect() as connection:
        return connection.execute(text("SELECT 1")).scalar_one() == 1
