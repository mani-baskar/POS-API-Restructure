"""Non-blocking, bounded, schema-validated sync & request trace observability.

Guarantees:
- Never mutates HTTP JSON response payloads (header-only propagation).
- Never blocks billing, sync, or database transactions (bounded async queue
  with drop-on-full and blanket exception isolation).
- Restores ContextVar state strictly via token reset on Flask teardown_request
  and request_trace_context exit across consecutive requests, exceptions,
  concurrent threads, and background operations.
- Preserves normalized Flask route templates (including legitimate static
  secret-access endpoints such as ``/api/v1/devices/secret-access/request``)
  while rejecting raw query strings, emails, phone numbers, JWTs, signed URLs,
  and path traversal, and enforcing strict sensitive-content guards on all
  non-route data fields.
- Never falsely reports ``COMPLETE`` while asynchronous delivery is still in
  flight, or after late asynchronous sink failures or missing/undelivered
  events: ``api_transport`` emits ``ENQUEUED`` (or ``TELEMETRY_INCOMPLETE``),
  while ``COMPLETE`` is reported by ``telemetry_health()`` ONLY when
  ``pending_count == 0`` and all degradation counters are zero.
"""
from __future__ import annotations

import atexit
from collections import deque
from contextlib import contextmanager
import contextvars
import json
import logging
import math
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
DEGRADED_HEADER = "X-Kallah-Trace-Degraded"

DEGRADED_QUEUE_OVERFLOW = "QUEUE_OVERFLOW"
DEGRADED_SINK_FAILURE = "SINK_FAILURE"
DEGRADED_EVENT_TRUNCATED = "EVENT_TRUNCATED"
DEGRADED_ENQUEUE_ERROR = "ENQUEUE_ERROR"
DEGRADED_MISSING_EVENTS = "MISSING_EVENTS"

DEFAULT_QUEUE_MAXSIZE = 512
MAX_EVENT_BYTES = 2048
MAX_STRING_LEN = 128
FLUSH_TIMEOUT_SECONDS = 0.25

_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_TRACE_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{8,64}$")
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{4,64}$")
_TX_ID_RE = re.compile(r"^[0-9a-f]{8,32}$")
_HEX_HASH_RE = re.compile(r"^[0-9a-f]{16,64}$")
_SNAKE_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_ERROR_CODE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{1,63}$")
_DOMAIN_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,63}$")
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,62}$")
_ROUTE_TEMPLATE_RE = re.compile(
    r"^(?:<unmatched>|/(?:[A-Za-z0-9._~/-]|<[A-Za-z_][A-Za-z0-9_]*(?::[A-Za-z_][A-Za-z0-9_]*)?>){0,127})$"
)
_DEGRADED_REASONS_RE = re.compile(r"^[A-Z_]+(?:,[A-Z_]+)*$")
_PURE_PHONE_DIGITS_RE = re.compile(r"^\d{10,15}$")
_ROUTE_PHONE_SEGMENT_RE = re.compile(r"(?<![A-Za-z0-9])\d{10,15}(?![A-Za-z0-9])")
_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}")
_SENSITIVE_SUBSTRING_RE = re.compile(
    r"(?i)(bearer\b|x-amz-|pragma\b|password|secret|apikey|api_key|"
    r"access_key|private_key|authorization|sqlcipher|https?://|"
    r"select\s+|insert\s+|update\s+|delete\s+|drop\s+|union\s+)"
)
_SENSITIVE_ROUTE_SUBSTRING_RE = re.compile(
    r"(?i)(bearer\b|x-amz-|pragma\b|sqlcipher|https?://|"
    r"select\s+|insert\s+|update\s+|delete\s+|drop\s+|union\s+)"
)

_ALLOWED_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})
_ALLOWED_ENVS = frozenset({"dev", "tst", "prd"})
_ALLOWED_TELEMETRY_STATUS = frozenset({
    "ENQUEUED",
    "COMPLETE",
    "TELEMETRY_INCOMPLETE",
    "TRUNCATED",
})
_ALLOWED_TX_OUTCOMES = frozenset({
    "committed",
    "commit_failed",
    "rolled_back",
    "rollback_failed",
    "invalidated",
})
_ALLOWED_SYNC_ENGINES = frozenset({
    "system_sync",
    "business_v2",
    "legacy_v1",
    "infrastructure_sync",
    "media_sync",
    "settings_sync",
    "financial_sync",
    "financial_phase1",
    "financial_v2",
})
_ALLOWED_ATTEMPT_OUTCOMES = frozenset({
    "APPLIED",
    "REPLAYED",
    "REJECTED",
    "CONFLICT",
    "IDEMPOTENCY_CONFLICT",
    "SYNC_RETRY",
    "FAILED",
})

