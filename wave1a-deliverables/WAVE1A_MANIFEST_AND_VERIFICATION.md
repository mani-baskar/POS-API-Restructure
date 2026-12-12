# Wave 1A Manifest & Verification Evidence (Revision 2 — Post-Review #1 Corrections)

> **Scope & Isolation Guarantee:** All Wave 1A files, regenerated patches, tests, and evidence are staged exclusively inside `wave1a-deliverables/` of `POS-API-Restructure`. The original `App_api.kallah.in` and `App_Kallah_POS` repositories remain strictly read-only. No `Hosting_v01`, `Test_v01`, `Tst_v01`, `Prd_v01`, `prd_v01`, `Publish`, shared `.env`, databases, or R2 objects were modified. Wave 1B has **NOT** started.

---

## 1. Baseline & Target Commit Provenance

| Artifact | Value |
|---|---|
| Target Repository (Read-Only Reference) | `https://github.com/dnatechy/App_api.kallah.in` |
| Target Branch | `Dev_v01` (exclusively) |
| Approved Baseline Commit SHA | `86d080a829dd0024b361fcb5b51fe814a0749b91` (`2026-12-11 21:31:04 +0530`) |
| Latest `Dev_v01` HEAD Checked for Forward Compatibility | `ff5d692889ac7f8bcb10669de90e11bf3e0b1824` (`git apply --check` PASS) |
| Regenerated Patch File | `wave1a-deliverables/wave1a_api_dev.patch` |
| Patch SHA-256 | `e4b0715badef8d4d2d5e414b0f9c9dd1c9989bccc05250d0f09d7097eb67df33` |
| Isolated Test Runtime | Python 3.11 + exact `requirements.txt` (`Flask 3.1.3`, `SQLAlchemy 2.0.55`, `PyMySQL`, `boto3`, `cryptography`, `requests`, `python-dotenv`) in ephemeral `/tmp/api_test_venv` |

---

## 2. Exact File Manifest (2 Created + 12 Modified = 14 Patch Files)

### Created Files (2)
1. `App_api.kallah.in/app/core/tracing.py` — Bounded non-blocking `AsyncTraceDispatcher`, `ContextVar` request/operation correlation with strict token restoration (`reset_request_trace` + `request_trace_context`), normalized `route_template` resolver, per-field `FIELD_VALIDATORS` with sensitive-content rejection, and 4 distinct telemetry degradation counters (`QUEUE_OVERFLOW`, `SINK_FAILURE`, `EVENT_TRUNCATED`, `ENQUEUE_ERROR`).
2. `App_api.kallah.in/.ai/tests/test_trace_observability.py` — 20 real unit + SQLAlchemy 2.0 + Flask integration tests (0 skipped, 0 mocked DB commits).

### Modified Files (12)
1. `App_api.kallah.in/app/__init__.py` — Request trace init with normalized `route_template`, `@app.teardown_request` token-based `ContextVar` cleanup, header-only `X-Kallah-Trace-Id` / `X-Kallah-Trace-Dropped` / `X-Kallah-Trace-Degraded`, blanket exception isolation.
2. `App_api.kallah.in/app/core/database.py` — Failure-isolated `_TracedDBAPIConnection` DBAPI proxy attached via SQLAlchemy `connect`/`begin`/`commit`/`rollback`/`invalidate`/`soft_invalidate` events (pool `checkin` is **never** used as proof of commit).
3. `App_api.kallah.in/app/core/errors.py` — Trace correlation on `ApiError`, `HTTPException`, and unhandled exceptions without changing HTTP status codes or JSON envelopes.
4. `App_api.kallah.in/app/integrations/r2.py` — `_TracedR2Client` distinguishing `r2_presign_issued` (`object_verified=False, transfer_verified=False`) from real R2 operations (`r2_object_verified`, `r2_object_written`, `r2_object_read`, `r2_list_checked`, `r2_operation_failed`), never logging signed URLs or credentials.
5. `App_api.kallah.in/app/modules/sync/service.py` — Independent per-operation `operation_trace_scope` across `legacy_v1` `push` (including key fix for `local_seq`, `sync_probe`, hex `digest`), `v2_commands`, `v2_changes` (`peer_sqlite_committed=False`), `v2_checkpoints`, `v2_record_check`, and `v2_snapshot`.
6. `App_api.kallah.in/app/modules/sync/routes.py` — Sync engine/domain request tags for `infrastructure_sync`, `financial_sync`, `legacy_v1`, `business_v2`, and `financial_v2`.
7. `App_api.kallah.in/app/modules/devices/routes.py` — Sync engine/domain request tags for `system_sync` and `settings_sync`.
8. `App_api.kallah.in/app/modules/devices/system_sync.py` — `system_sync_snapshot_served` trace event with `peer_sqlite_committed=False`.
9. `App_api.kallah.in/app/modules/media_sync/routes.py` — Sync engine/domain request tags for `media_sync`.
10. `App_api.kallah.in/app/modules/voice_models/routes.py` — Sync engine/domain request tags for `media_sync` (`voice_models`).
11. `App_api.kallah.in/app/modules/app_updates/routes.py` — Sync engine/domain request tags for `infrastructure_sync` (`app_updates`).
12. `App_api.kallah.in/app/modules/phase1/routes.py` — Sync engine/domain request tags for `financial_phase1`.

