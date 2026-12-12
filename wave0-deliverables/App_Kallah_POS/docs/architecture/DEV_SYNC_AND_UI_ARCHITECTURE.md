# KALLAH POS (`Dev_v01`) — Sync & UI Architecture Governance Document

> **Repository:** `mani-baskar/App_Kallah_POS`  
> **Branch Scope:** `Dev_v01` ONLY  
> **Baseline Commit SHA:** `657d031d185d3608e74cf4e13cfba7fe02b98a8c` (`2026-12-12 07:30:42 +0530` — `fix(dev): keep record sync results visible above details`)  
> **Paired API Baseline:** `dnatechy/App_api.kallah.in` @ `Dev_v01` (`86d080a829dd0024b361fcb5b51fe814a0749b91`, `2026-12-11 21:31:04 +0530`)  
> **Release Channel Pin:** `lib/core/config/release_channel.dart` → `const releaseChannel = 'dev';`  
> **Status:** Wave 0 Documentation Baseline (Zero Runtime / Structural Code Changes Applied)

---

## 1. Baseline Verification Status (Honest Separation)

Unexecuted tests and unapplied repository pushes are **never** marked as passed.

| Verification Check | Status | Scope / Notes |
|---|---|---|
| Git HEAD SHA verification (`App_Kallah_POS@Dev_v01`) | **VERIFIED** | `657d031d185d3608e74cf4e13cfba7fe02b98a8c` (updated from prior `eac65cb`) |
| Static repository & file-size inventory (`lib/**/*.dart`, `test/*_test.dart`) | **VERIFIED** | `145,597` Dart lines across `lib/`; `35` test files in `test/`; `releaseChannel = 'dev'` verified |
| SQLCipher & local sync table schema verification (`app_database.dart`, `database_tables.dart`) | **VERIFIED** | SQLCipher `PRAGMA key` active; `syn_replica_commands`, `syn_replica_checkpoints`, `syn_replica_identity`, `sys_policy_leases` verified |
| Patch cleanliness check (`git apply --check wave0_pos_dev.patch` on `657d031`) | **VERIFIED** | Clean apply on `Dev_v01@657d031` |
| Commit & push of Wave 0 docs into original `mani-baskar/App_Kallah_POS@Dev_v01` | **PENDING_OWNER_EXECUTION** | Documentation sandbox has no GitHub push credentials; apply `wave0_pos_dev.patch` in local `Dev_v01` checkout and push |
| `flutter analyze` | **PENDING_OWNER_EXECUTION** | Flutter/Dart SDK not installed in sandbox; must run on owner Windows machine before structural changes |
| `flutter test` (`35` test files) | **PENDING_OWNER_EXECUTION** | Must run via PowerShell commands in Section 6 before structural changes |
| Local billing/save/sync performance baseline | **PENDING_OWNER_EXECUTION** | Must be captured on owner DEV device before Wave 1C |
| Real two-device DEV acceptance suite (Android + Windows/Tablet) | **PENDING_OWNER_EXECUTION** | Mandatory Phase 1 exit gate (Wave 1E) before Phase 2 UI restructuring |
| Executed checks that failed | **NONE (`0` FAILED)** | No executed Wave 0 read-only check failed |

---

## 2. Environment Boundaries & Offline-First Security Contract (Mandatory)

