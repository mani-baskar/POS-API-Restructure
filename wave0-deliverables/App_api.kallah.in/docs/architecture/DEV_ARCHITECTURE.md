# KALLAH API (`Dev_v01`) — Architecture & Baseline Governance Document

> **Repository:** `dnatechy/App_api.kallah.in`  
> **Branch Scope:** `Dev_v01` ONLY  
> **Baseline Commit SHA:** `86d080a829dd0024b361fcb5b51fe814a0749b91` (`2026-12-11 21:31:04 +0530`)  
> **Paired POS Baseline:** `mani-baskar/App_Kallah_POS` @ `Dev_v01` (`eac65cbd86dde1778180b3493d840c1e1b2894dc`)  
> **Status:** Wave 0 Documentation Baseline (Zero Runtime / Structural Code Changes Applied)

---

## 1. Baseline Verification Status (Honest Separation)

Unexecuted tests are **never** marked as passed.

| Verification Check | Status | Scope / Notes |
|---|---|---|
| Git HEAD SHA verification (`App_api.kallah.in@Dev_v01`) | **VERIFIED** | `86d080a829dd0024b361fcb5b51fe814a0749b91` |
| Python bytecode compile (`python3 -m compileall -q app .ai/tests .ai/scripts`) | **VERIFIED** | Exited `0` with zero syntax errors |
| AST route & import dependency extraction (`app/modules/*`) | **VERIFIED** | `166` blueprint routes + `2` root endpoints (`/` & `/check`) = `168` total; `21,063` Python lines |
| Isolated Python unit/sync/admin test suites (`60` test files in `.ai/tests/`) | **PENDING_OWNER_EXECUTION** | Flask/SQLAlchemy/PyMySQL venv not present in documentation sandbox; must run on owner Windows/DEV venv |
| Live DEV MariaDB & Cloudflare R2 read-only preflight (`verify_api.py --environment DEV`) | **PENDING_OWNER_EXECUTION** | Requires owner DEV `.env`, MariaDB (`dnatechy_kallah`), and R2 (`kallah-dev`) |
| API request latency & sync batch performance baseline | **PENDING_OWNER_EXECUTION** | Must be captured via PowerShell commands in Section 6 before Wave 1A |
| Real two-device DEV acceptance suite | **PENDING_OWNER_EXECUTION** | Required Phase 1 exit gate (Wave 1E) before Phase 2 |
| Executed checks that failed | **NONE (0 FAILED)** | No executed Wave 0 read-only check failed |

---

## 2. Environment Boundaries & Isolation Contract (Mandatory)

| Boundary | Actual Existing `Dev_v01` Contract | Must-Preserve Rule |
|---|---|---|
| **Git Branch Scope** | `Dev_v01` (child checkout `~/api.kallah.in/dev` behind `Hosting_v01`) | Work **exclusively** on `Dev_v01`. Never modify `Hosting_v01`, `Test_v01`, `prd_v01`, `Publish`, or shared root `.env`. |
| **Gateway Pinning** | `KALLAH_DEPLOY_ENV=dev`; routes via `/dev/api/v1/*`, `X-Kallah-Route: dev`, `X-Kallah-Env: dev`, or `LD-` activation key prefix | `app/__init__.py` enforces `409 ENVIRONMENT_MISMATCH` if `X-Kallah-Env` conflicts with `KALLAH_DEPLOY_ENV`. Zero cross-environment fallback. |
| **Database Target** | MariaDB `dnatechy_kallah` via `app/core/database.py` (`_resolve_db_name`) | `KALLAH_DEPLOY_ENV=dev` rejects cross-environment DB access (`RuntimeError`). Local DEV LAN MariaDB enforces TLS by default unless explicitly opted out on private LAN. |
| **Object Storage (R2)** | Cloudflare R2 bucket `kallah-dev` via `app/integrations/r2.py` | Strict scoped bucket (`kallah-dev`). Never access `kallah-tst` or `kallah` (PRD). |
| **HTTP Contract & Admin Compatibility** | `166` `/api/v1/*` + `/api/v1/admin/*` routes + `/` + `/check`; JSON envelope `{"success": bool, "data"|"error": ..., "request_id": ...}` | Zero URL, HTTP method, payload schema, error code, or Admin compatibility breakage. |

---

## 3. ACTUAL EXISTING ARCHITECTURE (`Dev_v01@86d080a`)

