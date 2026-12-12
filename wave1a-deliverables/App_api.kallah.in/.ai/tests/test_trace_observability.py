"""Isolated unit and integration tests for Wave 1A trace observability.

Run standalone (stdlib core tests work in any Python 3.10+ environment;
Flask/SQLAlchemy integration tests run automatically in the full API venv):
    python .ai/scripts/test/run_tests.py -p test_trace_observability.py -v
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import threading
import time
import unittest
from contextlib import contextmanager

try:
    import flask  # noqa: F401
    import sqlalchemy  # noqa: F401
    from sqlalchemy import create_engine, text
    from app.core import tracing
    _HAS_FLASK_AND_SA = True
except ImportError:
    _HAS_FLASK_AND_SA = False
    _tracing_path = pathlib.Path(__file__).resolve().parents[2] / "app/core/tracing.py"
    _spec = importlib.util.spec_from_file_location("kallah_tracing_standalone", _tracing_path)
    tracing = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(tracing)

try:
    import boto3  # noqa: F401
    from app.integrations.r2 import wrap_r2_client
    _HAS_BOTO3 = True
except ImportError:
    _HAS_BOTO3 = False


class _DummyS3Client:
    def __init__(self, *, fail_head: bool = False):
        self.fail_head = fail_head

    def generate_presigned_url(self, ClientMethod, Params=None, **kwargs):
        return (
            "https://example.r2.cloudflarestorage.com/kallah-dev/test.webp"
            "?X-Amz-Signature=deadbeef&X-Amz-Credential=SECRET"
        )

    def head_object(self, **kwargs):
        if self.fail_head:
            err = RuntimeError("Not found")
            err.response = {"Error": {"Code": "404"}}
            raise err
        return {"ContentLength": 123, "ETag": '"abc"'}

    def get_object(self, **kwargs):
        return {"Body": b"{}"}

    def put_object(self, **kwargs):
        return {"ETag": '"def"'}

    def list_objects_v2(self, **kwargs):
        return {"KeyCount": 0}


class TraceCoreUnitTests(unittest.TestCase):
    def setUp(self):
        self.emitted: list[dict] = []
        self._lock = threading.Lock()

        def _sink(line: str) -> None:
            parsed = json.loads(line)
            with self._lock:
                self.emitted.append(parsed)

        self.dispatcher = tracing.configure_dispatcher_for_tests(
            maxsize=128, sink=_sink, start_worker=True
        )

    def tearDown(self):
        self.dispatcher.shutdown(timeout_s=0.2)

    def _events(self) -> list[dict]:
        self.dispatcher.flush(timeout_s=0.5)
        with self._lock:
            return list(self.emitted)

    def test_trace_id_sanitization_and_fallback(self):
        self.assertEqual(
            tracing.sanitize_trace_id("pos-dev-12345678"),
            "pos-dev-12345678",
        )
        # Rejects control characters, spaces, overly short values
        self.assertEqual(
            tracing.sanitize_trace_id("bad\r\nid", fallback_request_id="abc123def456"),
            "tr-abc123def456",
        )
        self.assertEqual(
            tracing.sanitize_trace_id("short", fallback_request_id="req999888777"),
            "tr-req999888777",
        )
        minted = tracing.sanitize_trace_id(None)
        self.assertTrue(minted.startswith("tr-"))
        self.assertGreaterEqual(len(minted), 12)

    def test_strict_allowlist_and_secret_redaction_and_byte_cap(self):
        tracing.start_request_trace(
            incoming_trace_id="trace-redact-0001",
            request_id="req0001",
            method="POST",
            path="/api/v1/sync/v2/commands",
        )
        tracing.emit_trace(
            "sync_operation_completed",
            operation_uid="op-safe-001",
            # Disallowed keys MUST be dropped completely:
            password="super-secret-password",
            authorization="Bearer eyJhbGciOiJIUzI1NiJ9",
            customer_phone="+919999999999",
            signed_url="https://r2.example/kallah-dev/a.webp?X-Amz-Signature=abc",
            # Allowed key containing sensitive pattern MUST be redacted:
            error_code="Bearer secret_token_value",
            aggregate_uid="https://r2.example/file?X-Amz-Signature=12345",
        )
        events = self._events()
        self.assertEqual(len(events), 1)
        ev = events[0]
        self.assertEqual(ev["trace_id"], "trace-redact-0001")
        self.assertEqual(ev["operation_uid"], "op-safe-001")
        for forbidden in ("password", "authorization", "customer_phone", "signed_url"):
            self.assertNotIn(forbidden, ev)
        self.assertEqual(ev["error_code"], "[REDACTED]")
        self.assertEqual(ev["aggregate_uid"], "[REDACTED]")

        # Verify byte cap holds even with max-length allowlisted fields
        huge = {k: "x" * 500 for k in tracing.ALLOWED_FIELDS if k != "ts_ms"}
        huge["ts_ms"] = 1700000000000
        serialized = tracing.serialize_event(huge)
        self.assertLessEqual(len(serialized.encode("utf-8")), tracing.MAX_EVENT_BYTES)

    def test_independent_operation_correlation_across_multi_op_and_concurrent_threads(self):
        errors: list[Exception] = []

        def worker(worker_idx: int):
            try:
                tracing.start_request_trace(
                    incoming_trace_id=f"trace-worker-{worker_idx:04d}",
                    request_id=f"req-{worker_idx:04d}",
                    method="POST",
                    path="/api/v1/sync/v2/commands",
                )
                for seq in range(1, 5):
                    op_uid = f"op-w{worker_idx}-s{seq}"
                    with tracing.operation_trace_scope(
                        sync_engine="financial_v2" if seq % 2 == 0 else "business_v2",
                        domain="sales_document" if seq % 2 == 0 else "customer",
                        operation_uid=op_uid,
                        local_seq=seq,
                        aggregate_uid=f"agg-w{worker_idx}-s{seq}",
                    ):
                        time.sleep(0.002)
                        tracing.update_operation_trace(
                            attempt_outcome="REPLAYED" if seq == 3 else "APPLIED",
                            change_seq=worker_idx * 100 + seq,
                        )
                        tracing.emit_trace(
                            "sync_operation_replayed" if seq == 3 else "sync_operation_completed",
                            commit_confirmed=(seq != 3),
                        )
                # Outside all operation scopes: operation_uid must NOT leak
                snap = tracing.snapshot_correlation()
                self.assertNotIn("operation_uid", snap)
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)
        self.assertEqual(errors, [])

        events = self._events()
        self.assertEqual(len(events), 16)
        seen_ops = set()
        for ev in events:
            op = ev["operation_uid"]
            seen_ops.add(op)
            # Every event's trace_id, aggregate_uid, and change_seq must match its own worker/seq
            parts = op.split("-")  # op, w<idx>, s<seq>
            w_idx = int(parts[1][1:])
            seq = int(parts[2][1:])
            self.assertEqual(ev["trace_id"], f"trace-worker-{w_idx:04d}")
            self.assertEqual(ev["aggregate_uid"], f"agg-w{w_idx}-s{seq}")
            self.assertEqual(ev["change_seq"], w_idx * 100 + seq)
            if seq == 3:
                self.assertEqual(ev["attempt_outcome"], "REPLAYED")
                self.assertEqual(ev["event"], "sync_operation_replayed")
            else:
                self.assertEqual(ev["attempt_outcome"], "APPLIED")
                self.assertTrue(ev["commit_confirmed"])
        self.assertEqual(len(seen_ops), 16)

    def test_bounded_queue_overflow_handles_drops_explicitly_without_blocking(self):
        gate = threading.Event()
        received: list[dict] = []
        rec_lock = threading.Lock()

        def slow_sink(line: str) -> None:
            gate.wait(timeout=1.0)
            with rec_lock:
                received.append(json.loads(line))

        disp = tracing.configure_dispatcher_for_tests(
            maxsize=2, sink=slow_sink, start_worker=True
        )
        self.dispatcher = disp

        req_state = tracing.start_request_trace(
            incoming_trace_id="trace-overflow-01",
            request_id="req-ovf",
            method="POST",
            path="/api/v1/sync/v2/commands",
        )
        started = time.monotonic()
        results = [tracing.emit_trace("sync_operation_completed", local_seq=i) for i in range(15)]
        elapsed = time.monotonic() - started

        # Must never block caller
        self.assertLess(elapsed, 0.25)
        self.assertIn(False, results)
        self.assertGreater(disp.dropped_total, 0)
        self.assertGreater(req_state["dropped_count"], 0)

        trace_id, dropped = tracing.finish_request_trace(status_code=200)
        self.assertEqual(trace_id, "trace-overflow-01")
        self.assertGreater(dropped, 0)

        # Unblock worker and verify explicit trace_telemetry_degraded notice is emitted
        gate.set()
        disp.flush(timeout_s=1.0)
        with rec_lock:
            degraded = [e for e in received if e.get("event") == "trace_telemetry_degraded"]
        self.assertGreaterEqual(len(degraded), 1)
        self.assertEqual(degraded[0]["telemetry_status"], "TELEMETRY_INCOMPLETE")
        self.assertGreater(degraded[0]["dropped_total"], 0)

    def test_sink_exception_is_failure_isolated(self):
        def broken_sink(_line: str) -> None:
            raise RuntimeError("disk full")

        disp = tracing.configure_dispatcher_for_tests(
            maxsize=8, sink=broken_sink, start_worker=True
        )
        self.dispatcher = disp
        tracing.start_request_trace(incoming_trace_id="trace-broken-sink", request_id="req-bs")
        ok = tracing.emit_trace("api_transport", status_code=200)
        self.assertTrue(ok)
        disp.flush(timeout_s=0.5)
        self.assertGreaterEqual(disp.dropped_total, 1)

    def test_r2_presign_vs_object_verification_separation(self):
        # Test _TracedR2Client directly even when boto3 is absent by loading its class
        if _HAS_BOTO3:
            traced_ok = wrap_r2_client(_DummyS3Client(fail_head=False))
            traced_fail = wrap_r2_client(_DummyS3Client(fail_head=True))
        else:
            # Verify the same R2 proxy contract via AST/source load without boto3
            import ast
            import pathlib
            r2_path = pathlib.Path(__file__).resolve().parents[2] / "app/integrations/r2.py"
            source = r2_path.read_text(encoding="utf-8")
            tree = ast.parse(source)
            ns = {"time": time, "emit_trace": tracing.emit_trace}
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in (
                    "_r2_error_code",
                    "_TracedR2Client",
                    "wrap_r2_client",
                ):
                    mod = ast.Module(body=[node], type_ignores=[])
                    exec(compile(mod, str(r2_path), "exec"), ns)
            traced_ok = ns["wrap_r2_client"](_DummyS3Client(fail_head=False))
            traced_fail = ns["wrap_r2_client"](_DummyS3Client(fail_head=True))

        tracing.start_request_trace(incoming_trace_id="trace-r2-check-01", request_id="req-r2")
        url = traced_ok.generate_presigned_url(
            "put_object", Params={"Bucket": "kallah-dev", "Key": "products/1.webp"}
        )
        self.assertIn("X-Amz-Signature", url)
        traced_ok.head_object(Bucket="kallah-dev", Key="products/1.webp")
        traced_ok.put_object(Bucket="kallah-dev", Key="manifest.json", Body=b"{}")
        with self.assertRaises(RuntimeError):
            traced_fail.head_object(Bucket="kallah-dev", Key="missing.webp")

        events = self._events()
        by_event = {e["event"]: e for e in events}
        self.assertIn("r2_presign_issued", by_event)
        self.assertFalse(by_event["r2_presign_issued"]["transfer_verified"])
        self.assertFalse(by_event["r2_presign_issued"]["object_verified"])
        self.assertNotIn("X-Amz-Signature", json.dumps(by_event["r2_presign_issued"]))

        self.assertIn("r2_object_verified", by_event)
        self.assertTrue(by_event["r2_object_verified"]["object_verified"])
        self.assertFalse(by_event["r2_object_verified"]["transfer_verified"])

        self.assertIn("r2_object_written", by_event)
        self.assertTrue(by_event["r2_object_written"]["object_verified"])

        self.assertIn("r2_operation_failed", by_event)
        self.assertFalse(by_event["r2_operation_failed"]["object_verified"])
        self.assertEqual(by_event["r2_operation_failed"]["error_code"], "404")

    def test_post_commit_truth_vs_commit_failure_vs_rollback_contract(self):
        # Load begin_transaction + helpers from app/core/database.py without requiring SQLAlchemy
        import ast
        import secrets

        db_path = pathlib.Path(__file__).resolve().parents[2] / "app/core/database.py"
        tree = ast.parse(db_path.read_text(encoding="utf-8"))
        ns = {
            "contextmanager": contextmanager,
            "secrets": secrets,
            "time": time,
            "emit_trace": tracing.emit_trace,
            "snapshot_correlation": tracing.snapshot_correlation,
            "_TX_INFO_KEY": "kallah_tx",
            "attach_transaction_tracing": lambda _eng: None,
            "get_engine": lambda: None,
        }
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name in (
                "_tx_duration_ms",
                "_emit_tx_event",
                "begin_transaction",
            ):
                exec(compile(ast.Module(body=[node], type_ignores=[]), str(db_path), "exec"), ns)

        begin_transaction = ns["begin_transaction"]

        class _Conn:
            def __init__(self):
                self.info = {}

        class _FakeEngine:
            def __init__(self, *, fail_on_commit: bool = False):
                self.fail_on_commit = fail_on_commit

            @contextmanager
            def begin(self):
                conn = _Conn()
                yield conn
                tx = conn.info.get("kallah_tx")
                if tx is not None:
                    tx["commit_attempted"] = True
                if self.fail_on_commit:
                    raise RuntimeError("DBAPI wire error during commit")

        tracing.start_request_trace(incoming_trace_id="trace-db-core-01", request_id="req-dbc")

        # 1. Clean commit -> emits db_commit_confirmed (commit_confirmed=True)
        with tracing.operation_trace_scope(operation_uid="op-core-commit", domain="sales_document"):
            with begin_transaction(_FakeEngine(fail_on_commit=False)):
                pass

        # 2. Exception before commit -> emits db_rollback (commit_confirmed=False), never db_commit_confirmed
        with tracing.operation_trace_scope(operation_uid="op-core-rollback", domain="sales_document"):
            with self.assertRaises(ValueError):
                with begin_transaction(_FakeEngine(fail_on_commit=False)):
                    raise ValueError("validation failed")

        # 3. DBAPI commit raises -> emits db_commit_failed (commit_confirmed=False), never db_commit_confirmed
        with tracing.operation_trace_scope(operation_uid="op-core-commit-fail", domain="sales_document"):
            with self.assertRaises(RuntimeError):
                with begin_transaction(_FakeEngine(fail_on_commit=True)):
                    pass

        events = self._events()
        ok_ev = [e for e in events if e.get("operation_uid") == "op-core-commit"]
        rb_ev = [e for e in events if e.get("operation_uid") == "op-core-rollback"]
        cf_ev = [e for e in events if e.get("operation_uid") == "op-core-commit-fail"]

        self.assertTrue(any(e["event"] == "db_commit_confirmed" and e["commit_confirmed"] is True for e in ok_ev))
        self.assertTrue(any(e["event"] == "db_rollback" and e["commit_confirmed"] is False for e in rb_ev))
        self.assertFalse(any(e["event"] == "db_commit_confirmed" for e in rb_ev))
        self.assertTrue(any(e["event"] == "db_commit_failed" and e["commit_confirmed"] is False for e in cf_ev))
        self.assertFalse(any(e["event"] == "db_commit_confirmed" for e in cf_ev))

    def test_peer_pull_served_distinct_from_peer_checkpoint_confirmed(self):
        tracing.start_request_trace(incoming_trace_id="trace-peer-0001", request_id="req-peer")
        tracing.emit_trace(
            "peer_pull_served",
            stage="sync_v2_changes",
            sync_engine="business_v2",
            domain="general",
            origin_operation_uid="op-origin-777",
            change_seq=42,
            peer_sqlite_committed=False,
        )
        tracing.emit_trace(
            "peer_checkpoint_confirmed",
            stage="sync_v2_checkpoints",
            sync_engine="business_v2",
            domain="general",
            applied_seq=42,
            commit_confirmed=True,
        )
        events = self._events()
        pull_ev = next(e for e in events if e["event"] == "peer_pull_served")
        ckpt_ev = next(e for e in events if e["event"] == "peer_checkpoint_confirmed")
        self.assertFalse(pull_ev["peer_sqlite_committed"])
        self.assertEqual(pull_ev["origin_operation_uid"], "op-origin-777")
        self.assertTrue(ckpt_ev["commit_confirmed"])
        self.assertEqual(ckpt_ev["applied_seq"], 42)


@unittest.skipUnless(_HAS_FLASK_AND_SA, "Requires Flask and SQLAlchemy runtime")
class TraceApiIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.emitted: list[dict] = []
        self._lock = threading.Lock()

        def _sink(line: str) -> None:
            parsed = json.loads(line)
            with self._lock:
                self.emitted.append(parsed)

        self.dispatcher = tracing.configure_dispatcher_for_tests(
            maxsize=256, sink=_sink, start_worker=True
        )

    def tearDown(self):
        self.dispatcher.shutdown(timeout_s=0.2)

    def _events(self) -> list[dict]:
        self.dispatcher.flush(timeout_s=0.5)
        with self._lock:
            return list(self.emitted)

    def test_health_and_error_preserve_json_envelope_and_echo_trace_header(self):
        from app import create_app

        app = create_app()
        client = app.test_client()

        resp = client.get(
            "/api/v1/health",
            headers={tracing.TRACE_HEADER: "pos-health-trace-01"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get(tracing.TRACE_HEADER), "pos-health-trace-01")
        body = resp.get_json()
        # JSON envelope keys MUST remain strictly unchanged
        self.assertEqual(set(body.keys()), {"success", "data", "request_id"})
        self.assertTrue(body["success"])

        err_resp = client.get(
            "/api/v1/nonexistent-route-xyz",
            headers={tracing.TRACE_HEADER: "pos-error-trace-02"},
        )
        self.assertEqual(err_resp.status_code, 404)
        self.assertEqual(err_resp.headers.get(tracing.TRACE_HEADER), "pos-error-trace-02")
        err_body = err_resp.get_json()
        self.assertEqual(set(err_body.keys()), {"success", "error", "request_id"})
        self.assertFalse(err_body["success"])

    def test_real_sqlalchemy_commit_rollback_and_simulated_commit_failure(self):
        from app.core.database import attach_transaction_tracing, begin_transaction

        engine = create_engine("sqlite:///:memory:", future=True)
        attach_transaction_tracing(engine)
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE t_probe (id INTEGER PRIMARY KEY, val TEXT)"))

        self.emitted.clear()
        tracing.start_request_trace(incoming_trace_id="trace-db-tx-001", request_id="req-db1")

        # 1. Successful commit -> emits db_commit_confirmed ONLY AFTER commit succeeds
        with tracing.operation_trace_scope(operation_uid="op-commit-ok", domain="sales_document"):
            with begin_transaction(engine) as conn:
                conn.execute(text("INSERT INTO t_probe (id, val) VALUES (1, 'ok')"))

        # 2. Exception inside tx -> emits db_rollback, NEVER db_commit_confirmed
        with tracing.operation_trace_scope(operation_uid="op-rollback-1", domain="sales_document"):
            with self.assertRaises(ValueError):
                with begin_transaction(engine) as conn:
                    conn.execute(text("INSERT INTO t_probe (id, val) VALUES (2, 'bad')"))
                    raise ValueError("abort business rule")

        # 3. Simulated DBAPI commit failure -> emits db_commit_failed, NEVER db_commit_confirmed
        class _FailingCommitEngine:
            def __init__(self, real_engine):
                self._real = real_engine

            @contextmanager
            def begin(self):
                with self._real.connect() as conn:
                    conn.info["kallah_tx"] = {
                        "tx_id": "tx-fail-01",
                        "start_ns": time.monotonic_ns(),
                        "corr": tracing.snapshot_correlation(),
                        "commit_attempted": False,
                        "outcome": None,
                    }
                    yield conn
                    # Simulate SQLAlchemy commit attempt followed by DBAPI commit error
                    conn.info["kallah_tx"]["commit_attempted"] = True
                    raise RuntimeError("DBAPI commit failed on wire")

        failing = _FailingCommitEngine(engine)
        setattr(failing, "_kallah_tx_tracing_attached", True)
        with tracing.operation_trace_scope(operation_uid="op-commit-fail", domain="sales_document"):
            with self.assertRaises(RuntimeError):
                with begin_transaction(failing):
                    pass

        events = self._events()
        ok_events = [e for e in events if e.get("operation_uid") == "op-commit-ok"]
        rb_events = [e for e in events if e.get("operation_uid") == "op-rollback-1"]
        cf_events = [e for e in events if e.get("operation_uid") == "op-commit-fail"]

        self.assertTrue(any(e["event"] == "db_commit_confirmed" and e["commit_confirmed"] is True for e in ok_events))
        self.assertTrue(any(e["event"] == "db_rollback" and e["commit_confirmed"] is False for e in rb_events))
        self.assertFalse(any(e["event"] == "db_commit_confirmed" for e in rb_events))
        self.assertTrue(any(e["event"] == "db_commit_failed" and e["commit_confirmed"] is False for e in cf_events))
        self.assertFalse(any(e["event"] == "db_commit_confirmed" for e in cf_events))


if __name__ == "__main__":
    unittest.main()
