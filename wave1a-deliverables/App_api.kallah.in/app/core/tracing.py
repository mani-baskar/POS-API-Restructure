"""Non-blocking, bounded, allowlist-redacted sync & request trace observability.

Guarantees:
- Never mutates HTTP JSON response payloads (header-only propagation).
- Never blocks billing, sync, or database transactions (bounded async queue
  with drop-on-full and blanket exception isolation).
- Maintains independent per-operation correlation via contextvars.ContextVar
  across multi-operation requests, retries, replays, and concurrent threads.
- Explicitly surfaces dropped diagnostic events via dropped_total, rate-limited
  trace_telemetry_degraded records, and X-Kallah-Trace-Dropped response header
  so missing telemetry is never mistaken for synchronization success.
- Strictly redacts credentials, tokens, keys, signed URLs, SQL values, and PII
  through an explicit field allowlist and byte cap.
"""
from __future__ import annotations

import atexit
from contextlib import contextmanager
import contextvars
import json
import logging
import os
import queue
import re
import secrets
import sys
import threading
import time
from typing import Any, Callable

TRACE_HEADER = "X-Kallah-Trace-Id"
DROPPED_HEADER = "X-Kallah-Trace-Dropped"

DEFAULT_QUEUE_MAXSIZE = 512
MAX_EVENT_BYTES = 2048
MAX_STRING_LEN = 128
FLUSH_TIMEOUT_SECONDS = 0.25

_TRACE_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{8,64}$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_SENSITIVE_VALUE_RE = re.compile(
    r"(?i)(bearer\s+|x-amz-signature=|x-amz-credential=|pragma\s+key|"
    r"password\s*=|secret\s*=|https?://[^\s]*[?&]x-amz-)"
)

ALLOWED_FIELDS = frozenset({
    "event",
    "ts_ms",
    "env",
    "trace_id",
    "request_id",
    "method",
    "path",
    "status_code",
    "error_code",
    "duration_ms",
    "sync_engine",
    "domain",
    "stage",
    "operation_uid",
    "origin_operation_uid",
    "installation_uid",
    "local_seq",
    "aggregate_kind",
    "aggregate_uid",
    "request_hash",
    "attempt_outcome",
    "change_seq",
    "applied_seq",
    "result_revision",
    "tx_id",
    "tx_outcome",
    "commit_confirmed",
    "r2_op",
    "r2_bucket",
    "transfer_verified",
    "object_verified",
    "peer_sqlite_committed",
    "row_count",
    "dropped_count",
    "dropped_total",
    "telemetry_status",
})

_REQUEST_STATE: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "kallah_request_trace_state", default=None
)
_OPERATION_SCOPE: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "kallah_operation_trace_scope", default=None
)


def _now_ms() -> int:
    return int(time.time() * 1000)


def _active_env() -> str:
    return (
        os.getenv("KALLAH_DEPLOY_ENV")
        or os.getenv("DB_DEFAULT_ENV")
        or "dev"
    ).strip().lower()


def sanitize_trace_id(raw: str | None, fallback_request_id: str | None = None) -> str:
    """Validate incoming X-Kallah-Trace-Id or mint a safe trace identifier."""
    if isinstance(raw, str):
        candidate = _CONTROL_RE.sub("", raw.strip())
        if _TRACE_ID_RE.fullmatch(candidate):
            return candidate
    if isinstance(fallback_request_id, str):
        clean_req = _CONTROL_RE.sub("", fallback_request_id.strip())
        if clean_req and _TRACE_ID_RE.fullmatch(f"tr-{clean_req}"):
            return f"tr-{clean_req}"
    return f"tr-{secrets.token_hex(12)}"


def _sanitize_value(value: Any) -> Any:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return round(value, 2)
    if isinstance(value, str):
        clean = _CONTROL_RE.sub("", value).strip()
        if _SENSITIVE_VALUE_RE.search(clean):
            return "[REDACTED]"
        if len(clean) > MAX_STRING_LEN:
            return clean[:MAX_STRING_LEN]
        return clean
    return None


def sanitize_event(payload: dict[str, Any]) -> dict[str, Any]:
    """Filter event dictionary strictly through ALLOWED_FIELDS and value rules."""
    clean: dict[str, Any] = {}
    for key, val in payload.items():
        if key not in ALLOWED_FIELDS:
            continue
        safe_val = _sanitize_value(val)
        if safe_val is not None:
            clean[key] = safe_val
    return clean


def serialize_event(payload: dict[str, Any]) -> str:
    """Serialize an allowlisted event into a bounded UTF-8 JSON line."""
    clean = sanitize_event(payload)
    line = json.dumps(clean, separators=(",", ":"), sort_keys=True, ensure_ascii=True)
    raw = line.encode("utf-8")
    if len(raw) <= MAX_EVENT_BYTES:
        return line
    minimal = {
        "event": clean.get("event", "trace_truncated"),
        "ts_ms": clean.get("ts_ms", _now_ms()),
        "trace_id": clean.get("trace_id"),
        "request_id": clean.get("request_id"),
        "operation_uid": clean.get("operation_uid"),
        "telemetry_status": "TRUNCATED",
    }
    return json.dumps(
        {k: v for k, v in minimal.items() if v is not None},
        separators=(",", ":"),
        sort_keys=True,
        ensure_ascii=True,
    )