ALLOWED_FIELDS = frozenset({
    "event",
    "ts_ms",
    "env",
    "trace_id",
    "request_id",
    "method",
    "route_template",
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
    "events_enqueued",
    "events_delivered",
    "missing_event_count",
    "dropped_count",
    "dropped_total",
    "overflow_drop_count",
    "sink_error_count",
    "truncated_count",
    "enqueue_error_count",
    "degraded_reasons",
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
    raw = (
        os.getenv("KALLAH_DEPLOY_ENV")
        or os.getenv("DB_DEFAULT_ENV")
        or "dev"
    ).strip().lower()
    return raw if raw in _ALLOWED_ENVS else "dev"


def _has_sensitive_content(value: str) -> bool:
    if "@" in value or "?" in value or "&" in value or "=" in value or "+" in value:
        return True
    if _JWT_RE.search(value):
        return True
    if _SENSITIVE_SUBSTRING_RE.search(value):
        return True
    if _PURE_PHONE_DIGITS_RE.fullmatch(value):
        return True
    return False


def _has_sensitive_route_content(value: str) -> bool:
    """Validate route templates without falsely blocking static Flask route names
    such as ``/api/v1/devices/secret-access/request``."""
    if "@" in value or "?" in value or "&" in value or "=" in value or "+" in value:
        return True
    if ".." in value or " " in value or "\t" in value:
        return True
    if _JWT_RE.search(value):
        return True
    if _SENSITIVE_ROUTE_SUBSTRING_RE.search(value):
        return True
    if _ROUTE_PHONE_SEGMENT_RE.search(value):
        return True
    return False


def _validate_non_negative_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value >= 0 else None


def _validate_non_negative_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    fval = float(value)
    if not math.isfinite(fval) or fval < 0:
        return None
    return round(fval, 2)


def _validate_bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _validate_enum(allowed: frozenset[str], *, transform: Callable[[str], str] | None = None):
    def _validator(value: Any) -> str | None:
        if not isinstance(value, str):
            return None
        clean = _CONTROL_RE.sub("", value).strip()
        if transform is not None:
            clean = transform(clean)
        return clean if clean in allowed else None

    return _validator


def _validate_regex(pattern: re.Pattern[str], *, check_sensitive: bool = True, max_len: int = MAX_STRING_LEN):
    def _validator(value: Any) -> str | None:
        if not isinstance(value, str):
            return None
        if _CONTROL_RE.search(value):
            return None
        clean = value.strip()
        if not clean or len(clean) > max_len:
            return None
        if check_sensitive and _has_sensitive_content(clean):
            return None
        if not pattern.fullmatch(clean):
            return None
        return clean

    return _validator


def resolve_route_template(url_rule: Any) -> str:
    """Resolve a Flask url_rule object or static template string into a safe route template.

    Preserves legitimate static route templates such as
    ``/api/v1/devices/secret-access/request`` while rejecting raw query strings,
    emails, phone numbers, JWTs, signed URLs, and path traversal.
    """
    raw = getattr(url_rule, "rule", url_rule) if url_rule is not None else None
    if not isinstance(raw, str):
        return "<unmatched>"
    if _CONTROL_RE.search(raw):
        return "<unmatched>"
    clean = raw.strip()
    if not clean or len(clean) > MAX_STRING_LEN or _has_sensitive_route_content(clean):
        return "<unmatched>"
    if _ROUTE_TEMPLATE_RE.fullmatch(clean):
        return clean
    return "<unmatched>"


def _validate_route_template(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    if _CONTROL_RE.search(value):
        return None
    clean = value.strip()
    if not clean or len(clean) > MAX_STRING_LEN or _has_sensitive_route_content(clean):
        return None
    return clean if _ROUTE_TEMPLATE_RE.fullmatch(clean) else None


FIELD_VALIDATORS: dict[str, Callable[[Any], Any]] = {
    "event": _validate_regex(_SNAKE_CODE_RE, max_len=64),
    "ts_ms": _validate_non_negative_int,
    "env": _validate_enum(_ALLOWED_ENVS, transform=str.lower),
    "trace_id": _validate_regex(_TRACE_ID_RE, max_len=64),
    "request_id": _validate_regex(_REQUEST_ID_RE, max_len=64),
    "method": _validate_enum(_ALLOWED_METHODS, transform=str.upper),
    "route_template": _validate_route_template,
    "status_code": _validate_non_negative_int,
    "error_code": _validate_regex(_ERROR_CODE_RE, max_len=64),
    "duration_ms": _validate_non_negative_float,
    "sync_engine": _validate_enum(_ALLOWED_SYNC_ENGINES),
    "domain": _validate_regex(_DOMAIN_RE, max_len=64),
    "stage": _validate_regex(_SNAKE_CODE_RE, max_len=64),
    "operation_uid": _validate_regex(_IDENTIFIER_RE, max_len=128),
    "origin_operation_uid": _validate_regex(_IDENTIFIER_RE, max_len=128),
    "installation_uid": _validate_regex(_IDENTIFIER_RE, max_len=128),
    "local_seq": _validate_non_negative_int,
    "aggregate_kind": _validate_regex(_DOMAIN_RE, max_len=64),
    "aggregate_uid": _validate_regex(_IDENTIFIER_RE, max_len=128),
    "request_hash": _validate_regex(_HEX_HASH_RE, check_sensitive=False, max_len=64),
    "attempt_outcome": _validate_enum(_ALLOWED_ATTEMPT_OUTCOMES),
    "change_seq": _validate_non_negative_int,
    "applied_seq": _validate_non_negative_int,
    "result_revision": _validate_non_negative_int,
    "tx_id": _validate_regex(_TX_ID_RE, check_sensitive=False, max_len=32),
    "tx_outcome": _validate_enum(_ALLOWED_TX_OUTCOMES),
    "commit_confirmed": _validate_bool,
    "r2_op": _validate_regex(_SNAKE_CODE_RE, max_len=48),
    "r2_bucket": _validate_regex(_BUCKET_RE, max_len=63),
    "transfer_verified": _validate_bool,
    "object_verified": _validate_bool,
    "peer_sqlite_committed": _validate_bool,
    "row_count": _validate_non_negative_int,
    "events_enqueued": _validate_non_negative_int,
    "events_delivered": _validate_non_negative_int,
    "missing_event_count": _validate_non_negative_int,
    "dropped_count": _validate_non_negative_int,
    "dropped_total": _validate_non_negative_int,
    "overflow_drop_count": _validate_non_negative_int,
    "sink_error_count": _validate_non_negative_int,
    "truncated_count": _validate_non_negative_int,
    "enqueue_error_count": _validate_non_negative_int,
    "degraded_reasons": _validate_regex(_DEGRADED_REASONS_RE, check_sensitive=False, max_len=128),
    "telemetry_status": _validate_enum(_ALLOWED_TELEMETRY_STATUS),
}


def sanitize_trace_id(raw: str | None, fallback_request_id: str | None = None) -> str:
    """Validate incoming X-Kallah-Trace-Id or mint a safe trace identifier."""
    if isinstance(raw, str) and not _CONTROL_RE.search(raw):
        candidate = raw.strip()
        if _TRACE_ID_RE.fullmatch(candidate) and not _has_sensitive_content(candidate):
            return candidate
    if isinstance(fallback_request_id, str) and not _CONTROL_RE.search(fallback_request_id):
        clean_req = fallback_request_id.strip()
        candidate = f"tr-{clean_req}"
        if clean_req and _TRACE_ID_RE.fullmatch(candidate) and not _has_sensitive_content(candidate):
            return candidate
    return f"tr-{secrets.token_hex(12)}"


def validate_field(key: str, value: Any) -> Any:
    """Validate a single telemetry field against its strict per-field rule."""
    validator = FIELD_VALIDATORS.get(key)
    if validator is None or value is None:
        return None
    return validator(value)


def sanitize_event(payload: dict[str, Any]) -> dict[str, Any]:
    """Filter event dictionary strictly through ALLOWED_FIELDS and FIELD_VALIDATORS."""
    clean: dict[str, Any] = {}
    for key, val in payload.items():
        if key not in ALLOWED_FIELDS:
            continue
        safe_val = validate_field(key, val)
        if safe_val is not None:
            clean[key] = safe_val
    return clean


def serialize_event_with_meta(
    payload: dict[str, Any], *, max_bytes: int = MAX_EVENT_BYTES
) -> tuple[str, bool]:
    """Serialize an allowlisted event into a bounded UTF-8 JSON line.

    Returns ``(json_line, was_truncated)``.
    """
    clean = sanitize_event(payload)
    line = json.dumps(clean, separators=(",", ":"), sort_keys=True, ensure_ascii=True)
    raw = line.encode("utf-8")
    if len(raw) <= max_bytes:
        return line, False
    minimal = {
        "event": clean.get("event", "trace_truncated"),
        "ts_ms": clean.get("ts_ms", _now_ms()),
        "trace_id": clean.get("trace_id"),
        "request_id": clean.get("request_id"),
        "operation_uid": clean.get("operation_uid"),
        "degraded_reasons": DEGRADED_EVENT_TRUNCATED,
        "telemetry_status": "TRUNCATED",
    }
    truncated_line = json.dumps(
        {k: v for k, v in minimal.items() if v is not None},
        separators=(",", ":"),
        sort_keys=True,
        ensure_ascii=True,
    )
    return truncated_line, True


def serialize_event(payload: dict[str, Any]) -> str:
    """Serialize an allowlisted event into a bounded UTF-8 JSON line."""
    line, _ = serialize_event_with_meta(payload)
    return line


def _default_sink(line: str) -> None:
    logger = logging.getLogger("kallah.trace")
    if logger.handlers:
        logger.info("%s", line)
        return
    sys.stderr.write(line + "\n")
    sys.stderr.flush()


class AsyncTraceDispatcher:
    """Bounded, non-blocking background dispatcher with late-failure & missing-event tracking."""

    def __init__(
        self,
        *,
        maxsize: int = DEFAULT_QUEUE_MAXSIZE,
        max_event_bytes: int = MAX_EVENT_BYTES,
        sink: Callable[[str], None] | None = None,
        start_worker: bool = True,
    ) -> None:
        self._maxsize = max(1, int(maxsize))
        self._max_event_bytes = max(128, int(max_event_bytes))
        self._queue: queue.Queue[
            tuple[str, dict[str, Any] | None, dict[str, Any]] | None
        ] = queue.Queue(maxsize=self._maxsize)
        self._sink: Callable[[str], None] = sink or _default_sink
        self._lock = threading.Lock()
        self._enqueued_total = 0
        self._delivered_total = 0
        self._overflow_drop_count = 0
        self._sink_error_count = 0
        self._consecutive_sink_failures = 0
        self._truncated_count = 0
        self._enqueue_error_count = 0
        self._missing_event_count = 0
        self._degraded_pending = False
        self._last_failed_meta: dict[str, Any] = {}
        self._failed_trace_ids: deque[str] = deque(maxlen=64)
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
    def overflow_drop_count(self) -> int:
        with self._lock:
            return self._overflow_drop_count

    @property
    def sink_error_count(self) -> int:
        with self._lock:
            return self._sink_error_count

    @property
    def consecutive_sink_failures(self) -> int:
        with self._lock:
            return self._consecutive_sink_failures

    @property
    def truncated_count(self) -> int:
        with self._lock:
            return self._truncated_count

    @property
    def enqueue_error_count(self) -> int:
        with self._lock:
            return self._enqueue_error_count

    @property
    def missing_event_count(self) -> int:
        with self._lock:
            return self._compute_missing_locked()

    @property
    def dropped_total(self) -> int:
        with self._lock:
            return (
                self._overflow_drop_count
                + self._sink_error_count
                + self._enqueue_error_count
                + self._compute_missing_locked()
            )

    def is_trace_degraded(self, trace_id: str) -> bool:
        with self._lock:
            return trace_id in self._failed_trace_ids

    def _compute_pending_locked(self) -> int:
        return max(0, self._enqueued_total - self._delivered_total - self._sink_error_count)

    def _compute_missing_locked(self) -> int:
        pending = self._compute_pending_locked()
        worker_dead = self._stopped or (self._worker is not None and not self._worker.is_alive())
        if worker_dead and pending > 0:
            return max(self._missing_event_count, pending)
        return self._missing_event_count

    def telemetry_health(self) -> dict[str, Any]:
        with self._lock:
            enqueued = self._enqueued_total
            delivered = self._delivered_total
            overflow = self._overflow_drop_count
            sink_err = self._sink_error_count
            truncated = self._truncated_count
            enq_err = self._enqueue_error_count
            pending = self._compute_pending_locked()
            missing = self._compute_missing_locked()
        reasons: list[str] = []
        if overflow > 0:
            reasons.append(DEGRADED_QUEUE_OVERFLOW)
        if sink_err > 0:
            reasons.append(DEGRADED_SINK_FAILURE)
        if truncated > 0:
            reasons.append(DEGRADED_EVENT_TRUNCATED)
        if enq_err > 0:
            reasons.append(DEGRADED_ENQUEUE_ERROR)
        if missing > 0:
            reasons.append(DEGRADED_MISSING_EVENTS)
        dropped = overflow + sink_err + enq_err + missing
        if reasons:
            status = "TELEMETRY_INCOMPLETE"
        elif pending > 0:
            status = "ENQUEUED"
        else:
            status = "COMPLETE"
        return {
            "events_enqueued": enqueued,
            "events_delivered": delivered,
            "pending_count": pending,
            "missing_event_count": missing,
            "overflow_drop_count": overflow,
            "sink_error_count": sink_err,
            "truncated_count": truncated,
            "enqueue_error_count": enq_err,
            "dropped_total": dropped,
            "degraded_reasons": sorted(reasons),
            "telemetry_status": status,
        }

    def _bump_request_counter(self, request_state: dict[str, Any] | None, key: str) -> None:
        if request_state is None:
            return
        try:
            lock = request_state.get("_lock")
            if lock is not None:
                with lock:
                    request_state[key] = int(request_state.get(key) or 0) + 1
            else:
                request_state[key] = int(request_state.get(key) or 0) + 1
        except Exception:
            pass

    def _record_overflow(self, request_state: dict[str, Any] | None, meta: dict[str, Any]) -> None:
        with self._lock:
            self._overflow_drop_count += 1
            self._degraded_pending = True
            self._last_failed_meta = dict(meta)
            tid = meta.get("trace_id")
            if isinstance(tid, str) and tid:
                self._failed_trace_ids.append(tid)
        self._bump_request_counter(request_state, "overflow_drop_count")

    def _record_enqueue_error(self, request_state: dict[str, Any] | None, meta: dict[str, Any]) -> None:
        with self._lock:
            self._enqueue_error_count += 1
            self._degraded_pending = True
            self._last_failed_meta = dict(meta)
            tid = meta.get("trace_id")
            if isinstance(tid, str) and tid:
                self._failed_trace_ids.append(tid)
        self._bump_request_counter(request_state, "enqueue_error_count")

    def _record_truncated(self, request_state: dict[str, Any] | None) -> None:
        with self._lock:
            self._truncated_count += 1
            self._degraded_pending = True
        self._bump_request_counter(request_state, "truncated_count")

    def _record_sink_error(self, request_state: dict[str, Any] | None, meta: dict[str, Any]) -> None:
        with self._lock:
            self._sink_error_count += 1
            self._consecutive_sink_failures += 1
            self._degraded_pending = True
            self._last_failed_meta = dict(meta)
            tid = meta.get("trace_id")
            if isinstance(tid, str) and tid:
                self._failed_trace_ids.append(tid)
        self._bump_request_counter(request_state, "sink_error_count")

    def enqueue(
        self,
        event_payload: dict[str, Any],
        request_state: dict[str, Any] | None = None,
    ) -> bool:
        """Attempt non-blocking enqueue; never raises or blocks caller."""
        meta = {
            "trace_id": validate_field("trace_id", event_payload.get("trace_id")),
            "request_id": validate_field("request_id", event_payload.get("request_id")),
            "operation_uid": validate_field("operation_uid", event_payload.get("operation_uid")),
        }
        if self._stopped:
            self._record_enqueue_error(request_state, meta)
            return False
        try:
            line, was_truncated = serialize_event_with_meta(
                event_payload, max_bytes=self._max_event_bytes
            )
            if was_truncated:
                self._record_truncated(request_state)
        except Exception:
            self._record_enqueue_error(request_state, meta)
            return False
        try:
            self._queue.put_nowait((line, request_state, meta))
            with self._lock:
                self._enqueued_total += 1
            self._bump_request_counter(request_state, "events_enqueued")
            return True
        except queue.Full:
            self._record_overflow(request_state, meta)
            return False
        except Exception:
            self._record_enqueue_error(request_state, meta)
            return False

    def _emit_line(
        self,
        line: str,
        request_state: dict[str, Any] | None,
        meta: dict[str, Any],
    ) -> None:
        try:
            with self._lock:
                sink = self._sink
            sink(line)
        except Exception:
            self._record_sink_error(request_state, meta)
        else:
            with self._lock:
                self._delivered_total += 1
                self._consecutive_sink_failures = 0
            self._bump_request_counter(request_state, "events_delivered")

    def _maybe_emit_degraded_notice(self) -> None:
        with self._lock:
            if not self._degraded_pending:
                return
            self._degraded_pending = False
            overflow = self._overflow_drop_count
            sink_err = self._sink_error_count
            truncated = self._truncated_count
            enq_err = self._enqueue_error_count
            missing = self._compute_missing_locked()
            meta = dict(self._last_failed_meta)
            sink = self._sink
        reasons: list[str] = []
        if overflow > 0:
            reasons.append(DEGRADED_QUEUE_OVERFLOW)
        if sink_err > 0:
            reasons.append(DEGRADED_SINK_FAILURE)
        if truncated > 0:
            reasons.append(DEGRADED_EVENT_TRUNCATED)
        if enq_err > 0:
            reasons.append(DEGRADED_ENQUEUE_ERROR)
        if missing > 0:
            reasons.append(DEGRADED_MISSING_EVENTS)
        notice = serialize_event({
            "event": "trace_telemetry_degraded",
            "ts_ms": _now_ms(),
            "env": _active_env(),
            "trace_id": meta.get("trace_id"),
            "request_id": meta.get("request_id"),
            "operation_uid": meta.get("operation_uid"),
            "overflow_drop_count": overflow,
            "sink_error_count": sink_err,
            "truncated_count": truncated,
            "enqueue_error_count": enq_err,
            "missing_event_count": missing,
            "dropped_total": overflow + sink_err + enq_err + missing,
            "degraded_reasons": ",".join(sorted(reasons)) if reasons else None,
            "telemetry_status": "TELEMETRY_INCOMPLETE",
        })
        try:
            sink(notice)
        except Exception:
            # Never infinite-loop when the primary sink is down; counters remain recorded.
            pass

    def _drain_loop(self) -> None:
        while True:
            try:
                item = self._queue.get(timeout=0.05)
            except queue.Empty:
                self._maybe_emit_degraded_notice()
                if self._stopped:
                    break
                continue
            try:
                if item is None:
                    self._maybe_emit_degraded_notice()
                    break
                line, req_state, meta = item
                self._emit_line(line, req_state, meta)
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
                pending = self._compute_pending_locked()
            if self._queue.empty() and self._queue.unfinished_tasks == 0 and pending == 0 and not degraded:
                return True
            time.sleep(0.005)
        with self._lock:
            pending = self._compute_pending_locked()
        return self._queue.empty() and self._queue.unfinished_tasks == 0 and pending == 0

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
        with self._lock:
            undelivered = self._compute_pending_locked()
            if undelivered > 0:
                self._missing_event_count = max(self._missing_event_count, undelivered)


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
    max_event_bytes: int = MAX_EVENT_BYTES,
    sink: Callable[[str], None] | None = None,
    start_worker: bool = True,
) -> AsyncTraceDispatcher:
    """Replace the global dispatcher cleanly inside isolated unit tests."""
    global _DISPATCHER
    with _DISPATCHER_LOCK:
        old = _DISPATCHER
        _DISPATCHER = AsyncTraceDispatcher(
            maxsize=maxsize,
            max_event_bytes=max_event_bytes,
            sink=sink,
            start_worker=start_worker,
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
    route_template: str | None = None,
) -> dict[str, Any]:
    """Initialize request trace state on the current ContextVar with reset tokens."""
    trace_id = sanitize_trace_id(incoming_trace_id, fallback_request_id=request_id)
    safe_route = resolve_route_template(route_template)
    try:
        disp = get_dispatcher()
        sink_baseline = disp.sink_error_count
        missing_baseline = disp.missing_event_count
    except Exception:
        sink_baseline = 0
        missing_baseline = 0
    state: dict[str, Any] = {
        "trace_id": trace_id,
        "request_id": request_id,
        "started_ns": time.monotonic_ns(),
        "method": method,
        "route_template": safe_route,
        "sync_engine": None,
        "domain": None,
        "events_enqueued": 0,
        "events_delivered": 0,
        "overflow_drop_count": 0,
        "sink_error_count": 0,
        "truncated_count": 0,
        "enqueue_error_count": 0,
        "_sink_error_baseline": sink_baseline,
        "_missing_baseline": missing_baseline,
        "_lock": threading.Lock(),
        "env": _active_env(),
    }
    req_token = _REQUEST_STATE.set(state)
    op_token = _OPERATION_SCOPE.set(None)
    state["_tokens"] = (req_token, op_token)
    return state


def reset_request_trace(tokens: Any = None) -> None:
    """Restore ContextVars via their exact reset tokens; never raises."""
    try:
        pair = tokens
        if isinstance(pair, dict):
            pair = pair.get("_tokens")
        elif pair is None:
            current = _REQUEST_STATE.get()
            if isinstance(current, dict):
                pair = current.get("_tokens")
        if isinstance(pair, tuple) and len(pair) == 2:
            req_token, op_token = pair
            try:
                _OPERATION_SCOPE.reset(op_token)
            except (ValueError, TypeError):
                _OPERATION_SCOPE.set(None)
            try:
                _REQUEST_STATE.reset(req_token)
            except (ValueError, TypeError):
                _REQUEST_STATE.set(None)
            return
        _OPERATION_SCOPE.set(None)
        _REQUEST_STATE.set(None)
    except Exception:
        try:
            _OPERATION_SCOPE.set(None)
            _REQUEST_STATE.set(None)
        except Exception:
            pass


@contextmanager
def request_trace_context(
    *,
    incoming_trace_id: str | None = None,
    request_id: str | None = None,
    method: str | None = None,
    route_template: str | None = None,
):
    """Scoped request/background trace context with guaranteed ContextVar token cleanup."""
    state = start_request_trace(
        incoming_trace_id=incoming_trace_id,
        request_id=request_id,
        method=method,
        route_template=route_template,
    )
    tokens = state.get("_tokens")
    try:
        yield state
    finally:
        reset_request_trace(tokens)


def get_request_trace_state() -> dict[str, Any] | None:
    return _REQUEST_STATE.get()


def get_operation_trace_scope() -> dict[str, Any] | None:
    return _OPERATION_SCOPE.get()


def set_request_route_template(url_rule: Any) -> None:
    """Update the active request trace's normalized route template safely."""
    try:
        state = _REQUEST_STATE.get()
        if state is None:
            return
        state["route_template"] = resolve_route_template(url_rule)
    except Exception:
        pass


def tag_request_trace(*, sync_engine: str | None = None, domain: str | None = None) -> None:
    """Attach sync engine / domain tags to the active request trace state."""
    try:
        state = _REQUEST_STATE.get()
        if state is None:
            return
        if sync_engine is not None:
            state["sync_engine"] = sync_engine
        if domain is not None:
            state["domain"] = domain
    except Exception:
        pass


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
        try:
            _OPERATION_SCOPE.reset(token)
        except (ValueError, TypeError):
            _OPERATION_SCOPE.set(parent)


def update_operation_trace(**fields: Any) -> None:
    """Update only the currently active operation scope dict."""
    try:
        scope = _OPERATION_SCOPE.get()
        if scope is None:
            return
        for key, value in fields.items():
            if value is not None:
                scope[key] = value
    except Exception:
        pass


def _request_degradation_summary(req: dict[str, Any] | None) -> tuple[int, list[str], dict[str, int]]:
    if req is None:
        return 0, [], {
            "overflow_drop_count": 0,
            "sink_error_count": 0,
            "truncated_count": 0,
            "enqueue_error_count": 0,
            "missing_event_count": 0,
        }
    lock = req.get("_lock")
    if lock is not None:
        with lock:
            overflow = int(req.get("overflow_drop_count") or 0)
            sink_err = int(req.get("sink_error_count") or 0)
            truncated = int(req.get("truncated_count") or 0)
            enq_err = int(req.get("enqueue_error_count") or 0)
    else:
        overflow = int(req.get("overflow_drop_count") or 0)
        sink_err = int(req.get("sink_error_count") or 0)
        truncated = int(req.get("truncated_count") or 0)
        enq_err = int(req.get("enqueue_error_count") or 0)
    missing = 0
    try:
        disp = get_dispatcher()
        disp_sink_delta = max(
            0, disp.sink_error_count - int(req.get("_sink_error_baseline") or 0)
        )
        # If the async sink is actively failing (consecutive failures > 0), surface
        # degradation on subsequent requests too so sink outage cannot hide behind
        # asynchronous timing.
        sink_err = max(sink_err, disp_sink_delta, disp.consecutive_sink_failures)
        missing = max(0, disp.missing_event_count - int(req.get("_missing_baseline") or 0))
    except Exception:
        pass
    reasons: list[str] = []
    if overflow > 0:
        reasons.append(DEGRADED_QUEUE_OVERFLOW)
    if sink_err > 0:
        reasons.append(DEGRADED_SINK_FAILURE)
    if truncated > 0:
        reasons.append(DEGRADED_EVENT_TRUNCATED)
    if enq_err > 0:
        reasons.append(DEGRADED_ENQUEUE_ERROR)
    if missing > 0:
        reasons.append(DEGRADED_MISSING_EVENTS)
    dropped = overflow + sink_err + enq_err + missing
    return dropped, sorted(reasons), {
        "overflow_drop_count": overflow,
        "sink_error_count": sink_err,
        "truncated_count": truncated,
        "enqueue_error_count": enq_err,
        "missing_event_count": missing,
    }


def snapshot_correlation() -> dict[str, Any]:
    """Capture an immutable snapshot of request + active operation correlation."""
    snap: dict[str, Any] = {"env": _active_env()}
    try:
        req = _REQUEST_STATE.get()
        if req:
            for key in (
                "trace_id",
                "request_id",
                "sync_engine",
                "domain",
                "method",
                "route_template",
                "env",
            ):
                if req.get(key) is not None:
                    snap[key] = req[key]
        op = _OPERATION_SCOPE.get()
        if op:
            for key, value in op.items():
                if value is not None:
                    snap[key] = value
    except Exception:
        pass
    return snap


def emit_trace(event: str, **fields: Any) -> bool:
    """Emit a single allowlisted, non-blocking structured trace event."""
    try:
        req = _REQUEST_STATE.get()
        payload = snapshot_correlation()
        payload.update(fields)
        payload["event"] = event
        payload.setdefault("ts_ms", _now_ms())
        dropped, reasons, counts = _request_degradation_summary(req)
        if reasons:
            payload.setdefault("dropped_count", dropped)
            payload.setdefault("overflow_drop_count", counts["overflow_drop_count"])
            payload.setdefault("sink_error_count", counts["sink_error_count"])
            payload.setdefault("truncated_count", counts["truncated_count"])
            payload.setdefault("enqueue_error_count", counts["enqueue_error_count"])
            payload.setdefault("missing_event_count", counts["missing_event_count"])
            payload.setdefault("degraded_reasons", ",".join(reasons))
            payload.setdefault("telemetry_status", "TELEMETRY_INCOMPLETE")
        return get_dispatcher().enqueue(payload, request_state=req)
    except Exception:
        try:
            get_dispatcher()._record_enqueue_error(_REQUEST_STATE.get(), {})
        except Exception:
            pass
        return False


def finish_request_trace(*, status_code: int) -> tuple[str, int, list[str]]:
    """Emit request transport trace event and return (trace_id, dropped_count, degraded_reasons).

    Never emits ``COMPLETE`` while asynchronous delivery is still in-flight:
    emits ``ENQUEUED`` when all events so far entered the queue cleanly, or
    ``TELEMETRY_INCOMPLETE`` whenever any overflow, sink failure, truncation,
    enqueue error, or missing event is known.
    """
    try:
        req = _REQUEST_STATE.get()
        if req is None:
            return "", 0, []
        elapsed_ms = round((time.monotonic_ns() - int(req.get("started_ns") or 0)) / 1_000_000, 2)
        dropped, reasons, counts = _request_degradation_summary(req)
        enqueued = emit_trace(
            "api_transport",
            stage="response",
            status_code=int(status_code),
            duration_ms=elapsed_ms,
            events_enqueued=int(req.get("events_enqueued") or 0) + 1,
            dropped_count=dropped if dropped > 0 else None,
            overflow_drop_count=counts["overflow_drop_count"] if counts["overflow_drop_count"] > 0 else None,
            sink_error_count=counts["sink_error_count"] if counts["sink_error_count"] > 0 else None,
            truncated_count=counts["truncated_count"] if counts["truncated_count"] > 0 else None,
            enqueue_error_count=counts["enqueue_error_count"] if counts["enqueue_error_count"] > 0 else None,
            missing_event_count=counts["missing_event_count"] if counts["missing_event_count"] > 0 else None,
            degraded_reasons=",".join(reasons) if reasons else None,
            telemetry_status="TELEMETRY_INCOMPLETE" if reasons else "ENQUEUED",
        )
        dropped, reasons, _ = _request_degradation_summary(req)
        if not enqueued and not reasons:
            reasons = [DEGRADED_ENQUEUE_ERROR]
            dropped = max(dropped, 1)
        return str(req.get("trace_id") or ""), dropped, reasons
    except Exception:
        req = _REQUEST_STATE.get()
        trace_id = str(req.get("trace_id") or "") if isinstance(req, dict) else ""
        return trace_id, 1, [DEGRADED_ENQUEUE_ERROR]
