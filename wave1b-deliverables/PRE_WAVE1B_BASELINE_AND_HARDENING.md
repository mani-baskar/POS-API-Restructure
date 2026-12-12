# Pre-Wave-1B Baseline Re-Verification & Telemetry Hardening Summary

> **Isolation & Preservation Notice:** All Wave 0 (`wave0-deliverables/`) and Wave 1A (`wave1a-deliverables/`) artifacts are strictly preserved untouched. All pre-Wave-1B verification evidence, telemetry hardening patch, failure root-cause analysis, POS baseline refresh, and the Wave 1B Change Manifest live exclusively inside `wave1b-deliverables/`. Original `App_api.kallah.in` and `App_Kallah_POS` repositories remain strictly read-only. **No Wave 1B structural code changes have been implemented yet; approval of `WAVE1B_CHANGE_MANIFEST.md` is required first.**

---

## 1. Requirement-by-Requirement Verification Matrix

| # | Pre-Wave-1B Requirement | Status | Evidence Artifact |
|---|---|---|---|
| 1 | Re-run baseline and patched regression tests against latest API `Dev_v01` commit `ff5d692` | **VERIFIED** | Section 2 below (`420` baseline vs. `440` Wave 1A vs. `443` Wave 1A + Hardening; **0 regressions**). Also checked forward compatibility with newer upstream commits up to `707f5a6`. |
| 2 | Preserve safe normalized tracing for legitimate secret-access routes without exposing sensitive values | **VERIFIED** | `wave1a_hardening_ff5d692.patch` (`_has_sensitive_route_content` preserves all **168/168** registered Flask routes including `/api/v1/devices/secret-access/{request,verify,recovery/request,recovery/verify}` while blocking PINs/passwords/OTPs/Bearer tokens/emails/phones/JWTs/query strings). |
| 3 | Ensure late asynchronous logging failures and missing events cannot falsely indicate complete telemetry | **VERIFIED** | `wave1a_hardening_ff5d692.patch` (`api_transport` emits `ENQUEUED` or `TELEMETRY_INCOMPLETE` — never premature `COMPLETE`; late async sink failures correlate back to `trace_id`, emit `trace_telemetry_degraded`, mark subsequent requests while sink outage persists, and stopped/undelivered queues report `MISSING_EVENTS` + `TELEMETRY_INCOMPLETE`). |
| 4 | Document root causes of the 36 pre-existing failures and 26 pre-existing errors separately without silently modifying unrelated business logic | **VERIFIED** | `PRE_EXISTING_BASELINE_FAILURES_ROOT_CAUSE.md` (100% of 36 failures + 26 errors + 8 MySQL skips individually cataloged; **0** unrelated business/test files altered). |
| 5 | Refresh POS baseline to latest `Dev_v01` commit | **VERIFIED** | `POS_BASELINE_REFRESH.md` (refreshed from `657d031` to latest `0c7fad0d4ffaa4fd209ca59b12d99debf8eb847f`). |
| 6 | Prepare exact Wave 1B Change Manifest (folder structure, file ownership, dependency map, compatibility facades, incremental sync-monolith extraction) | **READY FOR APPROVAL** | `WAVE1B_CHANGE_MANIFEST.md` (awaiting explicit user approval before structural code extraction). |

---

## 2. API `Dev_v01` Commit `ff5d692` Baseline & Regression Results

- **Evaluated Commit SHA:** `ff5d692889ac7f8bcb10669de90e11bf3e0b1824` (`2026-12-12 07:52:39 +0530` — `test(dev): verify held bill release reaches the peer feed`)
- **Isolated Test Runtime:** Python 3.11 + exact `requirements.txt` (`Flask 3.1.3`, `SQLAlchemy 2.0.55`, `PyMySQL`, `boto3`, `cryptography`, `requests`, `python-dotenv`) in ephemeral `/tmp/api_test_venv`
- **Preserved Wave 1A Patch SHA-256:** `e4b0715badef8d4d2d5e414b0f9c9dd1c9989bccc05250d0f09d7097eb67df33` (`wave1a-deliverables/wave1a_api_dev.patch`)
- **Pre-Wave-1B Hardening Patch SHA-256:** `e639c03d9c6458692d97204925a8ccb2d4ef67273ab8f5ae8638a2a7c0413215` (`wave1b-deliverables/wave1a_hardening_ff5d692.patch`, incremental 2-file patch on top of `ff5d692 + wave1a_api_dev.patch`)

| Isolated Run on `App_api.kallah.in@ff5d692` | Total Tests | Passed | Pre-Existing Failures | Pre-Existing Errors | Env-Gated MySQL Skips | Duration | Regressions vs. Untouched `ff5d692` |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1. Untouched Baseline (`ff5d692`) | 420 | 350 | 36 | 26 | 8 | 82.277s | — (baseline) |
| 2. `ff5d692` + `wave1a_api_dev.patch` | 440 | 370 (+20/20) | 36 (exact 36/36 match) | 26 (exact 26/26 match) | 8 (exact 8/8 match) | 91.933s | **0** |
| 3. `ff5d692` + `wave1a_api_dev.patch` + `wave1a_hardening_ff5d692.patch` | 443 | 373 (+23/23) | 36 (exact 36/36 match) | 26 (exact 26/26 match) | 8 (exact 8/8 match) | 87.548s | **0** |
| Hardened Observability Suite Alone (`-p test_trace_observability.py -v`) | 23 | **23** | **0** | **0** | **0** | 1.225s | **0** |

