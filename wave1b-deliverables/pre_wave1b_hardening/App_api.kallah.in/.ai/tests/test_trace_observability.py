"""Wave 1A + Pre-Wave-1B Hardening unit & real Flask/SQLAlchemy integration tests.

Verifies:
1. True DBAPI commit/rollback/invalidation truth (never pool checkin as proof)
   across direct engine.begin(), explicit commits, multiple transactions on one
   connection, commit failures, rollback failures, and connection invalidation.
2. Flask teardown_request ContextVar token cleanup across consecutive requests,
   exceptions, concurrent threads, and background request_trace_context scopes.
3. Strict field-specific telemetry validation and normalized route templates,
   preserving all 168 legitimate registered Flask routes (including
   /api/v1/devices/secret-access/*) while blocking sensitive values in data
   fields and raw URLs.
4. Blanket callback and dispatcher failure isolation (diagnostics never alter
   DB transactions or HTTP API responses).
5. Distinct degradation accounting for QUEUE_OVERFLOW, SINK_FAILURE,
   EVENT_TRUNCATED, ENQUEUE_ERROR, and MISSING_EVENTS — including late
   asynchronous sink failures occurring AFTER HTTP response return so
   incomplete telemetry never falsely reports COMPLETE.
6. Unchanged HTTP JSON envelopes, R2 presign-vs-verification separation, and
   coverage across all six sync engines.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import StaticPool

from app import create_app
from app.core import database as db_mod
from app.core import tracing
from app.integrations.r2 import wrap_r2_client


def _parse_events(lines: list[str]) -> list[dict]:
    return [json.loads(line) for line in lines]


class _FaultySQLiteConn:
    """Thin wrapper around a real sqlite3.Connection to inject DBAPI failures."""

    def __init__(self, real_conn, *, fail_commit: bool = False, fail_rollback: bool = False):
        self._real = real_conn
        self.fail_commit = fail_commit
        self.fail_rollback = fail_rollback

    def commit(self):
        if self.fail_commit:
            raise sqlite3.OperationalError("simulated DBAPI commit failure")
        return self._real.commit()

    def rollback(self):
        if self.fail_rollback:
            raise sqlite3.OperationalError("simulated DBAPI rollback failure")
        return self._real.rollback()

    def __getattr__(self, name: str):
        return getattr(self._real, name)


class _FakeR2Client:
    def __init__(self, *, fail_head: bool = False):
        self.fail_head = fail_head

    def generate_presigned_url(self, ClientMethod, Params=None, **kwargs):
        return "https://r2.example.invalid/bucket/obj?X-Amz-Signature=deadbeef&X-Amz-Credential=AKIASECRET"

    def head_object(self, **kwargs):
        if self.fail_head:
            raise RuntimeError("404 NotFound")
        return {"ContentLength": 1234}

    def put_object(self, **kwargs):
        return {"ETag": '"abc"'}

    def get_object(self, **kwargs):
        return {"Body": b"data"}


class TraceCoreAndValidationTests(unittest.TestCase):
    def setUp(self):
        self.lines: list[str] = []
        self.lock = threading.Lock()

        def sink(line: str) -> None:
            with self.lock:
                self.lines.append(line)

        self.disp = tracing.configure_dispatcher_for_tests(maxsize=128, sink=sink)

    def tearDown(self):
        tracing.reset_request_trace()
        self.disp.shutdown(timeout_s=0.1)

    def test_trace_id_sanitization_and_rejection_of_sensitive_values(self):
        self.assertEqual(tracing.sanitize_trace_id("tr-dev-01_abc.9"), "tr-dev-01_abc.9")
        for unsafe in (
            "bad\r\ninjected",
            "alice@shop.in",
            "Bearer secret-token",
            "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig",
            "9876543210",
            "short",
        ):
            minted = tracing.sanitize_trace_id(unsafe, fallback_request_id="req12345678")
            self.assertEqual(minted, "tr-req12345678", msg=f"unsafe trace_id accepted: {unsafe}")

    def test_field_specific_validation_blocks_sensitive_values_even_in_allowlisted_fields(self):
        event = tracing.sanitize_event({
            "event": "sync_operation_completed",
            "ts_ms": 1700000000000,
            "env": "DEV",
            "method": "post",
            "route_template": "/api/v1/sales/<int:document_id>",
            "path": "/api/v1/sales/999?phone=9876543210",  # forbidden key
            "sync_engine": "business_v2",
            "domain": "alice@customer.in",  # email in allowlisted field -> rejected
            "operation_uid": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig",  # JWT -> rejected
            "origin_operation_uid": "Bearer topsecret123",  # bearer -> rejected
            "installation_uid": "+919876543210",  # phone -> rejected
            "aggregate_uid": "9876543210",  # raw 10-digit phone -> rejected
            "aggregate_kind": "SELECT * FROM users",  # SQL -> rejected
            "r2_bucket": "https://r2.example/?X-Amz-Signature=abc",  # signed URL -> rejected
            "error_code": "PRAGMA key='secret'",  # SQLCipher key -> rejected
            "request_hash": "a" * 64,  # valid hex64
            "tx_id": "0123456789abcdef",  # valid hex tx_id
            "local_seq": True,  # bool rejected for int field
            "row_count": -5,  # negative rejected
            "duration_ms": float("nan"),  # non-finite rejected
            "commit_confirmed": "yes",  # non-bool rejected
            "customer_name": "Secret Person",  # non-allowlisted key
            "authorization": "Bearer abc",  # non-allowlisted key
        })
        self.assertEqual(event["event"], "sync_operation_completed")
        self.assertEqual(event["env"], "dev")
        self.assertEqual(event["method"], "POST")
        self.assertEqual(event["route_template"], "/api/v1/sales/<int:document_id>")
        self.assertEqual(event["request_hash"], "a" * 64)
        self.assertEqual(event["tx_id"], "0123456789abcdef")
        for stripped in (
            "path", "domain", "operation_uid", "origin_operation_uid",
            "installation_uid", "aggregate_uid", "aggregate_kind", "r2_bucket",
            "error_code", "local_seq", "row_count", "duration_ms",
            "commit_confirmed", "customer_name", "authorization",
        ):
            self.assertNotIn(stripped, event, msg=f"unsafe field leaked: {stripped}={event.get(stripped)}")
        serialized = json.dumps(event)
        for leak in ("alice@customer.in", "eyJhbGci", "topsecret123", "9876543210", "SELECT", "X-Amz", "PRAGMA", "Secret Person"):
            self.assertNotIn(leak, serialized)

    def test_route_template_normalization_preserves_legitimate_secret_access_routes(self):
        class _Rule:
            def __init__(self, rule: str):
                self.rule = rule

        for safe_rule in (
            "/api/v1/sync/v2/commands",
            "/api/v1/sales/<int:doc_id>",
            "/api/v1/devices/secret-access/request",
            "/api/v1/devices/secret-access/verify",
            "/api/v1/devices/secret-access/recovery/request",
            "/api/v1/devices/secret-access/recovery/verify",
        ):
            self.assertEqual(tracing.resolve_route_template(_Rule(safe_rule)), safe_rule)
            self.assertEqual(tracing.validate_field("route_template", safe_rule), safe_rule)

        for unsafe_path in (
            None,
            "/api/v1/users/alice@x.com",
            "/api/v1/search?q=secret",
            "/api/v1/../etc/passwd",
            "/api/v1/devices/9876543210",
            "/api/v1/auth/eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig",
        ):
            self.assertEqual(tracing.resolve_route_template(unsafe_path), "<unmatched>")

    def test_distinct_degradation_queue_overflow(self):
        disp = tracing.configure_dispatcher_for_tests(maxsize=2, sink=lambda _: None, start_worker=False)
        try:
            with tracing.request_trace_context(
                incoming_trace_id="tr-overflow-test-1",
                request_id="reqoverflow1",
                method="POST",
                route_template="/api/v1/sync/v2/commands",
            ):
                self.assertTrue(tracing.emit_trace("sync_operation_completed", stage="sync_v2_commands"))
                self.assertTrue(tracing.emit_trace("sync_operation_completed", stage="sync_v2_commands"))
                self.assertFalse(tracing.emit_trace("sync_operation_completed", stage="sync_v2_commands"))
                trace_id, dropped, reasons = tracing.finish_request_trace(status_code=200)
                self.assertEqual(trace_id, "tr-overflow-test-1")
                self.assertGreaterEqual(dropped, 2)
                self.assertEqual(reasons, [tracing.DEGRADED_QUEUE_OVERFLOW])
            health = disp.telemetry_health()
            self.assertGreaterEqual(health["overflow_drop_count"], 2)
            self.assertEqual(health["sink_error_count"], 0)
            self.assertEqual(health["truncated_count"], 0)
            self.assertEqual(health["enqueue_error_count"], 0)
            self.assertEqual(health["telemetry_status"], "TELEMETRY_INCOMPLETE")
        finally:
            disp.shutdown(timeout_s=0.05)

    def test_late_async_sink_failure_cannot_falsely_report_complete(self):
        gate = threading.Event()
        delivered_lines: list[str] = []

        def delayed_failing_sink(line: str) -> None:
            gate.wait(timeout=1.0)
            obj = json.loads(line)
            if obj.get("event") == "trace_telemetry_degraded":
                delivered_lines.append(line)
                return
            raise RuntimeError("late sink outage after HTTP response")

        disp = tracing.configure_dispatcher_for_tests(
            maxsize=32, sink=delayed_failing_sink, start_worker=True
        )
        try:
            with tracing.request_trace_context(
                incoming_trace_id="tr-latesink-0001",
                request_id="reqlatesink1",
                method="POST",
                route_template="/api/v1/sync/v2/commands",
            ):
                self.assertTrue(tracing.emit_trace("db_commit_confirmed", stage="database", commit_confirmed=True))
                # Finish request BEFORE background worker runs sink!
                _, dropped_before, reasons_before = tracing.finish_request_trace(status_code=200)
                self.assertEqual(dropped_before, 0)
                self.assertEqual(reasons_before, [])
            # While async delivery is in flight, health MUST NOT claim COMPLETE!
            in_flight_health = disp.telemetry_health()
            self.assertEqual(in_flight_health["telemetry_status"], "ENQUEUED")
            self.assertGreater(in_flight_health["pending_count"], 0)

            # Release sink -> late failure occurs AFTER request finished
            gate.set()
            disp.flush(timeout_s=0.5)
            after_health = disp.telemetry_health()
            self.assertEqual(after_health["telemetry_status"], "TELEMETRY_INCOMPLETE")
            self.assertGreaterEqual(after_health["sink_error_count"], 2)
            self.assertIn(tracing.DEGRADED_SINK_FAILURE, after_health["degraded_reasons"])
            self.assertTrue(disp.is_trace_degraded("tr-latesink-0001"))

            # Correlated degraded notice must reference the failed trace_id
            degraded_events = _parse_events(delivered_lines)
            self.assertTrue(any(
                e.get("event") == "trace_telemetry_degraded"
                and e.get("trace_id") == "tr-latesink-0001"
                and e.get("telemetry_status") == "TELEMETRY_INCOMPLETE"
                for e in degraded_events
            ))

            # Subsequent request while sink is still failing sees SINK_FAILURE immediately
            with tracing.request_trace_context(
                incoming_trace_id="tr-latesink-0002",
                request_id="reqlatesink2",
                method="GET",
                route_template="/",
            ):
                _, dropped_next, reasons_next = tracing.finish_request_trace(status_code=200)
                self.assertGreaterEqual(dropped_next, 1)
                self.assertIn(tracing.DEGRADED_SINK_FAILURE, reasons_next)
        finally:
            gate.set()
            disp.shutdown(timeout_s=0.1)

    def test_missing_undelivered_events_on_stopped_dispatcher_reported_incomplete(self):
        disp = tracing.configure_dispatcher_for_tests(
            maxsize=16, sink=lambda _: None, start_worker=False
        )
        try:
            with tracing.request_trace_context(
                incoming_trace_id="tr-missing-ev-01",
                request_id="reqmissing01",
                method="POST",
                route_template="/api/v1/sync/v2/commands",
            ):
                self.assertTrue(tracing.emit_trace("sync_operation_completed", stage="sync_v2_commands"))
                tracing.finish_request_trace(status_code=200)
            # Worker never ran -> events still pending, NOT COMPLETE
            h_before = disp.telemetry_health()
            self.assertEqual(h_before["telemetry_status"], "ENQUEUED")
            self.assertEqual(h_before["pending_count"], 2)
            # Shutting down with undelivered items marks them MISSING_EVENTS
            disp.shutdown(timeout_s=0.02)
            h_after = disp.telemetry_health()
            self.assertEqual(h_after["telemetry_status"], "TELEMETRY_INCOMPLETE")
            self.assertEqual(h_after["missing_event_count"], 2)
            self.assertIn(tracing.DEGRADED_MISSING_EVENTS, h_after["degraded_reasons"])
        finally:
            disp.shutdown(timeout_s=0.02)

    def test_distinct_degradation_event_truncation(self):
        captured: list[str] = []
        disp = tracing.configure_dispatcher_for_tests(
            maxsize=32, max_event_bytes=360, sink=captured.append, start_worker=True
        )
        try:
            with tracing.request_trace_context(
                incoming_trace_id="tr-truncate-test-1",
                request_id="reqtruncate1",
                method="POST",
                route_template="/api/v1/sync/v2/commands",
            ):
                tracing.emit_trace(
                    "sync_operation_completed",
                    stage="sync_v2_commands",
                    sync_engine="business_v2",
                    domain="sales_document",
                    operation_uid="op-trunc-0001-aaaa-bbbb-cccc-dddd-eeee",
                    installation_uid="inst-trunc-0001-aaaa-bbbb-cccc",
                    aggregate_kind="sales_document",
                    aggregate_uid="agg-trunc-0001-aaaa-bbbb-cccc-dddd-eeee",
                    request_hash="b" * 64,
                )
                _, dropped, reasons = tracing.finish_request_trace(status_code=200)
                self.assertEqual(dropped, 0)
                self.assertIn(tracing.DEGRADED_EVENT_TRUNCATED, reasons)
            disp.flush(timeout_s=0.25)
            events = _parse_events(captured)
            self.assertTrue(any(e.get("telemetry_status") == "TRUNCATED" for e in events))
            transport = [e for e in events if e.get("event") == "api_transport"]
            self.assertTrue(transport)
            self.assertEqual(transport[0].get("telemetry_status"), "TELEMETRY_INCOMPLETE")
            self.assertIn(tracing.DEGRADED_EVENT_TRUNCATED, transport[0].get("degraded_reasons", ""))
            health = disp.telemetry_health()
            self.assertGreaterEqual(health["truncated_count"], 1)
            self.assertEqual(health["overflow_drop_count"], 0)
            self.assertEqual(health["telemetry_status"], "TELEMETRY_INCOMPLETE")
        finally:
            disp.shutdown(timeout_s=0.05)

    def test_distinct_degradation_enqueue_error(self):
        disp = tracing.configure_dispatcher_for_tests(maxsize=16, sink=lambda _: None, start_worker=True)
        try:
            with tracing.request_trace_context(
                incoming_trace_id="tr-enqerr-test-1",
                request_id="reqenqerr001",
                method="GET",
                route_template="/",
            ):
                with patch.object(tracing, "serialize_event_with_meta", side_effect=RuntimeError("serialize boom")):
                    self.assertFalse(tracing.emit_trace("sync_operation_completed", stage="sync_v2_commands"))
                _, dropped, reasons = tracing.finish_request_trace(status_code=200)
                self.assertGreaterEqual(dropped, 1)
                self.assertIn(tracing.DEGRADED_ENQUEUE_ERROR, reasons)
            health = disp.telemetry_health()
            self.assertEqual(health["enqueue_error_count"], 1)
            self.assertEqual(health["telemetry_status"], "TELEMETRY_INCOMPLETE")
        finally:
            disp.shutdown(timeout_s=0.05)

    def test_background_and_concurrent_context_isolation(self):
        errors: list[str] = []

        def worker(idx: int) -> None:
            tid = f"tr-bg-worker-{idx:02d}"
            with tracing.request_trace_context(
                incoming_trace_id=tid,
                request_id=f"reqbg{idx:04d}",
                method="POST",
                route_template="/api/v1/sync/v2/commands",
            ):
                with tracing.operation_trace_scope(operation_uid=f"op-bg-{idx:02d}", local_seq=idx + 1):
                    time.sleep(0.005)
                    snap = tracing.snapshot_correlation()
                    if snap.get("trace_id") != tid or snap.get("operation_uid") != f"op-bg-{idx:02d}":
                        errors.append(f"mismatch in worker {idx}: {snap}")
                    tracing.emit_trace("sync_operation_completed", stage="sync_v2_commands")
            if tracing.get_request_trace_state() is not None or tracing.get_operation_trace_scope() is not None:
                errors.append(f"context leaked after worker {idx}")

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.disp.flush(timeout_s=0.25)
        events = _parse_events(self.lines)
        self.assertEqual(len(events), 8)
        self.assertEqual({e["trace_id"] for e in events}, {f"tr-bg-worker-{i:02d}" for i in range(8)})
        self.assertEqual(self.disp.telemetry_health()["telemetry_status"], "COMPLETE")

    def test_r2_presign_vs_object_verification_separation(self):
        client = wrap_r2_client(_FakeR2Client())
        with tracing.request_trace_context(
            incoming_trace_id="tr-r2-check-01",
            request_id="reqr2check01",
            method="POST",
            route_template="/api/v1/media/upload-url",
        ):
            url = client.generate_presigned_url(
                "put_object", Params={"Bucket": "kallah-dev-media", "Key": "catalog/products/1/a.webp"}
            )
            self.assertIn("X-Amz-Signature", url)
            client.head_object(Bucket="kallah-dev-media", Key="catalog/products/1/a.webp")
            client.put_object(Bucket="kallah-dev-media", Key="catalog/products/1/a.webp", Body=b"x")
            client.get_object(Bucket="kallah-dev-media", Key="catalog/products/1/a.webp")

        failing = wrap_r2_client(_FakeR2Client(fail_head=True))
        with tracing.request_trace_context(
            incoming_trace_id="tr-r2-check-02",
            request_id="reqr2check02",
            method="POST",
            route_template="/api/v1/media/manifest",
        ):
            with self.assertRaises(RuntimeError):
                failing.head_object(Bucket="kallah-dev-media", Key="catalog/products/1/missing.webp")

        self.disp.flush(timeout_s=0.25)
        raw_blob = "\n".join(self.lines)
        self.assertNotIn("X-Amz-Signature", raw_blob)
        self.assertNotIn("AKIASECRET", raw_blob)
        events = _parse_events(self.lines)
        by_name = {e["event"]: e for e in events}
        self.assertFalse(by_name["r2_presign_issued"]["object_verified"])
        self.assertFalse(by_name["r2_presign_issued"]["transfer_verified"])
        self.assertTrue(by_name["r2_object_verified"]["object_verified"])
        self.assertTrue(by_name["r2_object_written"]["object_verified"])
        self.assertTrue(by_name["r2_object_read"]["object_verified"])
        self.assertFalse(by_name["r2_operation_failed"]["object_verified"])


class SQLAlchemyTransactionTracingIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.lines: list[str] = []
        self.lock = threading.Lock()

        def sink(line: str) -> None:
            with self.lock:
                self.lines.append(line)

        self.disp = tracing.configure_dispatcher_for_tests(maxsize=256, sink=sink)

    def tearDown(self):
        tracing.reset_request_trace()
        self.disp.shutdown(timeout_s=0.1)

    def _events(self) -> list[dict]:
        self.disp.flush(timeout_s=0.25)
        with self.lock:
            return _parse_events(list(self.lines))

    def test_direct_engine_begin_emits_post_commit_confirmation(self):
        engine = create_engine("sqlite:///:memory:", poolclass=StaticPool, future=True)
        db_mod.attach_transaction_tracing(engine)
        try:
            with tracing.request_trace_context(
                incoming_trace_id="tr-sa-direct-01",
                request_id="reqsadirect1",
                method="POST",
                route_template="/api/v1/sync/v2/commands",
            ):
                with engine.begin() as conn:
                    conn.execute(text("CREATE TABLE items (id INTEGER PRIMARY KEY, val TEXT)"))
                    conn.execute(text("INSERT INTO items (id, val) VALUES (1, 'ok')"))
            with engine.connect() as conn:
                self.assertEqual(conn.execute(text("SELECT COUNT(*) FROM items")).scalar_one(), 1)
            commits = [e for e in self._events() if e.get("event") == "db_commit_confirmed"]
            self.assertEqual(len(commits), 1)
            self.assertTrue(commits[0]["commit_confirmed"])
            self.assertEqual(commits[0]["tx_outcome"], "committed")
            self.assertEqual(commits[0]["trace_id"], "tr-sa-direct-01")
        finally:
            engine.dispose()

    def test_explicit_commits_and_multiple_transactions_on_one_connection_before_checkin(self):
        engine = create_engine("sqlite:///:memory:", poolclass=StaticPool, future=True)
        db_mod.attach_transaction_tracing(engine)
        try:
            with engine.begin() as conn:
                conn.execute(text("CREATE TABLE multi_tx (id INTEGER PRIMARY KEY)"))
            self.disp.flush(timeout_s=0.2)
            with self.lock:
                self.lines.clear()

            with tracing.request_trace_context(
                incoming_trace_id="tr-sa-multi-01",
                request_id="reqsamulti01",
                method="POST",
                route_template="/api/v1/sync/v2/commands",
            ):
                with engine.connect() as conn:
                    with tracing.operation_trace_scope(operation_uid="op-multi-1"):
                        with conn.begin():
                            conn.execute(text("INSERT INTO multi_tx (id) VALUES (1)"))
                    ev1 = [e for e in self._events() if e.get("event") == "db_commit_confirmed"]
                    self.assertEqual(len(ev1), 1)
                    self.assertEqual(ev1[0]["operation_uid"], "op-multi-1")

                    with tracing.operation_trace_scope(operation_uid="op-multi-2"):
                        with conn.begin():
                            conn.execute(text("INSERT INTO multi_tx (id) VALUES (2)"))
                    with tracing.operation_trace_scope(operation_uid="op-multi-3"):
                        conn.execute(text("INSERT INTO multi_tx (id) VALUES (3)"))
                        conn.commit()

                    ev_all = [e for e in self._events() if e.get("event") == "db_commit_confirmed"]
                    self.assertEqual(len(ev_all), 3)
                    self.assertEqual(len({e["tx_id"] for e in ev_all}), 3)
                    self.assertEqual(
                        [e["operation_uid"] for e in ev_all],
                        ["op-multi-1", "op-multi-2", "op-multi-3"],
                    )
            with engine.connect() as conn:
                self.assertEqual(conn.execute(text("SELECT COUNT(*) FROM multi_tx")).scalar_one(), 3)
        finally:
            engine.dispose()

    def test_commit_failure_emits_db_commit_failed_and_never_confirms(self):
        fail_flag = {"commit": False}

        def creator():
            return _FaultySQLiteConn(sqlite3.connect(":memory:"), fail_commit=fail_flag["commit"])

        engine = create_engine("sqlite://", creator=creator, future=True)
        db_mod.attach_transaction_tracing(engine)
        try:
            fail_flag["commit"] = True
            with tracing.request_trace_context(
                incoming_trace_id="tr-sa-commitfail",
                request_id="reqsacomfail",
                method="POST",
                route_template="/api/v1/sync/v2/commands",
            ):
                with tracing.operation_trace_scope(operation_uid="op-commit-fail"):
                    with self.assertRaises(OperationalError):
                        with db_mod.begin_transaction(engine) as conn:
                            conn.execute(text("SELECT 1"))
            events = self._events()
            self.assertEqual([e for e in events if e.get("event") == "db_commit_confirmed"], [])
            failed = [e for e in events if e.get("event") == "db_commit_failed"]
            self.assertEqual(len(failed), 1)
            self.assertFalse(failed[0]["commit_confirmed"])
            self.assertEqual(failed[0]["tx_outcome"], "commit_failed")
            self.assertEqual(failed[0]["error_code"], "OperationalError")
            self.assertEqual(failed[0]["operation_uid"], "op-commit-fail")
        finally:
            engine.dispose()

    def test_connection_invalidation_mid_transaction_emits_invalidated_and_never_confirms(self):
        engine = create_engine("sqlite:///:memory:", future=True)
        db_mod.attach_transaction_tracing(engine)
        try:
            with tracing.request_trace_context(
                incoming_trace_id="tr-sa-invalid-01",
                request_id="reqsainval01",
                method="POST",
                route_template="/api/v1/sync/v2/commands",
            ):
                with tracing.operation_trace_scope(operation_uid="op-inv-1"):
                    with engine.connect() as conn:
                        conn.execute(text("CREATE TABLE inv_t (id INT)"))
                        conn.execute(text("INSERT INTO inv_t VALUES (99)"))
                        conn.invalidate()
            events = self._events()
            self.assertEqual([e for e in events if e.get("event") == "db_commit_confirmed"], [])
            invalidated = [e for e in events if e.get("event") == "db_connection_invalidated"]
            self.assertEqual(len(invalidated), 1)
            self.assertFalse(invalidated[0]["commit_confirmed"])
            self.assertEqual(invalidated[0]["tx_outcome"], "invalidated")
            self.assertEqual(invalidated[0]["operation_uid"], "op-inv-1")
        finally:
            engine.dispose()

    def test_rollback_and_rollback_failure_recorded_accurately(self):
        engine = create_engine("sqlite:///:memory:", poolclass=StaticPool, future=True)
        db_mod.attach_transaction_tracing(engine)
        try:
            with engine.begin() as conn:
                conn.execute(text("CREATE TABLE rb_t (id INT)"))
            self.disp.flush(timeout_s=0.2)
            with self.lock:
                self.lines.clear()

            with tracing.request_trace_context(
                incoming_trace_id="tr-sa-rollback-1",
                request_id="reqsarollbk1",
                method="POST",
                route_template="/api/v1/sync/v2/commands",
            ):
                with tracing.operation_trace_scope(operation_uid="op-rb-clean"):
                    with self.assertRaises(ValueError):
                        with db_mod.begin_transaction(engine) as conn:
                            conn.execute(text("INSERT INTO rb_t VALUES (1)"))
                            raise ValueError("business rejection")
            with engine.connect() as conn:
                self.assertEqual(conn.execute(text("SELECT COUNT(*) FROM rb_t")).scalar_one(), 0)
            events = self._events()
            self.assertEqual([e for e in events if e.get("event") == "db_commit_confirmed"], [])
            rollbacks = [e for e in events if e.get("event") == "db_rollback" and e.get("operation_uid") == "op-rb-clean"]
            self.assertEqual(len(rollbacks), 1)
            self.assertFalse(rollbacks[0]["commit_confirmed"])
            self.assertEqual(rollbacks[0]["tx_outcome"], "rolled_back")
        finally:
            engine.dispose()

        with self.lock:
            self.lines.clear()

        created: list[_FaultySQLiteConn] = []

        def failing_rb_creator():
            conn_obj = _FaultySQLiteConn(sqlite3.connect(":memory:"), fail_rollback=False)
            created.append(conn_obj)
            return conn_obj

        rb_engine = create_engine("sqlite://", creator=failing_rb_creator, future=True)
        db_mod.attach_transaction_tracing(rb_engine)
        try:
            with tracing.request_trace_context(
                incoming_trace_id="tr-sa-rbfail-01",
                request_id="reqsarbfail1",
                method="POST",
                route_template="/api/v1/sync/v2/commands",
            ):
                with tracing.operation_trace_scope(operation_uid="op-rb-fail"):
                    with self.assertRaises(OperationalError):
                        with db_mod.begin_transaction(rb_engine) as conn:
                            conn.execute(text("SELECT 1"))
                            for obj in created:
                                obj.fail_rollback = True
                            raise ValueError("trigger rollback")
            events = self._events()
            self.assertEqual([e for e in events if e.get("event") == "db_commit_confirmed"], [])
            rb_failed = [e for e in events if e.get("event") == "db_rollback_failed"]
            self.assertEqual(len(rb_failed), 1)
            self.assertFalse(rb_failed[0]["commit_confirmed"])
            self.assertEqual(rb_failed[0]["tx_outcome"], "rollback_failed")
            self.assertEqual(rb_failed[0]["error_code"], "OperationalError")
            self.assertEqual(rb_failed[0]["operation_uid"], "op-rb-fail")
        finally:
            rb_engine.dispose()

    def test_instrumentation_callback_failures_never_alter_business_transactions(self):
        engine = create_engine("sqlite:///:memory:", poolclass=StaticPool, future=True)
        db_mod.attach_transaction_tracing(engine)
        try:
            with patch.object(db_mod, "emit_trace", side_effect=RuntimeError("telemetry boom")):
                with patch.object(db_mod, "snapshot_correlation", side_effect=RuntimeError("corr boom")):
                    with db_mod.begin_transaction(engine) as conn:
                        conn.execute(text("CREATE TABLE safe_t (id INT)"))
                        conn.execute(text("INSERT INTO safe_t VALUES (7)"))
            with engine.connect() as conn:
                self.assertEqual(conn.execute(text("SELECT id FROM safe_t")).scalar_one(), 7)
        finally:
            engine.dispose()

    def test_multi_operation_correlation_across_commit_and_rollback(self):
        engine = create_engine("sqlite:///:memory:", poolclass=StaticPool, future=True)
        db_mod.attach_transaction_tracing(engine)
        try:
            with engine.begin() as conn:
                conn.execute(text("CREATE TABLE ops_t (op TEXT PRIMARY KEY)"))
            self.disp.flush(timeout_s=0.2)
            with self.lock:
                self.lines.clear()

            with tracing.request_trace_context(
                incoming_trace_id="tr-sa-batch-01",
                request_id="reqsabatch01",
                method="POST",
                route_template="/api/v1/sync/v2/commands",
            ):
                with tracing.operation_trace_scope(operation_uid="op-batch-1", local_seq=1):
                    with db_mod.begin_transaction(engine) as conn:
                        conn.execute(text("INSERT INTO ops_t VALUES ('op-batch-1')"))
                        tracing.update_operation_trace(attempt_outcome="APPLIED", change_seq=101)
                with tracing.operation_trace_scope(operation_uid="op-batch-2", local_seq=2):
                    with self.assertRaises(RuntimeError):
                        with db_mod.begin_transaction(engine) as conn:
                            conn.execute(text("INSERT INTO ops_t VALUES ('op-batch-2')"))
                            raise RuntimeError("conflict")

            events = self._events()
            committed = [e for e in events if e.get("event") == "db_commit_confirmed"]
            rolled = [e for e in events if e.get("event") == "db_rollback"]
            self.assertEqual(len(committed), 1)
            self.assertEqual(committed[0]["operation_uid"], "op-batch-1")
            self.assertEqual(committed[0]["change_seq"], 101)
            self.assertEqual(committed[0]["attempt_outcome"], "APPLIED")
            self.assertEqual(len(rolled), 1)
            self.assertEqual(rolled[0]["operation_uid"], "op-batch-2")
            self.assertNotIn("change_seq", rolled[0])
        finally:
            engine.dispose()


class FlaskLifecycleAndContractIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.lines: list[str] = []
        self.lock = threading.Lock()

        def sink(line: str) -> None:
            with self.lock:
                self.lines.append(line)

        self.disp = tracing.configure_dispatcher_for_tests(maxsize=256, sink=sink)
        self.app = create_app({"TESTING": False})

        @self.app.get("/api/v1/_trace_test_boom/<int:item_id>")
        def _boom(item_id: int):
            raise RuntimeError(f"boom {item_id}")

        self.client = self.app.test_client()

    def tearDown(self):
        tracing.reset_request_trace()
        self.disp.shutdown(timeout_s=0.1)

    def _events(self) -> list[dict]:
        self.disp.flush(timeout_s=0.25)
        with self.lock:
            return _parse_events(list(self.lines))

    def test_all_registered_flask_routes_preserve_normalized_route_template(self):
        rules = [
            r for r in self.app.url_map.iter_rules()
            if r.endpoint != "static" and not r.rule.startswith("/api/v1/_trace_test_")
        ]
        self.assertGreaterEqual(len(rules), 168)
        for rule in rules:
            resolved = tracing.resolve_route_template(rule)
            self.assertEqual(resolved, rule.rule, msg=f"Legitimate route collapsed: {rule.rule} -> {resolved}")
            self.assertEqual(tracing.validate_field("route_template", resolved), rule.rule)

    def test_secret_access_routes_trace_normalized_template_without_exposing_payload_secrets(self):
        secret_routes = [
            "/api/v1/devices/secret-access/request",
            "/api/v1/devices/secret-access/verify",
            "/api/v1/devices/secret-access/recovery/request",
            "/api/v1/devices/secret-access/recovery/verify",
        ]
        for idx, route in enumerate(secret_routes):
            tid = f"tr-secroute-{idx:03d}"
            resp = self.client.post(
                route,
                json={"pin": "998877", "password": "SuperSecretPassword!", "otp": "123456"},
                headers={
                    tracing.TRACE_HEADER: tid,
                    "Authorization": "Bearer super-secret-jwt-value",
                },
            )
            self.assertIn(resp.status_code, (400, 401, 403, 503))
            self.assertEqual(resp.headers.get(tracing.TRACE_HEADER), tid)
            self.assertIsNone(tracing.get_request_trace_state())

        events = self._events()
        raw_blob = "\n".join(self.lines)
        for secret in ("998877", "SuperSecretPassword", "123456", "super-secret-jwt-value"):
            self.assertNotIn(secret, raw_blob)
        transports = {e["trace_id"]: e for e in events if e.get("event") == "api_transport"}
        for idx, route in enumerate(secret_routes):
            tid = f"tr-secroute-{idx:03d}"
            self.assertEqual(transports[tid]["route_template"], route)
            self.assertEqual(transports[tid]["telemetry_status"], "ENQUEUED")

    def test_teardown_cleans_contextvars_across_consecutive_requests_and_exceptions(self):
        r1 = self.client.get("/", headers={tracing.TRACE_HEADER: "tr-flask-seq-001"})
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.headers.get(tracing.TRACE_HEADER), "tr-flask-seq-001")
        body1 = r1.get_json()
        self.assertTrue(body1["success"])
        self.assertEqual(body1["data"]["service"], "kallah-api")
        self.assertNotIn("trace_id", body1)
        self.assertNotIn("trace_id", body1["data"])
        self.assertIsNone(tracing.get_request_trace_state())
        self.assertIsNone(tracing.get_operation_trace_scope())

        r2 = self.client.get(
            "/api/v1/unknown/alice@sensitive.in/9876543210",
            headers={tracing.TRACE_HEADER: "tr-flask-seq-002"},
        )
        self.assertEqual(r2.status_code, 404)
        self.assertEqual(r2.headers.get(tracing.TRACE_HEADER), "tr-flask-seq-002")
        self.assertIsNone(tracing.get_request_trace_state())

        r3 = self.client.get(
            "/api/v1/_trace_test_boom/42",
            headers={tracing.TRACE_HEADER: "tr-flask-seq-003"},
        )
        self.assertEqual(r3.status_code, 500)
        self.assertEqual(r3.headers.get(tracing.TRACE_HEADER), "tr-flask-seq-003")
        self.assertEqual(r3.get_json()["error"]["code"], "INTERNAL_ERROR")
        self.assertIsNone(tracing.get_request_trace_state())
        self.assertIsNone(tracing.get_operation_trace_scope())

        with patch.dict(os.environ, {"KALLAH_DEPLOY_ENV": "dev"}):
            r4 = self.client.get(
                "/",
                headers={
                    tracing.TRACE_HEADER: "tr-flask-seq-004",
                    "X-Kallah-Env": "prd",
                },
            )
        self.assertEqual(r4.status_code, 409)
        self.assertEqual(r4.get_json()["error"]["code"], "ENVIRONMENT_MISMATCH")
        self.assertIsNone(tracing.get_request_trace_state())

        events = self._events()
        raw_blob = "\n".join(self.lines)
        self.assertNotIn("alice@sensitive.in", raw_blob)
        self.assertNotIn("9876543210", raw_blob)
        self.assertNotIn("/42", raw_blob)
        transports = {e["trace_id"]: e for e in events if e.get("event") == "api_transport"}
        self.assertEqual(transports["tr-flask-seq-001"]["route_template"], "/")
        self.assertEqual(transports["tr-flask-seq-002"]["route_template"], "<unmatched>")
        self.assertEqual(
            transports["tr-flask-seq-003"]["route_template"],
            "/api/v1/_trace_test_boom/<int:item_id>",
        )
        self.assertEqual(transports["tr-flask-seq-004"]["status_code"], 409)

    def test_concurrent_flask_requests_keep_isolated_contextvars(self):
        failures: list[str] = []

        def call_once(idx: int) -> None:
            tid = f"tr-conc-http-{idx:02d}"
            client = self.app.test_client()
            resp = client.get("/", headers={tracing.TRACE_HEADER: tid})
            if resp.status_code != 200 or resp.headers.get(tracing.TRACE_HEADER) != tid:
                failures.append(f"bad resp {idx}: {resp.status_code} {resp.headers.get(tracing.TRACE_HEADER)}")
            if tracing.get_request_trace_state() is not None:
                failures.append(f"leaked state in thread {idx}")

        threads = [threading.Thread(target=call_once, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(failures, [])
        transports = [e for e in self._events() if e.get("event") == "api_transport"]
        self.assertEqual({e["trace_id"] for e in transports}, {f"tr-conc-http-{i:02d}" for i in range(8)})

    def test_sink_failure_and_overflow_never_break_http_and_surface_degraded_headers(self):
        disp = tracing.configure_dispatcher_for_tests(
            maxsize=32, sink=lambda _line: (_ for _ in ()).throw(RuntimeError("sink down"))
        )
        try:
            r1 = self.client.get("/", headers={tracing.TRACE_HEADER: "tr-sinkdown-001"})
            self.assertEqual(r1.status_code, 200)
            self.assertTrue(r1.get_json()["success"])
            disp.flush(timeout_s=0.25)
            self.assertGreaterEqual(disp.sink_error_count, 1)
            self.assertTrue(disp.is_trace_degraded("tr-sinkdown-001"))
            # Subsequent request immediately reflects active sink failure via header
            r1b = self.client.get("/", headers={tracing.TRACE_HEADER: "tr-sinkdown-002"})
            self.assertEqual(r1b.status_code, 200)
            self.assertIn(tracing.DEGRADED_SINK_FAILURE, r1b.headers.get(tracing.DEGRADED_HEADER, ""))
        finally:
            disp.shutdown(timeout_s=0.05)

        disp2 = tracing.configure_dispatcher_for_tests(maxsize=1, sink=lambda _: None, start_worker=False)
        try:
            disp2.enqueue({"event": "seed_fill", "ts_ms": 1})
            r2 = self.client.get("/", headers={tracing.TRACE_HEADER: "tr-qfull-00001"})
            self.assertEqual(r2.status_code, 200)
            self.assertTrue(r2.get_json()["success"])
            self.assertEqual(r2.headers.get(tracing.TRACE_HEADER), "tr-qfull-00001")
            self.assertEqual(r2.headers.get(tracing.DROPPED_HEADER), "1")
            self.assertEqual(r2.headers.get(tracing.DEGRADED_HEADER), tracing.DEGRADED_QUEUE_OVERFLOW)
        finally:
            disp2.shutdown(timeout_s=0.05)

    def test_trace_routes_preserve_auth_contracts_across_all_sync_engines(self):
        endpoints = [
            ("GET", "/api/v1/devices/status"),
            ("GET", "/api/v1/sync/v2/capabilities"),
            ("GET", "/api/v1/sync/operational/policy"),
            ("GET", "/api/v1/media/manifest"),
            ("GET", "/api/v1/devices/branch-settings"),
            ("GET", "/api/v1/phase1/state"),
        ]
        for idx, (method, path) in enumerate(endpoints):
            tid = f"tr-engine-cov-{idx:02d}"
            resp = self.client.open(path, method=method, headers={tracing.TRACE_HEADER: tid})
            self.assertEqual(resp.status_code, 401, msg=f"{path} returned {resp.status_code}")
            self.assertEqual(resp.headers.get(tracing.TRACE_HEADER), tid)
            payload = resp.get_json()
            self.assertFalse(payload["success"])
            self.assertNotIn("trace_id", payload)
            self.assertIsNone(tracing.get_request_trace_state())

        transports = {e["trace_id"]: e for e in self._events() if e.get("event") == "api_transport"}
        for idx, (_, path) in enumerate(endpoints):
            tid = f"tr-engine-cov-{idx:02d}"
            self.assertIn(tid, transports)
            self.assertEqual(transports[tid]["route_template"], path)
            self.assertEqual(transports[tid]["status_code"], 401)


if __name__ == "__main__":
    unittest.main()
