# Wave 1A Deliverables — Manifest, Isolation Attestation & Verification Evidence

> **Workspace Repository:** `POS-API-Restructure` (Isolated Staging Deliverables ONLY)  
> **Target Reference Repository (Read-Only):** `dnatechy/App_api.kallah.in` @ `Dev_v01` (`86d080a829dd0024b361fcb5b51fe814a0749b91`)  
> **Paired POS Reference (Read-Only):** `mani-baskar/App_Kallah_POS` @ `Dev_v01` (`657d031d185d3608e74cf4e13cfba7fe02b98a8c`)  
> **Patch Artifact:** `wave1a-deliverables/wave1a_api_dev.patch` (`122,744` bytes, `sha256_16=fbe790ee52d421c4`)  
> **Integration Status:** **STAGED IN `wave1a-deliverables/` ONLY** — NOT integrated, committed, pushed, or deployed to any original repository.

---

## 1. Strict Workspace & Environment Isolation Attestation

- Original `App_api.kallah.in` and `App_Kallah_POS` repositories were accessed **strictly read-only**.
- Patch generation, `git apply --check`, bytecode compilation, route-parity checks, and unit tests were executed **exclusively on isolated temporary copies** checked out at exact baseline `86d080a829dd0024b361fcb5b51fe814a0749b91`.
- Zero changes to `Hosting_v01`, `Test_v01`, `Tst_v01`, `prd_v01`, `Prd_v01`, `Publish`, MariaDB schemas/data, Cloudflare R2 objects, or shared `.env`.
- Zero changes to `requirements.txt` (uses Python 3.10+ stdlib + existing Flask/SQLAlchemy/boto3).
- Zero changes to any of the `168` API URLs (`166` blueprint routes + `/` + `/check`), HTTP methods, JSON response envelopes (`success`, `data`/`error`, `request_id`), error codes, or Admin app contracts.

---

## 2. Exact Wave 1A File Manifest (Verified `git status --short`: 2 Created, 12 Modified)

### Created Files (`2`)
1. `App_api.kallah.in/app/core/tracing.py` — Non-blocking bounded async trace dispatcher (`queue.Queue(maxsize=512)`, `<= 2048` bytes/event, `put_nowait()`, daemon drain + `<= 250ms` `atexit` flush, `try/except` failure isolation), `X-Kallah-Trace-Id` validation/minting, independent per-operation `contextvars.ContextVar` scope (`operation_trace_scope`), strict `ALLOWED_FIELDS` allowlist + sensitive-pattern redaction, and explicit dropped-event tracking (`dropped_total`, per-request `dropped_count`, `trace_telemetry_degraded` with `telemetry_status="TELEMETRY_INCOMPLETE"`, and `X-Kallah-Trace-Dropped` header).
2. `App_api.kallah.in/.ai/tests/test_trace_observability.py` — `8` pure-stdlib core unit tests (`TraceCoreUnitTests`) + `2` Flask/SQLAlchemy integration tests (`TraceApiIntegrationTests`).

### Modified Files (`12`)
1. `App_api.kallah.in/app/__init__.py` — Initializes request trace in `before_request`; echoes `X-Kallah-Trace-Id` (and `X-Kallah-Trace-Dropped` when `> 0`) in `after_request`; emits non-blocking `api_transport` event. JSON response bodies unchanged.
2. `App_api.kallah.in/app/core/errors.py` — Emits redacted `api_error` events with `trace_id`, `request_id`, active `operation_uid`, and `error_code`. JSON error envelopes unchanged.
3. `App_api.kallah.in/app/core/database.py` — Adds `attach_transaction_tracing(engine)` and `begin_transaction(engine=None)` using per-connection `Connection.info["kallah_tx"]` snapshots. Emits `db_commit_confirmed` (`commit_confirmed=True`) **ONLY AFTER** DBAPI `commit()` completes cleanly; emits `db_commit_failed` (`commit_confirmed=False`) if commit raises, and `db_rollback` (`commit_confirmed=False`) on rollback.
4. `App_api.kallah.in/app/integrations/r2.py` — Adds transparent `_TracedR2Client` proxy via `wrap_r2_client()` / `get_r2_client()` separating `r2_presign_issued` (`transfer_verified=False`, `object_verified=False`, zero signed URL logged) from `r2_object_verified` (`head_object`), `r2_object_read` (`get_object`), `r2_object_written` (`put_object`), and `r2_operation_failed`.
5. `App_api.kallah.in/app/modules/sync/service.py` — Wraps every operation in `v2_commands` and legacy `push` in an independent `operation_trace_scope(...)` + `begin_transaction(engine)`, distinguishing `REPLAYED` vs. `APPLIED`/`REJECTED` post-commit; reads `record_uid` in `v2_changes` for server-side `peer_pull_served` / `peer_pull_change_served` (`peer_sqlite_committed=False`, **zero JSON payload change**); emits `peer_checkpoint_confirmed` (`commit_confirmed=True`) in `v2_checkpoints` only after DB commit succeeds; instruments `v2_record_check`, `v2_snapshot`, and legacy `pull`.
6. `App_api.kallah.in/app/modules/sync/routes.py` — Tags `sync_engine` (`infrastructure_sync`, `financial_sync`, `business_v2`, `financial_v2`, `legacy_v1`) across all `17` sync routes.
7. `App_api.kallah.in/app/modules/devices/routes.py` — Tags `sync_engine="system_sync"` / `"settings_sync"` across device activation, status, system-sync, device-command, and branch-settings routes.
8. `App_api.kallah.in/app/modules/devices/system_sync.py` — Emits `system_sync_snapshot_served` (`peer_sqlite_committed=False`) after snapshot assembly.
9. `App_api.kallah.in/app/modules/media_sync/routes.py` — Tags `sync_engine="media_sync"` on all `5` media routes.
10. `App_api.kallah.in/app/modules/voice_models/routes.py` — Tags `sync_engine="media_sync"`, `domain="voice_models"` on both voice-model routes.
11. `App_api.kallah.in/app/modules/app_updates/routes.py` — Tags `sync_engine="infrastructure_sync"`, `domain="app_updates"` on `/app-updates/latest`.
12. `App_api.kallah.in/app/modules/phase1/routes.py` — Tags `sync_engine="financial_phase1"` on all `8` Phase-1 financial routes.