This section describes the codebase **as it actually exists today**, before any Wave 1 changes.

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│           ACTUAL EXISTING API RUNTIME (App_api.kallah.in @ Dev_v01)          │
├──────────────────────────────────────────────────────────────────────────────┤
│  Entry: Hosting_v01 passenger_wsgi.py (--worker dev) OR Windows local_dev.py │
│    └── app/__init__.py :: create_app()                                       │
│         ├── before_request: mints g.request_id (24 hex chars) + env check    │
│         ├── after_request: security headers + X-Request-ID                   │
│         ├── register_error_handlers(app) (app/core/errors.py)                │
│         └── registers 15 Flask blueprints (166 routes) + / + /check          │
├──────────────────────────────────────────────────────────────────────────────┤
│  CORE LAYER (app/core/ — 10 files)                                           │
│   config.py (437L) | database.py (111L) | security.py | errors.py            │
│   response.py | feature_policy.py (232L) | business_access.py                │
│   business_catalog.py | device_crypto.py | device_schema.py | pilot.py       │
│   NOTE: No request trace_id propagation, no DB commit/rollback hooks,        │
│         no bounded async structured telemetry logger.                        │
├──────────────────────────────────────────────────────────────────────────────┤
│  MONOLITHIC & TANGLED MODULE LAYER (app/modules/ — 15 modules, 21,063L)      │
│   ├── sync/service.py ................ 5,313 lines (v1 + all 30 v2 domains   │
│   │                                    + financial graph + record-check)     │
│   ├── devices/service.py ............. 1,760 lines + system_sync.py (685L)   │
│   ├── platform_admin/management.py ... 1,745 lines + service.py (624L)       │
│   ├── sync/business/module_graphs.py .   813 lines + customers.py (273L)     │
│   ├── business_counter/service.py ....   802 lines (overlaps phase1/sync)    │
│   ├── media_sync/service.py ..........   662 lines (R2 upload/manifest/dl)   │
│   └── Circular imports across sync <-> business_counter/devices/inventory/   │
│       phase1/purchases/suppliers AND devices <-> platform_admin.             │
├──────────────────────────────────────────────────────────────────────────────┤
│  PERSISTENCE & INTEGRATIONS                                                  │
│   ├── app/core/database.py (SQLAlchemy 2.0 + PyMySQL, lazy lru_cache engine) │
│   │    Writers use BOTH transaction() AND direct get_engine().begin()        │
│   └── app/integrations/r2.py (boto3 S3 client for Cloudflare R2 kallah-dev)  │
└──────────────────────────────────────────────────────────────────────────────┘
```

### Actual Existing Structural Pain Points
1. **Sync Monolith:** `app/modules/sync/service.py` (`5,313` lines) combines 7 distinct concerns (v1 legacy sync, v2 capability/schema guards, regional/branch settings/work items, 8 inventory domain writers, supplier/CRM writers, financial graph validation/ledgers/writers, and v2 transport orchestrators).
2. **Circular Cross-Module Imports:** `sync` imports from 6 sibling business modules while all 6 sibling modules import back from `sync` (detailed in `MODULE_OWNERSHIP_AND_DEPENDENCIES.md`).
3. **No Unified End-to-End Traceability:** `g.request_id` is freshly generated per HTTP request and never linked across POS local save, outbox retries, DB commit/rollback events, R2 presign/upload operations, or peer-device pull cursors.
4. **BOM Encoding Artifact Observed:** At least one Python file under `app/modules/business_counter/` contains a leading UTF-8 BOM (`U+FEFF`), which caused naive `ast.parse` without `utf-8-sig` to fail (verified during Wave 0 inspection).

---

## 4. Known Existing Defects (Documented — Preserved Untouched in Wave 0 & 1A–1C)

Per Safeguard #11, these two known defects are **not** mixed into structural refactors; they are scheduled for separately approved functional patches in **Wave 1D** before Phase 2:

1. **Defect 1 — `voidPostedBill` Financial Soft-Delete Tombstone Rejection:**
   - **Location:** POS `lib/features/sales/sales_service.dart` (`voidPostedBill`, line 2128) ↔ API `app/modules/sync/service.py` (financial-graph validation).
   - **Behavior:** POS emits financial tombstones for voided posted bills, which the current API financial-graph guard rejects. Local bill deletion does not equate to verified hosting or peer-device sync.
2. **Defect 2 — `FeatureJsonStore` Permission Key Mismatch & Offline Local-`SYNCED` Fallback:**
   - **Location:** POS `lib/core/common/feature_json_store.dart` (lines 74, 85, 101) ↔ API `app/modules/devices/system_sync.py` (`REPLICABLE_BRANCH_SETTING_KEYS`).
   - **Behavior:** POS writes using `canonicalKey: 'inventory.products.update'` (not present in `InventoryFunctionKeys`) and catches write/offline errors by persisting locally as `sync_status = 'SYNCED'` without enqueuing an outbox command, preventing guaranteed peer delivery of branch print settings.
3. **Gateway / Hosting Verification Note (Out of `Dev_v01` Code Scope — Owned by `Hosting_v01`):**
   - `Hosting_v01`'s `.ai/scripts/hosting/verify_api.py` (`probe()` line 19 / `verify_prd_updates()` line 87) attempts `json.loads()` on non-HEAD responses including `POST`/`PUT`/`DELETE` 405/403 rejections where Apache/Passenger may return HTML. Logged for awareness only; `Hosting_v01` is strictly untouched during `Dev_v01` work.

---

## 5. PROPOSED TARGET ARCHITECTURE (`Dev_v01` Only — Not Yet Applied)

> **Notice:** Nothing in this section has been implemented yet. Each wave requires an approved Pre-Wave Change Manifest before any structural change occurs.

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│            PROPOSED TARGET ARCHITECTURE (App_api.kallah.in @ Dev_v01)        │
├──────────────────────────────────────────────────────────────────────────────┤
│  1. CORE FOUNDATION & NON-BLOCKING OBSERVABILITY (Wave 1A)                   │
│     ├── app/core/tracing.py : X-Kallah-Trace-Id + persistent operation_uid   │
│     │   correlation + bounded async queue logger (strictly redacted,         │
│     │   drop-oldest overflow policy, zero blocking on request/tx path)       │
│     ├── app/core/database.py : SQLAlchemy engine begin/commit/rollback hooks │
│     │   instrumenting BOTH transaction() AND direct get_engine().begin()     │
│     └── app/integrations/r2.py : non-blocking R2 operation trace hooks       │
├──────────────────────────────────────────────────────────────────────────────┤
│  2. UNCHANGED EXTERNAL ROUTE SURFACE (100% of 168 Endpoints Preserved)       │
│     Central catalog & unchanged Flask blueprints (/api/v1/*, /api/v1/admin/*)│
├──────────────────────────────────────────────────────────────────────────────┤
│  3. DECOMPOSED SYNC ENGINE BEHIND COMPATIBILITY FACADE (Wave 1B)             │
│     app/modules/sync/service.py becomes a thin re-export facade delegating:  │
│     ├── sync/transport/   : v1 legacy, v2 commands, changes, snapshot,       │
│     │                       checkpoints, record_check                        │
│     ├── sync/context/     : scope/epoch, capabilities, schema guards, policy │
│     ├── sync/domains/     : financial_graph, inventory, suppliers_crm,       │
│     │                       settings_regional, work_items                    │
│     └── Shared contracts break circular imports with business modules        │
├──────────────────────────────────────────────────────────────────────────────┤
│  4. CLEARLY GROUPED BUSINESS & PLATFORM DOMAINS (Wave 1B)                    │
│     Identity & Devices | Business Operations | Media & Distribution | Admin  │
│     (All existing imports & blueprint registrations preserved)               │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 6. Read-Only Windows PowerShell Baseline Commands (Owner Execution)

Run these **read-only** PowerShell commands inside your local `App_api.kallah.in` checkout (on `Dev_v01`) before approving Wave 1A, and archive the output as the locked Wave 0 baseline:

```powershell
# 1. Verify branch, exact HEAD SHA, and clean working tree (read-only)
git rev-parse --abbrev-ref HEAD
git rev-parse HEAD
git status --short

# 2. Verify Python bytecode compilation (read-only)
python -m compileall -q app .ai/tests .ai/scripts
if ($LASTEXITCODE -eq 0) { Write-Output "API_COMPILEALL_OK" }

# 3. Capture isolated baseline unit test results & duration (read-only, SQLite fixtures)
$env:PYTHONPATH = ".;.ai/scripts"
$testTiming = Measure-Command {
    python -m unittest discover -s .ai/tests -p "test_*.py" -v
}
Write-Output ("TEST_EXIT_CODE=" + $LASTEXITCODE)
Write-Output ("TEST_DURATION_SECONDS=" + [math]::Round($testTiming.TotalSeconds, 2))

# 4. Optional read-only DEV DB/R2/API preflight (only if local DEV .env is configured)
# python -B .ai/scripts/hosting/verify_api.py --environment DEV
```

> **Rule:** Never run DDL, migrations, `git reset --hard`, or `Hosting_v01` deploy commands during baseline capture.