### Route Parity & Forward Compatibility Check
- **Live Flask `url_map` parity on `ff5d692`:** `168 / 168` routes exact match (`166` blueprint routes + `/` + `/check`), and all **168/168** routes pass `resolve_route_template(rule) == rule.rule` including all 4 `/api/v1/devices/secret-access/*` routes.
- **Newer Upstream `Dev_v01` Awareness (`ff5d692..707f5a6`):** Three additional commits were pushed to `App_api.kallah.in` `Dev_v01` after `ff5d692` up to `707f5a6b6f4af5d285bcbf088345834862798657` (`2026-12-12 10:34:39 +0530`):
  - `1897b75` — normalized record-check comparison & bounded diff details (`app/modules/sync/service.py`)
  - `5b90914` — ignored native bookkeeping cols in record-check and added `POST /api/v1/sync/v2/report-issue` (`app/modules/sync/routes.py`, `app/modules/sync/service.py`, bringing `707f5a6` to `169` live routes)
  - `707f5a6` — locked branch row (`lock_branch=True`) in `v2_changes`
  - Confirmed `git apply --check wave1a_api_dev.patch` still passes cleanly on `707f5a6`. When Wave 1B is approved, we will confirm with the owner whether Wave 1B implementation should rebase to `707f5a6` (or latest `Dev_v01` HEAD at that moment) so `POST /api/v1/sync/v2/report-issue` and the `v2_changes` branch lock are preserved 100%.

---

## 3. Pre-Wave-1B Hardening Details (`wave1a_hardening_ff5d692.patch`)

Only 2 files are touched in this incremental hardening patch (staged under `wave1b-deliverables/pre_wave1b_hardening/App_api.kallah.in/`):
1. `app/core/tracing.py`:
   - **Secret-Access Route Normalization (Req #2):** Added `_has_sensitive_route_content()` specifically for static Flask route templates so registered rules like `/api/v1/devices/secret-access/request`, `/api/v1/devices/secret-access/verify`, `/api/v1/devices/secret-access/recovery/request`, and `/api/v1/devices/secret-access/recovery/verify` preserve their normalized `route_template` while still rejecting emails, phone numbers, JWTs, query strings, signed URLs, path traversal, and control characters. All non-route data fields keep the strict `_has_sensitive_content()` guard.
   - **Late Async Sink Failure & Missing-Event Honesty (Req #3):**
     - Added `ENQUEUED` to `_ALLOWED_TELEMETRY_STATUS` and `DEGRADED_MISSING_EVENTS = "MISSING_EVENTS"`.
     - `finish_request_trace()` emits `telemetry_status="ENQUEUED"` (never premature `"COMPLETE"` while background sink delivery is still in-flight) or `"TELEMETRY_INCOMPLETE"` whenever any degradation is known.
     - Queue entries store `(line, request_state, meta)` so late async sink exceptions occurring **after** HTTP response return increment `sink_error_count`, increment `_consecutive_sink_failures` (flagging subsequent requests immediately while outage persists), record `trace_id` in `_failed_trace_ids` (`is_trace_degraded(trace_id)`), and emit a correlated `trace_telemetry_degraded` event with `telemetry_status="TELEMETRY_INCOMPLETE"`.
     - `AsyncTraceDispatcher.telemetry_health()` tracks `events_enqueued`, `events_delivered`, `pending_count`, and `missing_event_count`, returning `COMPLETE` **only** when `pending_count == 0` and all 5 degradation counters are zero.
2. `.ai/tests/test_trace_observability.py`:
   - Added 3 new real integration tests (bringing total to **23/23 passing, 0 skipped**):
     - `test_all_registered_flask_routes_preserve_normalized_route_template` (verifies all 168 routes)
     - `test_secret_access_routes_trace_normalized_template_without_exposing_payload_secrets` (verifies all 4 `/devices/secret-access/*` routes preserve normalized `route_template` with zero PIN/password/OTP/Bearer leakage)
     - `test_late_async_sink_failure_cannot_falsely_report_complete` & `test_missing_undelivered_events_on_stopped_dispatcher_reported_incomplete`

---

## 4. Pending Owner-Only Verification (Clearly Distinguished)

- Live DEV MySQL tests (`8` skipped tests in `test_*_mysql.py` requiring disposable MySQL URL/credentials).
- Live DEV HTTPS/R2 smoke test on isolated DEV instance (only after explicit deployment approval).
- Flutter POS runtime commands (`flutter analyze`, `flutter test`, and two-device DEV sync testing) on refreshed baseline `0c7fad0`.