### Staged Governance & Patch Artifacts (2)
- `wave1a-deliverables/wave1a_api_dev.patch`
- `wave1a-deliverables/WAVE1A_MANIFEST_AND_VERIFICATION.md`

---

## 3. Resolution Matrix for All 8 Review #1 Corrections (90.5% → Target >95%)

| # | Review #1 Finding | Correction Implemented in Revision 2 | Verified Test Proof |
|---|---|---|---|
| 1 | Do not use pool `checkin` as proof of DB commit; handle DBAPI commit, commit exceptions, invalidated connections, multiple tx on one connection, rollback failures | Replaced `checkin` fallback with `_TracedDBAPIConnection` wrapping the raw DBAPI connection (`commit`, `rollback`, `close`) plus `invalidate`/`soft_invalidate` listeners. `db_commit_confirmed` fires strictly **after** `raw.commit()` returns; `db_commit_failed`, `db_rollback`, `db_rollback_failed`, and `db_connection_invalidated` emit `commit_confirmed=False` and clear tx state immediately. | 7 real SQLAlchemy 2.0 integration tests in `SQLAlchemyTransactionTracingIntegrationTests` (including 3 sequential commits on 1 checked-out connection verified **before** pool checkin). |
| 2 | Implement Flask `teardown_request` `ContextVar` token restoration across consecutive requests, exceptions, concurrent requests, background ops | `start_request_trace()` saves `(req_token, op_token)`; `reset_request_trace(tokens)` restores `_OPERATION_SCOPE` then `_REQUEST_STATE` via `.reset(token)`; `@app.teardown_request` always calls `reset_request_trace(g.pop("_trace_tokens", None))`; `request_trace_context()` scopes background ops cleanly. | `test_teardown_cleans_contextvars_across_consecutive_requests_and_exceptions`, `test_concurrent_flask_requests_keep_isolated_contextvars`, `test_background_and_concurrent_context_isolation`. |
| 3 | Strengthen field-specific telemetry validation; use normalized route templates instead of raw request paths; block sensitive info in allowlisted fields | Replaced `"path"` with `"route_template"` (`request.url_rule.rule` or `"<unmatched>"`). Added `FIELD_VALIDATORS` enforcing strict enums, regexes, numeric/bool types, and `_has_sensitive_content()` blocking emails, phone numbers, JWTs, Bearer tokens, signed URLs, SQL keywords, and SQLCipher `PRAGMA` even inside allowlisted identifier fields. | `test_field_specific_validation_blocks_sensitive_values_even_in_allowlisted_fields`, `test_route_template_normalization`, `test_teardown_cleans_contextvars_across_consecutive_requests_and_exceptions`. |
| 4 | Make every transaction instrumentation callback failure-isolated | Every listener (`_on_connect`, `_on_begin`, `_on_commit`, `_on_rollback`, `_on_invalidate`, `_on_soft_invalidate`), `_TracedDBAPIConnection` hook, `begin_transaction`, `app/__init__.py` hook, and `tracing.py` helper wraps diagnostic work in `try/except Exception` so telemetry crashes never alter DB commits, exceptions, or HTTP responses. | `test_instrumentation_callback_failures_never_alter_business_transactions`, `test_sink_failure_and_overflow_never_break_http_and_surface_degraded_headers`. |
| 5 | Distinguish async sink failures, queue overflow, truncated events, and missing/enqueue errors; never claim verified success when incomplete | Added 4 distinct counters (`overflow_drop_count`, `sink_error_count`, `truncated_count`, `enqueue_error_count`), `degraded_reasons` (`QUEUE_OVERFLOW`, `SINK_FAILURE`, `EVENT_TRUNCATED`, `ENQUEUE_ERROR`), `X-Kallah-Trace-Degraded` + `X-Kallah-Trace-Dropped` headers, and `telemetry_status="TELEMETRY_INCOMPLETE"` whenever any degradation occurs. | 4 dedicated tests (`test_distinct_degradation_queue_overflow`, `test_distinct_degradation_async_sink_failure`, `test_distinct_degradation_event_truncation`, `test_distinct_degradation_enqueue_error`) + Flask degraded header integration test. |
| 6 | Add actual SQLAlchemy integration tests for direct `engine.begin()`, explicit commits, commit failures, invalidation, rollback failures, multi-ops | Implemented 7 real SQLAlchemy 2.0 + SQLite tests using real connections, `StaticPool`, and a thin DBAPI failure injector (`_FaultySQLiteConn`) — zero mocked commits, zero skipped tests. | `SQLAlchemyTransactionTracingIntegrationTests`: **7/7 PASS, 0 skipped**. |
| 7 | Complete mandatory baseline and regression tests using an isolated runtime (no mocked/skipped substitute) | Installed exact `requirements.txt` in isolated `/tmp/api_test_venv` and executed full `.ai/scripts/test/run_tests.py -v` on untouched `86d080a` AND on patched Wave 1A v2, proving exact zero-regression parity across all 419 pre-existing tests plus 20/20 new tests. Also caught & fixed a v1 `KeyError` in `legacy_v1` `push()` (`operation["local_seq"]`, `"sync_probe"`, `.hex()`). | Section 4 below (419 baseline vs. 439 patched, 0 regressions). |
| 8 | Preserve all existing API contracts, offline-first behavior, financial integrity, authentication, and environment isolation | Verified live Flask `url_map` 168/168 route parity, unchanged JSON response envelopes (header-only trace propagation), unchanged 401/409 auth & `ENVIRONMENT_MISMATCH` enforcement, and zero mutations outside `wave1a-deliverables/`. | `FlaskLifecycleAndContractIntegrationTests` + live `url_map` parity + full 439-test regression run. |