def _default_sink(line: str) -> None:
    logger = logging.getLogger("kallah.trace")
    if logger.handlers:
        logger.info("%s", line)
        return
    sys.stderr.write(line + "\n")
    sys.stderr.flush()


class AsyncTraceDispatcher:
    """Bounded, non-blocking background dispatcher with explicit drop accounting."""

    def __init__(
        self,
        *,
        maxsize: int = DEFAULT_QUEUE_MAXSIZE,
        sink: Callable[[str], None] | None = None,
        start_worker: bool = True,
    ) -> None:
        self._maxsize = max(1, int(maxsize))
        self._queue: queue.Queue[str | None] = queue.Queue(maxsize=self._maxsize)
        self._sink: Callable[[str], None] = sink or _default_sink
        self._lock = threading.Lock()
        self._dropped_total = 0
        self._degraded_pending = False
        self._stopped = False
        self._worker: threading.Thread | None = None
        if start_worker:
            self._ensure_worker()

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._stopped or (self._worker is not None and self._worker.is_alive()):
                return
            worker = threading.Thread(
                target=self._drain_loop,
                name="kallah-trace-drain",
                daemon=True,
            )
            self._worker = worker
            worker.start()

    def set_sink(self, sink: Callable[[str], None] | None) -> None:
        with self._lock:
            self._sink = sink or _default_sink

    @property
    def dropped_total(self) -> int:
        with self._lock:
            return self._dropped_total

    def _record_drop(self, request_state: dict[str, Any] | None) -> None:
        with self._lock:
            self._dropped_total += 1
            self._degraded_pending = True
        if request_state is not None:
            try:
                request_state["dropped_count"] = int(request_state.get("dropped_count") or 0) + 1
            except Exception:
                pass

    def enqueue(self, event_payload: dict[str, Any], request_state: dict[str, Any] | None = None) -> bool:
        """Attempt non-blocking enqueue; never raises or blocks caller."""
        try:
            line = serialize_event(event_payload)
        except Exception:
            self._record_drop(request_state)
            return False
        try:
            self._queue.put_nowait(line)
            return True
        except queue.Full:
            self._record_drop(request_state)
            return False
        except Exception:
            self._record_drop(request_state)
            return False

    def _emit_line(self, line: str) -> None:
        try:
            sink = self._sink
            sink(line)
        except Exception:
            with self._lock:
                self._dropped_total += 1
                self._degraded_pending = True

    def _maybe_emit_degraded_notice(self) -> None:
        total = 0
        with self._lock:
            if not self._degraded_pending:
                return
            self._degraded_pending = False
            total = self._dropped_total
        notice = serialize_event({
            "event": "trace_telemetry_degraded",
            "ts_ms": _now_ms(),
            "env": _active_env(),
            "dropped_total": total,
            "telemetry_status": "TELEMETRY_INCOMPLETE",
        })
        try:
            self._sink(notice)
        except Exception:
            pass

    def _drain_loop(self) -> None:
        while True:
            try:
                item = self._queue.get(timeout=0.1)
            except queue.Empty:
                self._maybe_emit_degraded_notice()
                if self._stopped:
                    break
                continue
            try:
                if item is None:
                    self._maybe_emit_degraded_notice()
                    break
                self._emit_line(item)
                if self._queue.empty():
                    self._maybe_emit_degraded_notice()
            finally:
                self._queue.task_done()

    def flush(self, timeout_s: float = FLUSH_TIMEOUT_SECONDS) -> bool:
        """Bounded best-effort flush for short-lived workers or tests."""
        deadline = time.monotonic() + max(0.01, timeout_s)
        while time.monotonic() < deadline:
            with self._lock:
                degraded = self._degraded_pending
            if self._queue.empty() and not degraded:
                return True
            time.sleep(0.005)
        return self._queue.empty()

    def shutdown(self, timeout_s: float = FLUSH_TIMEOUT_SECONDS) -> None:
        self.flush(timeout_s=timeout_s)
        with self._lock:
            self._stopped = True
            worker = self._worker
        try:
            self._queue.put_nowait(None)
        except Exception:
            pass
        if worker is not None and worker.is_alive():
            worker.join(timeout=max(0.01, timeout_s))


_DISPATCHER_LOCK = threading.Lock()
_DISPATCHER: AsyncTraceDispatcher | None = None


def get_dispatcher() -> AsyncTraceDispatcher:
    global _DISPATCHER
    if _DISPATCHER is None:
        with _DISPATCHER_LOCK:
            if _DISPATCHER is None:
                _DISPATCHER = AsyncTraceDispatcher()
    return _DISPATCHER