---

## 3. Honest Verification Status (Implemented vs. Verified vs. Pending)

Unexecuted tests are **never** marked as passed.

| Verification Item | Status | Exact Evidence / Detail |
|---|---|---|
| Wave 1A implementation across all `2` new + `12` modified files in `wave1a-deliverables/` | **IMPLEMENTED & VERIFIED** | Exact `git status --short` on isolated copy: `A=2, M=12, total=14` |
| `git apply --check` & `git apply` of `wave1a_api_dev.patch` on fresh isolated clone at `86d080a` | **VERIFIED (PASS)** | Clean apply, `0` conflicts, `sha256_16=fbe790ee52d421c4` |
| `python3 -B -m compileall -q app .ai/tests .ai/scripts` on patched isolated copy | **VERIFIED (PASS)** | Exited `0`, zero syntax errors |
| AST route contract parity check (baseline `86d080a` vs. patched isolated copy) | **VERIFIED (PASS)** | `166/166` blueprint routes + `/` + `/check` 100% identical |
| `TraceCoreUnitTests` (`8` tests in `.ai/tests/test_trace_observability.py`) on patched isolated copy | **VERIFIED (`8/8` PASS)** | Ran in `0.100s`: trace ID sanitization, allowlist/secret redaction & 2048B cap, 4-thread × 4-op `ContextVar` isolation & replay distinction, bounded queue overflow & explicit `TELEMETRY_INCOMPLETE` degraded notice, sink exception isolation, R2 presign vs. object-verified vs. failure, post-commit vs. commit-failure vs. rollback contract, and `peer_pull_served` vs. `peer_checkpoint_confirmed` |
| `TraceApiIntegrationTests` (`2` tests in `.ai/tests/test_trace_observability.py`) | **PENDING_OWNER_EXECUTION (`2` SKIPPED HERE)** | Skipped cleanly with `Requires Flask and SQLAlchemy runtime`; must execute in owner Python venv on isolated copy |
| Pre-Wave 1A baseline + post-Wave 1A regression run of all `59` existing API test files (`run_tests.py`) | **PENDING_OWNER_EXECUTION** | Must execute in owner Python venv (baseline before patch, regression after patch on isolated copy) |
| POS baseline (`flutter analyze` + `flutter test` across `35` files) & performance measurements | **PENDING_OWNER_EXECUTION** | Must execute on owner Windows Flutter environment before any POS changes |
| Real DEV local HTTPS verification (`.ai/scripts/windows/local_dev.py`) | **PENDING_OWNER_EXECUTION** | Requires owner DEV `.env`, `dnatechy_kallah`, and `kallah-dev` |
| Executed checks that failed | **NONE (`0` FAILED)** | Zero failures among executed checks |

---

## 4. Owner Windows PowerShell Verification Commands (Isolated Copy — Original Repos Untouched)

Run these commands on a **temporary isolated copy** of `App_api.kallah.in@86d080a` (never on your live repo until separate explicit integration approval):

```powershell
# 1. Create an isolated test clone at exact baseline SHA 86d080a
$iso = "$env:TEMP\api_dev_wave1a_verify"
if (Test-Path $iso) { Remove-Item -Recurse -Force $iso }
git clone --single-branch --branch Dev_v01 https://github.com/dnatechy/App_api.kallah.in.git $iso
Push-Location $iso
git checkout 86d080a829dd0024b361fcb5b51fe814a0749b91

# 2. Mandatory BEFORE-PATCH baseline test & duration run (59 existing test files)
$baseTime = Measure-Command { python .ai/scripts/test/run_tests.py -v }
Write-Output ("BASELINE_EXIT=" + $LASTEXITCODE + " BASELINE_S=" + [math]::Round($baseTime.TotalSeconds, 2))

# 3. Apply Wave 1A patch cleanly on the isolated copy ONLY
git apply --check path\to\wave1a-deliverables\wave1a_api_dev.patch
git apply path\to\wave1a-deliverables\wave1a_api_dev.patch
git status --short   # Expect exactly 2 untracked/new + 12 modified = 14 files

# 4. Run full Wave 1A test suite (all 10 tests: 8 core + 2 Flask/SQLAlchemy integration)
python -m compileall -q app .ai/tests .ai/scripts
python .ai/scripts/test/run_tests.py -p test_trace_observability.py -v

# 5. Run all 60 API test files (59 baseline + 1 new) and compare duration against baseline
$afterTime = Measure-Command { python .ai/scripts/test/run_tests.py -v }
Write-Output ("POST_W1A_EXIT=" + $LASTEXITCODE + " POST_W1A_S=" + [math]::Round($afterTime.TotalSeconds, 2))

Pop-Location
```