| Boundary | Actual Existing `Dev_v01` Implementation | Must-Preserve Rule |
|---|---|---|
| **Branch & Release Channel** | `Dev_v01`, `lib/core/config/release_channel.dart` (`releaseChannel = 'dev'`), `AppEnvironment.buildEnvironment` | Work **exclusively** on `Dev_v01`. Never modify `Tst_v01`, `Prd_v01`, or release channel pinning. |
| **API Routing & Isolation** | `X-Kallah-Env: dev`, `X-Kallah-Installation`, `X-Kallah-Timestamp`, `X-Kallah-Body-Sha256`, `X-Kallah-Regional-Names: 1`, `LD-` activation keys | Zero cross-environment fallback to `tst` or `prd`. |
| **Windows Local Storage Isolation** | `secure_device_store.dart` appends `.dev` suffix on Windows for non-PRD channels | Never share or overwrite PRD/TST local state on Windows. |
| **Offline-First & SQLCipher** | `app_database.dart` initializes SQLCipher (`PRAGMA key = "x'$keyHex'"`); local mutations commit atomically to SQLite + `syn_replica_commands` outbox | All supported local business operations MUST continue working with zero internet connectivity. Never drop, reset, or weaken SQLCipher encryption or pending outbox rows. |
| **Device Activation & RBAC** | `lib/activation/`, `sys_policy_leases`, `SignedEnvelopeVerifier`, `WriteLeaseAuthority` | Preserve activation state, signed offline leases, and RBAC permission checks across all waves. |

---

## 3. ACTUAL EXISTING ARCHITECTURE (`Dev_v01@657d031`)