def configure_dispatcher_for_tests(
    *,
    maxsize: int = DEFAULT_QUEUE_MAXSIZE,
    sink: Callable[[str], None] | None = None,
    start_worker: bool = True,
) -> AsyncTraceDispatcher:
    """Replace the global dispatcher cleanly inside isolated unit tests."""
    global _DISPATCHER
    with _DISPATCHER_LOCK:
        old = _DISPATCHER
        _DISPATCHER = AsyncTraceDispatcher(
            maxsize=maxsize, sink=sink, start_worker=start_worker
        )
        new_disp = _DISPATCHER
    if old is not None:
        old.shutdown(timeout_s=0.05)
    return new_disp


def _atexit_flush() -> None:
    disp = _DISPATCHER
    if disp is not None:
        try:
            disp.flush(timeout_s=FLUSH_TIMEOUT_SECONDS)
        except Exception:
            pass


atexit.register(_atexit_flush)


def start_request_trace(
    *,
    incoming_trace_id: str | None = None,
    request_id: str | None = None,
    method: str | None = None,
    path: str | None = None,
) -> dict[str, Any]:
    """Initialize request trace state on the current ContextVar."""
    trace_id = sanitize_trace_id(incoming_trace_id, fallback_request_id=request_id)
    state: dict[str, Any] = {
        "trace_id": trace_id,
        "request_id": request_id,
        "started_ns": time.monotonic_ns(),
        "method": method,
        "path": path,
        "sync_engine": None,
        "domain": None,
        "dropped_count": 0,
        "env": _active_env(),
    }
    _REQUEST_STATE.set(state)
    _OPERATION_SCOPE.set(None)
    return state


def get_request_trace_state() -> dict[str, Any] | None:
    return _REQUEST_STATE.get()


def tag_request_trace(*, sync_engine: str | None = None, domain: str | None = None) -> None:
    """Attach sync engine / domain tags to the active request trace state."""
    state = _REQUEST_STATE.get()
    if state is None:
        return
    if sync_engine is not None:
        state["sync_engine"] = sync_engine
    if domain is not None:
        state["domain"] = domain


@contextmanager
def operation_trace_scope(**fields: Any):
    """Push an independent per-operation correlation scope via ContextVar.

    Safe across multi-operation batches, retries, replays, and concurrent
    threads/transactions because every scope creates an isolated dict copy
    and restores the previous ContextVar token on exit.
    """
    parent = _OPERATION_SCOPE.get()
    merged = dict(parent) if parent else {}
    for key, value in fields.items():
        if value is not None:
            merged[key] = value
    token = _OPERATION_SCOPE.set(merged)
    try:
        yield merged
    finally:
        _OPERATION_SCOPE.reset(token)


def update_operation_trace(**fields: Any) -> None:
    """Update only the currently active operation scope dict."""
    scope = _OPERATION_SCOPE.get()
    if scope is None:
        return
    for key, value in fields.items():
        if value is not None:
            scope[key] = value


def snapshot_correlation() -> dict[str, Any]:
    """Capture an immutable snapshot of request + active operation correlation."""
    snap: dict[str, Any] = {"env": _active_env()}
    req = _REQUEST_STATE.get()
    if req:
        for key in ("trace_id", "request_id", "sync_engine", "domain", "method", "path", "env"):
            if req.get(key) is not None:
                snap[key] = req[key]
    op = _OPERATION_SCOPE.get()
    if op:
        for key, value in op.items():
            if value is not None:
                snap[key] = value
    return snap


def emit_trace(event: str, **fields: Any) -> bool:
    """Emit a single allowlisted, non-blocking structured trace event."""
    try:
        req = _REQUEST_STATE.get()
        payload = snapshot_correlation()
        payload.update(fields)
        payload["event"] = event
        payload.setdefault("ts_ms", _now_ms())
        if req and int(req.get("dropped_count") or 0) > 0:
            payload.setdefault("dropped_count", int(req["dropped_count"]))
            payload.setdefault("telemetry_status", "TELEMETRY_INCOMPLETE")
        return get_dispatcher().enqueue(payload, request_state=req)
    except Exception:
        return False


def finish_request_trace(*, status_code: int) -> tuple[str, int]:
    """Emit request transport trace event and return (trace_id, dropped_count)."""
    req = _REQUEST_STATE.get()
    if req is None:
        return "", 0
    elapsed_ms = round((time.monotonic_ns() - int(req.get("started_ns") or 0)) / 1_000_000, 2)
    dropped = int(req.get("dropped_count") or 0)
    emit_trace(
        "api_transport",
        stage="response",
        status_code=int(status_code),
        duration_ms=elapsed_ms,
        telemetry_status="TELEMETRY_INCOMPLETE" if dropped > 0 else "COMPLETE",
    )
    dropped = int(req.get("dropped_count") or 0)
    return str(req.get("trace_id") or ""), dropped