---

## 4. Verification Evidence (Strictly Separated: Verified vs. Pre-Existing vs. Pending)

### A. Verified in Isolated Runtime (`/tmp/api_test_venv`, Python 3.11 + exact `requirements.txt`)

| Check | Status | Exact Result |
|---|---|---|
| `git apply --check wave1a_api_dev.patch` on `86d080a` | **VERIFIED PASS** | Clean apply; exact `git status --short` = `2 A, 12 M` (`14` files) |
| `git apply --check wave1a_api_dev.patch` on latest `Dev_v01` (`ff5d692`) | **VERIFIED PASS** | Clean forward-compatible apply |
| `python -B -m compileall -q app .ai/tests` | **VERIFIED PASS** | 0 syntax/bytecode errors |
| Live Flask `app.url_map` Route & Method Parity (`86d080a` vs. Wave 1A v2) | **VERIFIED PASS** | `168 / 168` routes (`166` blueprint routes + `/` + `/check`), exact match `True` |
| New Wave 1A Suite: `run_tests.py -p test_trace_observability.py -v` | **VERIFIED PASS** | **`Ran 20 tests in 0.858s — OK` (20 passed, 0 failed, 0 errors, 0 skipped)** |
| Full Untouched Baseline Suite (`86d080a`): `run_tests.py -v` | **VERIFIED BASELINE** | `Ran 419 tests in 75.764s` — **349 passed**, 36 pre-existing failures, 26 pre-existing errors, 8 env-gated MySQL skips (`test_*_mysql.py`) |
| Full Patched Wave 1A v2 Suite (`86d080a` + patch): `run_tests.py -v` | **VERIFIED ZERO REGRESSIONS** | `Ran 439 tests in 80.331s` — **369 passed (+20/20 new)**, 36 failures (exact 36/36 match to baseline), 26 errors (exact 26/26 match to baseline), 8 skips (exact 8/8 match to baseline). **0 regressions.** |

> **Pre-Existing Baseline Note (Transparent Disclosure):** On untouched upstream commit `86d080a`, 34 of 59 test modules pass 100% in an isolated runtime (including all sync/core suites: `test_phase0_sync` 12/12, `test_operational_sync` 36/36, `test_device_system_sync` 22/22, `test_app_updates` 31/31, `test_phase1_workflow` 13/13, `test_phase0_readiness` 9/9, `test_phase1_qa_preparation` 4/4, `test_phase1_readiness` 2/2, `test_dashboard_source_sync` 2/2), while 6 MySQL-live modules (`8` tests) skip without MySQL credentials and 19 modules have 36 failures + 26 errors already present on untouched `86d080a` (not caused by Wave 1A; Wave 1A intentionally makes zero functional edits to existing business/admin logic).

### B. Pending Owner-Only Verification (Cannot Run Inside Ephemeral Sandbox)
1. **Live DEV MariaDB/MySQL Integration Suite (`test_*_mysql.py`, 8 skipped tests):** Requires owner's private DEV MySQL credentials and network access.
2. **Live DEV HTTPS & R2 Smoke Verification:** Requires deploying approved Wave 1A exclusively to the isolated DEV API instance (without touching `Hosting_v01`, `Test_v01`, `Tst_v01`, `Prd_v01`, or shared `.env`).
3. **Flutter POS Baseline & Two-Device DEV Testing (`App_Kallah_POS@657d031`):** Scheduled for Wave 1B after >95% independent approval of Wave 1A (`flutter analyze`, `flutter test`, offline billing, reconnect, restart, duplicate retry, conflict handling, Excel import, local export).

---

## 5. Rollback Guarantee (Non-Destructive)

To revert Wave 1A cleanly on an isolated `Dev_v01` checkout without affecting any database tables, R2 objects, SQLCipher data, device activation state, or pending outbox records:

```powershell
git apply --reverse --check wave1a_api_dev.patch
git apply --reverse wave1a_api_dev.patch
```

Wave 1A introduces **zero** DDL/schema migrations, **zero** API URL changes, **zero** JSON payload schema changes, and **zero** shared configuration changes.