This section documents the POS codebase **as it actually exists today**, before any Wave 1 or Phase 2 changes.

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│            ACTUAL EXISTING POS ARCHITECTURE (App_Kallah_POS @ Dev_v01)       │
├──────────────────────────────────────────────────────────────────────────────┤
│  PRESENTATION LAYER (Monolithic Feature Pages — 145,597 total Dart lines)    │
│   ├── lib/app.dart (3,204L) + lib/menu/ + lib/ui_kit/ + lib/core/widgets/    │
│   │    (657d031 updated lib/ui_kit/ui_kit.dart dialog visibility for single- │
│   │     record cloud sync checks)                                            │
│   └── lib/features/ (17 feature folders — UI, dialogs, state & DB mixed):    │
│        sales_new_bill_page.dart (4,607L) | assets_page.dart (3,924L)         │
│        credit_dues_page.dart (3,634L)    | employees_page.dart (3,586L)      │
│        cash_page.dart (3,578L)           | returns_page.dart (3,003L)        │
│        customers_page.dart (2,815L)      | suppliers_page.dart (2,576L)      │
│        dashboard_page.dart (2,524L)      | expenses_page.dart (2,448L)       │
│        purchase_page.dart (2,395L)       | branches_page.dart (2,374L)       │
│        data_import_service.dart (6,023L) | inventory_service.dart (4,215L)   │
│   Irregular legacy folder names: lib/Debug/, lib/Secret Page/,               │
│   lib/core/database/Data Inject/                                             │
├──────────────────────────────────────────────────────────────────────────────┤
│  SYNC & CONTROLLING CORE (8,368 lines across 5 files + media/settings)       │
│   ├── business_transaction_engine.dart (5,148L) — HttpBusinessReplica,       │
│   │    BusinessTransactionEngine, CustomerUpsertCommand,                     │
│   │    InventoryBusinessCommand, _FinancialWriteCapture, cloud record-check  │
│   ├── system_sync_engine.dart (1,117L) — SystemSyncEngine + UI widgets mixed │
│   ├── sync_policy.dart (1,024L) — TablePolicy, SignedEnvelopeVerifier,       │
│   │    WriteLeaseAuthority                                                   │
│   ├── controlling_engine.dart (752L) — orchestrates sync triggers/actions    │
│   ├── infrastructure_engine.dart (327L) — BackendTransport,                  │
│   │    InfrastructureEngine                                                  │
│   ├── media_sync_service.dart — R2 media/receipt font upload & download      │
│   └── feature_json_store.dart (276L) — print categories & JSON feature cfg   │
├──────────────────────────────────────────────────────────────────────────────┤
│  LOCAL ENCRYPTED STORAGE (SQLCipher + Secure Device Store)                   │
│   ├── app_database.dart (1,937L) + database_tables.dart (1,951L)             │
│   ├── Durable outbox & sync tables: syn_replica_commands (record_uid =       │
│   │    operation_uid, installation_uid, local_seq, aggregate_kind/uid,       │
│   │    request_hash, state), syn_replica_checkpoints, syn_replica_identity,  │
│   │    sys_policy_leases                                                     │
│   └── lib/activation/secure_device_store.dart (device credentials & keys)    │
└──────────────────────────────────────────────────────────────────────────────┘
```

### Actual Existing Sync Dependencies & Known Defects
1. **Sync Monolith & Scattered Diagnostics:** `business_transaction_engine.dart` (`5,148` lines) handles HTTP transport signing, command serialization, financial write capture, inventory/customer commands, snapshot recovery, checkpoint commits, and single-record cloud checks in one file. `system_sync_engine.dart` mixes sync networking with Flutter UI widgets (`SystemSyncLoadingLine`, `SystemNoticeBar`).
2. **Defect `DEF-SYNC-01` (`voidPostedBill` Financial Soft-Delete):** `lib/features/sales/sales_service.dart` (`voidPostedBill`, line 2128) emits financial tombstones rejected by the API financial-graph guard. Preserved untouched during structural refactoring; scheduled for separately approved **Wave 1D Patch #1**.
3. **Defect `DEF-SYNC-02` (`FeatureJsonStore` Print/Feature Settings):** `lib/core/common/feature_json_store.dart` uses `canonicalKey: 'inventory.products.update'` (line 101, not in `InventoryFunctionKeys`) and catches write/offline errors by saving locally as `'sync_status': 'SYNCED'` (lines 74, 85) without enqueuing an outbox command. Preserved untouched during structural refactoring; scheduled for separately approved **Wave 1D Patch #2**.

---

## 4. PROPOSED TARGET ARCHITECTURE (`Dev_v01` Only — Not Yet Applied)

> **Notice:** Nothing in this section has been implemented yet. **Phase 1 (Wave 1C)** requires Pre-Wave Change Manifest approval. **Phase 2 (POS UI Separation)** remains strictly locked until Phase 1 structural refactoring, Wave 1D defect fixes, and Wave 1E real two-device DEV acceptance evidence are approved.

### A. Phase 1 Target — POS Sync Engine Decomposition & Precision Sync Inspector (Wave 1C)

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│           PROPOSED PHASE 1 TARGET — POS SYNC & TRACEABILITY (Wave 1C)        │
├──────────────────────────────────────────────────────────────────────────────┤
│  ControllingEngine & BusinessTransactionEngine (Thin Compatibility Facades)  │
│    ├── Outbox & Idempotency Adapter (syn_replica_commands durable anchor:    │
│    │    operation_uid + installation_uid + local_seq + request_hash)         │
│    ├── Transport Adapter (attaches X-Kallah-Trace-Id, reads echoed header    │
│    │    and X-Kallah-Trace-Dropped warning header)                           │
│    ├── Engine / Domain Sync Adapters (all 6 engines traced):                 │
│    │    System | Business | Infrastructure | Media | Settings | Financial    │
│    ├── Cloud Parity & Recovery Adapter (reuses /sync/v2/record-check)        │
│    └── Bounded Async Redacted Trace Store (fixed cap, non-blocking, zero     │
│         keys/tokens/PII; explicit dropped-event counter -> TELEMETRY_        │
│         INCOMPLETE badge, NEVER falsely marks sync as VERIFIED/SYNCED)       │
│              │                                                               │
│              ▼                                                               │
│        In-App Sync Inspector (Precision Checkpoint Waterfall):               │
│        1. Local Save (post SQLCipher tx commit)                              │
│        2. Outbox (syn_replica_commands committed + retry/replay count)       │
│        3. API Transport (X-Kallah-Trace-Id + HTTP status)                    │
│        4. DB Commit/Rollback (post-commit confirmed vs failed/rolled back)   │
│        5. R2 Presign Issued vs Object Verified vs Transfer Verified          │
│        6. Peer Pull Served vs Peer SQLite Committed vs Checkpoint Confirmed  │
└──────────────────────────────────────────────────────────────────────────────┘
```

### B. Phase 2 Target — POS Feature UI Vertical Slices (Locked Until Phase 1 Exit Approved)

```text
  Each Migrated Feature (Pilot: Sales -> Inventory -> Customers/Credit -> ...)
  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐    ┌──────────────┐
  │    views/    │───▶│   widgets/   │    │ controllers/ │───▶│    data/     │
  │ Thin screens │    │ Reusable UI  │    │ State, rules │    │ SQLCipher &  │
  │ & routing    │    │ cards/modals │    │ & validation │    │ sync hooks   │
  └──────┬───────┘    └──────────────┘    └──────▲───────┘    └──────────────┘
         └────────── typed ViewModel ────────────┘
```

- Irregular legacy folders (`lib/Debug/`, `lib/Secret Page/`, `lib/core/database/Data Inject/`) will be normalized to snake_case only during Phase 2 with explicit Pre-Wave Change Manifest approval.

---

## 5. Mandatory Phase 1 Exit Gate Before Phase 2 (Wave 1E)

Phase 2 **cannot** begin based solely on `flutter analyze` or unit tests. Verified real two-device DEV evidence must pass for:
1. Offline billing (cash + credit) with zero internet connectivity, followed by reconnect & automatic sync
2. Application restart recovery preserving SQLCipher data, device activation, and pending `syn_replica_commands`
3. Duplicate retry idempotency (zero duplicate bills, payments, or stock movements)
4. Multi-device conflict handling & single-record cloud parity recovery
5. Media / receipt font R2 (`kallah-dev`) presign + actual upload/download verification & branch print-settings sync across both devices
6. Excel data import (`data_import_service.dart`) and local export integrity
7. Full checkpoint trace verification across System, Business, Infrastructure, Media, Settings, and Financial Sync (including verifying `peer_pull_served` vs. `peer_sqlite_committed` vs. `peer_checkpoint_confirmed`, and verifying dropped telemetry surfaces `TELEMETRY_INCOMPLETE` without falsifying sync status)

---

## 6. Read-Only Windows PowerShell Baseline Commands (Owner Execution)

Run these **read-only** PowerShell commands inside your local `App_Kallah_POS` checkout (on `Dev_v01`) to capture the locked Wave 0 baseline before any code edits:

```powershell
# 1. Verify branch, exact HEAD SHA (expect 657d031...), release channel pin, and clean tree
git rev-parse --abbrev-ref HEAD
git rev-parse HEAD
Get-Content lib/core/config/release_channel.dart
git status --short

# 2. Run Flutter static analyzer and measure baseline duration (read-only)
$analyzeTiming = Measure-Command {
    flutter analyze
}
Write-Output ("ANALYZE_EXIT_CODE=" + $LASTEXITCODE)
Write-Output ("ANALYZE_DURATION_SECONDS=" + [math]::Round($analyzeTiming.TotalSeconds, 2))

# 3. Run core sync, media, sales, inventory, SQLCipher, and release-channel tests (read-only)
$coreTiming = Measure-Command {
    flutter test `
        test/release_channel_test.dart `
        test/sqlite_system_sync_test.dart `
        test/media_sync_engine_test.dart `
        test/sales_billing_test.dart `
        test/inventory_module_test.dart `
        test/secret_db_service_test.dart `
        test/secret_recovery_test.dart
}
Write-Output ("CORE_TEST_EXIT_CODE=" + $LASTEXITCODE)
Write-Output ("CORE_TEST_DURATION_SECONDS=" + [math]::Round($coreTiming.TotalSeconds, 2))

# 4. Run full POS test suite (35 files) and record total baseline duration (read-only)
$fullTiming = Measure-Command {
    flutter test
}
Write-Output ("FULL_TEST_EXIT_CODE=" + $LASTEXITCODE)
Write-Output ("FULL_TEST_DURATION_SECONDS=" + [math]::Round($fullTiming.TotalSeconds, 2))
```
