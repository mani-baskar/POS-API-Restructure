# Wave 1C Baseline Alignment — POS `Dev_v01@3c6cc3e` & API `Dev_v01@eeae347` (Revision 3)

> **Strict Read-Only & Pre-Execution Governance Notice:**
> - Original repositories (`App_Kallah_POS` and `App_api.kallah.in`) were inspected strictly read-only. Zero commits, pushes, merges, or deployments have been made.
> - `wave0-deliverables/`, `wave1a-deliverables/`, and `wave1b-deliverables/` are 100% preserved untouched (all original patch SHA-256 digests verified unchanged).
> - The API `eeae347` baseline alignment patch is delivered separately under `wave1c-deliverables/api_alignment_eeae347/`.
> - **Zero POS Wave 1C structural implementation code has been written yet.** Execution begins only after independent review (>95%) and explicit owner approval of `WAVE1C_CHANGE_MANIFEST.md` (Revision 3).

---

## 1. Verified POS `Dev_v01` Baseline (`App_Kallah_POS`)

| Field | Wave 1B Preflight | Wave 1C Rev 2 | **Wave 1C Rev 3 (Current Verified Baseline)** |
|---|---|---|---|
| Repository | `https://github.com/mani-baskar/App_Kallah_POS` | Same | Same |
| Branch | `Dev_v01` | `Dev_v01` | `Dev_v01` |
| Commit SHA | `c3357a4e7024aeb8fa27bbc1becc453cfaea284f` | `478b1aaf15f9721fcd317c913f7e3fa8c35360bc` | **`3c6cc3e2291690dbd56b924bb9ae3af11800e44f`** |
| Commit Timestamp | `2026-12-12 10:53:30 +0530` | `2026-12-12 12:40:10 +0530` | **`2026-12-12 16:31:29 +0530`** |
| Commit Subject | `fix(dev): surface exact syncRecord guard/exception reasons for Send Error` | `fix(dev): allow sync to replay an already removed held bill line` | **`feat(dev): print customer and supplier billing details`** |
| Dart Source Files (`lib/**/*.dart`) | 150 | 150 | 150 |
| Dart Test Files (`test/**/*.dart`) | 35 | 35 | 35 |
| Third-Party Dependencies (`pubspec.yaml`) | Baseline | Baseline | **Unchanged (0 new packages needed for Wave 1C)** |

### Exact Delta `478b1aa..3c6cc3e` (16 files, `+273 / -46`) — Zero Sync Engine Conflicts
All 16 changed files between `478b1aa` and `3c6cc3e` are outside the sync engine modules (`0` lines modified in `business_transaction_engine.dart`, `system_sync_engine.dart`, `sync_policy.dart`, `controlling_engine.dart`, `infrastructure_engine.dart`, `media_sync_service.dart`, `voice_model_store.dart`, `device_data_request_engine.dart`, `backup_sync_page.dart`, `app_database.dart`, `database_tables.dart`, and `app_environment.dart`):

- **Customer & Supplier Billing Profile, Contact, Email, Business Address & Print Fixes (Preserved Untouched in Wave 1C):**
  - `lib/core/common/module_foundation/module_foundation.dart` (`+91 / -9`)
  - `lib/core/common/print/bill_printer_config.dart` (`+4`), `lib/core/common/print/print_engine.dart` (`+12`)
  - `lib/features/customers/customers_page.dart` (`+24 / -5`), `lib/features/customers/customers_service.dart` (`+4 / -11`)
  - `lib/features/suppliers/suppliers_page.dart` (`+22 / -5`), `lib/features/suppliers/suppliers_service.dart` (`+2`)
  - `lib/features/sales/sales_history_page.dart` (`+6 / -1`), `lib/features/sales/sales_new_bill_page.dart` (`+21 / -3`), `lib/features/sales/sales_service.dart` (`+32 / -5`)
  - `lib/features/purchase/purchase_page.dart` (`+6 / -2`), `lib/features/purchase/purchase_service.dart` (`+16 / -3`)
  - Tests: `test/print_engine_test.dart` (`+5`), `test/purchase_module_test.dart` (`+5 / -2`), `test/sales_billing_test.dart` (`+14`)
  - Context: `.ai/PROJECT_CONTEXT.md` (`+9`)

### Mandatory Latest POS Sync & Billing Fixes Preserved Verbatim in Wave 1C
1. **`3c6cc3e2` (`478b1aa..3c6cc3e`, +273 / -46 across 16 files):** Preserves customer and supplier billing profile, contact, email, business address, sales/purchase billing, and bill printing fields intact — Wave 1C touches none of these files and preserves all `CustomerDomainAdapter` / `SupplierDomainAdapter` payload mappings verbatim.
2. **`478b1aaf` (`c3357a4..478b1aa`, +44 / -1 across 3 files):** Inside `ModuleDomainAdapter` (`business_transaction_engine.dart:5061`), keeps a matching deleted `pos_sale_lines` row intact when a released held bill replays a line that was already removed while held, while continuing to throw `StateError` on new deletions of active posted lines.
3. **`c3357a4e` (`0c7fad0..c3357a4`, +63 / -5 across 2 files):** `ControllingEngine.syncRecord` surfaces explicit unavailable guard reasons (`business_writes_disabled`, `replica_missing`, `epoch_mismatch`, `filter_mismatch`, `installation_mismatch`) and sanitized exception summaries in `lastRecordSyncIssue` for Send Error reporting.
4. **`0c7fad0d` & `a61e6c26`:** Distinct Record Sync status, bounded diff display, and Send Error button wired to `POST /api/v1/sync/v2/report-issue`.
5. **`b7dfe1b6`:** Retains unchanged held bill lines at checkout.

---

## 2. Refreshed Companion API Baseline (`App_api.kallah.in` `Dev_v01@eeae347`)

### Exact Upstream Delta `707f5a6..eeae347` (4 files, `+32 / -6`)
- **Commit SHA:** `eeae347af887c2847e51582365cb403a6cac258e` (`2026-12-12 16:30:11 +0530`)
- **Subject:** `fix(dev): sync customer and supplier billing profiles`
- **Changed Files:**
  - `app/modules/sync/business/customers.py` (`+9 / -2`): persists and projects customer `email`, `billing_name`, `business_address`, `tax_number`, and contact profile fields.
  - `app/modules/sync/service.py` (`+8 / -3`): updates `_v2_supplier_projection` and `_v2_apply_supplier` to project and persist supplier billing profile, contact, email, and business address fields.
  - `.ai/tests/test_operational_sync.py` (`+8 / -1`): adds billing profile round-trip sync assertions for customers and suppliers.
  - `.ai/ChatGPTHandBook.md` (`+7`).

### Separate API Baseline Alignment Patch (Zero Modification to Prior Waves)
Because `eeae347` edited `_v2_supplier_projection` and `_v2_apply_supplier` inside the monolith `app/modules/sync/service.py` (which the approved Wave 1B architecture extracts into `app/modules/sync/business/suppliers_crm.py`), `wave1b-deliverables/wave1b_api_dev.patch` is left **100% untouched**. Instead, a separate baseline alignment patch has been generated and verified under `wave1c-deliverables/api_alignment_eeae347/`:

- **`wave1c-deliverables/api_alignment_eeae347/wave1b_api_dev_aligned_eeae347.patch`** — exact Wave 1B modular architecture rebased onto `eeae347` with `eeae347`'s 11-line supplier billing profile projection/apply logic preserved verbatim in `app/modules/sync/business/suppliers_crm.py` and `customers.py` preserved untouched.
- **`wave1c-deliverables/api_alignment_eeae347/suppliers_crm.py`** — staged reference copy of the aligned module.

### Complete API Patch Chain & Integrity Table (`eeae347` Base)

| Order | Layer | Artifact | Status on `eeae347` | SHA-256 |
|---:|---|---|---|---|
| 0 | Base Commit | `App_api.kallah.in` `Dev_v01@eeae347af887c2847e51582365cb403a6cac258e` | Verified (`169` routes, `420` baseline tests) | — |
| 1 | Wave 1A Patch (Untouched) | `wave1a-deliverables/wave1a_api_dev.patch` | **`git apply --check` PASS** | `e4b0715badef8d4d2d5e414b0f9c9dd1c9989bccc05250d0f09d7097eb67df33` |
| 2 | Pre-1B Hardening Patch (Untouched) | `wave1b-deliverables/wave1a_hardening_ff5d692.patch` | **`git apply --check` PASS** | `e639c03d9c6458692d97204925a8ccb2d4ef67273ab8f5ae8638a2a7c0413215` |
| 3 | **Wave 1B Aligned Patch (Separate)** | **`wave1c-deliverables/api_alignment_eeae347/wave1b_api_dev_aligned_eeae347.patch`** | **`git apply --check` PASS** | **`c15f831afb32768d1be54a84dc1ddf5ca50a413a0b2cbbf55f397c931e89c767`** |
| Ref | Original Wave 1B Patch (Untouched) | `wave1b-deliverables/wave1b_api_dev.patch` | Preserved untouched for `707f5a6` (`98%` approved) | `1ab9ffe4044f97b970fd2516f90ba2d26f59126478c1e36678a9ad0b0c4afd01` |

### Verified `eeae347` Isolated Verification & Full Regression Parity Evidence
Executed in a fresh, isolated local clone of `App_api.kallah.in@eeae347` (original repository strictly read-only):

| Verification Check | Untouched `eeae347` Baseline | `eeae347` + Wave 1A + Hardening + Aligned Wave 1B | Verdict |
|---|---:|---:|---|
| Forward `git apply --check` & apply (3-patch chain) | — | 3/3 clean applies | **VERIFIED PASS** |
| Flask `url_map` routes & HTTP methods | 169 routes | 169 routes (`169/169 EXACT_MATCH`) | **VERIFIED PASS** |
| `test_operational_sync.py` (incl. `eeae347` billing profile tests) | — | **38/38 OK** (`9.664s`) | **VERIFIED PASS** |
| `test_sync_module_facade_parity.py` | — | **7/7 OK** (`10.194s`) | **VERIFIED PASS** |
| `test_trace_observability.py` | — | **23/23 OK** (`1.540s`) | **VERIFIED PASS** |
| Full `unittest discover -s .ai/tests` — Total Tests | `420` (`77.019s`) | `450` (`90.802s`, +30 new Wave 1A/1B tests) | **VERIFIED PARITY** |
| Full Suite — Passed | `350` | **`380`** (+30 passed) | **VERIFIED PASS** |
| Full Suite — Pre-Existing Failures | `36` | `36` (`NEW_FAILS = 0`, `RESOLVED_FAILS = 0`) | **0 REGRESSIONS** |
| Full Suite — Pre-Existing Errors | `26` | `26` (`NEW_ERRS = 0`, `RESOLVED_ERRS = 0`) | **0 REGRESSIONS** |
| Full Suite — Env-Gated MySQL Skips | `8` | `8` (live MySQL env vars unset in isolated container) | **PENDING (LIVE DEV)** |
| Reverse `git apply --reverse --check` & rollback (3 patches) | — | `CLEAN_ZERO_DIFF` (`git status` clean) | **VERIFIED PASS** |

> **Honest Status Boundary:** The `8` env-gated MySQL tests and live DEV API deployment/smoke tests are explicitly **PENDING** (never marked passed) and require owner execution against DEV infrastructure. The `36` pre-existing failures and `26` pre-existing errors are identical byte-for-byte between untouched `eeae347` and patched `eeae347` (documented in Wave 1B `BASELINE_FAILURE_ROOT_CAUSES.md`).

---

## 3. POS <-> API End-to-End Trace, Media & Cross-Device Contract Alignment

Wave 1C aligns POS HTTP transports directly with the approved Wave 1A + Hardening + Wave 1B API contracts **without modifying any existing API endpoint, URL, request/response JSON schema, HTTP status code, or HMAC signature calculation**:

| Header / Contract | Direction | Exact Semantics (Revision 3) | Existing Auth / API Contract Impact |
|---|---|---|---|
| `X-Kallah-Trace-Id` | POS -> API & API -> POS | `^[A-Za-z0-9_.:-]{8,64}$`. For outbox commands, computed as an **immutable deterministic `operationTraceId` without `userId`**: `tr-pos-<sha256(jsonEncode(['kallah.trace.op.v1', env, tenantUid, branchUid, installationUid, recordUid]))[0:24]>` (31 chars). **Survives employee switch/handoff, restarts, retries, and ring-buffer eviction.** Local ring-buffer file isolation uses a separate `sessionStoreScopeHash` that **does** include `userId` (`jsonEncode(['kallah.trace.store.v1', env, tenantUid, branchUid, deviceUid, userId, installationUid])`). | **None.** `HttpBusinessReplica.installationProof` signs only `method`, `uri`, and `body` SHA-256. |
| `X-Request-Id` | API -> POS (response) | Flask server request correlation ID; stored alongside `trace_id` in local trace store. | Read-only capture. |
| `X-Kallah-Trace-Dropped` | API -> POS (response, optional) | Non-negative integer count of API-side dropped events; triggers `degraded_api` / `degraded_both` badge. | Read-only capture. |
| `X-Kallah-Trace-Degraded` | API -> POS (response, optional) | Comma-separated API telemetry degradation enum (`QUEUE_OVERFLOW`, `SINK_FAILURE`, `EVENT_TRUNCATED`, `ENQUEUE_ERROR`, `MISSING_EVENTS`); prevents marking degraded traces as verified complete. | Read-only capture. |
| `POST /api/v1/media/manifest` & `GET /api/v1/media/manifest` | POS <-> API <-> R2 | Verified in `app/modules/media_sync/service.py:upsert_manifest`: persists `tenants/{tenant_code}-{branch_code}/media/manifest.json` directly into **R2** via `client.put_object` — **NO MariaDB write occurs.** Therefore **CP4 = `NOT_APPLICABLE`**. `POST /media/manifest` records CP5 sub-stage **`r2_manifest_committed`** separately from `upload_accepted`; neither implies remote media object integrity (`r2_object_integrity_verified` remains `UNVERIFIED`). | **Zero API changes.** Exact semantics enforced in POS checkpoints. |
| `GET /api/v1/sync/v2/changes` (`v2_changes`) | API -> Peer POS | Verified in `app/modules/sync/service.py` / `v2_sync.py` (`eeae347` L4596–L4605): returns only `sequence`, `aggregate_kind`, `aggregate_uid`, `base_revision`, `revision`, `branch_uid`, `tenant_uid`, `aggregate` — **does NOT expose `origin_operation_uid`**. Existing API response contract is **preserved unchanged**. Peer POS records its pull `trace_id`, `request_id`, `change_seq`, and `(aggregate_kind, aggregate_uid, revision)` and marks CP1/CP2/CP4 explicitly **`UNVERIFIED`** (`SyncCheckpointStatus.unverified`). End-to-end join across origin & peer devices happens server-side in structured logs via `change_seq` + `(aggregate_kind, aggregate_uid, revision)`. | **Zero API payload changes.** Zero fabricated origin claims. |
| Recovered Outbox Records | POS SQLCipher (`syn_replica_commands`) | When `drainOutbox` picks up a pre-existing `PENDING` row whose original CP1 local business commit was not observed in the current local trace store (app restart, eviction, or employee handoff), it emits **`CP2 = verified (recovered_from_outbox)`** and keeps **`CP1 = UNVERIFIED (not_observed_locally)`** — never conflating outbox recovery with an observed local business transaction commit. | Purely local observability; zero schema or write-path change. |
| `X-Kallah-Env` & `X-Kallah-Regional-Names` | POS -> API (existing) | Strict `dev`/`tst`/`prd` routing (`AppEnvironment.sessionHeaders`) and `'1'` on `/api/v1/sync/v2/*`. | **Preserved untouched.** |

---

## 4. Actual Existing POS Sync Architecture Inventory (Measured at `3c6cc3e`)

This table documents the **actual current codebase** strictly separated from the proposed Wave 1C target architecture, including exact cross-class private symbol boundaries audited directly in Dart source (verified unchanged in line count and structure between `478b1aa` and `3c6cc3e`):

| Existing File | Lines | Primary Declarations & Verified Internal Couplings | External Callers (`lib` / `test`) | Current Endpoints / Responsibility |
|---|---:|---|---:|---|
| `lib/core/common/sync/business_transaction/business_transaction_engine.dart` | **5,262** | 16 top-level types. Verified Dart internal couplings:<br>• `HttpBusinessReplica` (L547, L556) references `BusinessTransactionEngine.maxChanges`<br>• `CustomerUpsertCommand` (L2152) calls `CustomerDomainAdapter._upsertParty`<br>• `InventoryBusinessCommand` (L3146) instantiates `_FinancialWriteCapture`<br>• `_FinancialWriteCapture` (L3262–L3338) reads `ModuleDomainAdapter._operationalTables`, `_relationshipTables`, `_uidColumn`<br>• `commitInTransaction` called directly from `data_import_service.dart` (5 sites) & `ControllingEngine.commitInTransaction` | `7` / `6` | **Monolith:** v2 HTTP transport (7 `/api/v1/sync/v2/*` endpoints), outbox commit/drain, peer pull/apply, snapshot recovery, record-check/report-issue, and all domain/financial adapters |
| `lib/core/common/sync/system_sync/system_sync_engine.dart` | **1,117** | `SystemNotice`, `SystemSyncEngine`, plus UI widgets `SystemSyncLoadingLine`, `SystemNoticeBar` (L937–L1117). Verified coupling: both `SystemSyncEngine` and `SystemNoticeBar` depend on `SystemNotice`. | `7` / `2` | `GET /api/v1/devices/system-sync`, `GET /api/v1/app-updates/latest`, R2 binary download + SHA-256 verify, notice bar UI |
| `lib/core/common/sync/sync_policy.dart` | **1,024** | `TableClass`, `TablePolicy`, `SyncPolicy`, `KallahCrypto`, `SignedEnvelopeVerifier`, `VerifiedWriteLease`, `WriteLeaseAuthority` (0 cross-class private refs) | `18` / `4` | Table classification, crypto primitives, signed envelope verification, offline write leases |
| `lib/core/common/controlling/controlling_engine.dart` | **843** | `SyncChannel`, `ControllingEngine` | **`47`** / `2` | Central multi-channel coordinator (`system`, `outbox`, `page`, `recovery`, `commands`, `health`, media cycle, `syncRecord`, `reportRecordSyncIssue`) |
| `lib/core/common/sync/infrastructure/infrastructure_engine.dart` | **327** | `InstallationProof`, `BackendTransport`, `BackendHttpError`, `ApiReadiness`, `InfrastructureEngine` | `7` / `3` | Bounded HTTPS JSON transport (auth bearer, `X-Kallah-Env`, 401 single-refresh retry), `/api/v1/sync[/v2]/capabilities` |
| `lib/core/common/image_process/media_sync_service.dart` | **528** | `MediaSyncSummary`, `MediaSyncService` (process-wide singleton `MediaSyncService.instance` with `attachSessionProvider` / `detachSessionProvider` lifecycle!) | `2` / `1` | `POST /api/v1/media/upload-url`, R2 PUT, `POST` & `GET /api/v1/media/manifest` (R2 `manifest.json`), `POST /api/v1/media/download-url`, R2 GET, `GET /api/v1/media/catalog/search` |
| `lib/core/common/voice_model/voice_model_store.dart` | **885** | 8 classes incl. `VoiceR2SyncSummary`, `VoiceModelStore` (`pullLatestFromR2` currently decodes JSON without SHA-256/byte-size verification!) | `2` / `1` | `POST /api/v1/voice-models/upload-url`, R2 PUT, `GET /api/v1/voice-models/latest`, R2 GET + local JSON model file commit |
| `lib/core/common/device_data_access/device_data_request_engine.dart` | **310** | `DeviceCommandChannel`, `HttpDeviceCommandChannel`, `DeviceDataRequestEngine` | `2` / `1` | `GET /api/v1/devices/commands`, `POST /api/v1/devices/commands/<uid>/result` via `BackendTransport` |
| `lib/features/administration/backup_sync_page.dart` | **963** | `BackupSyncPage`, `_BackupSyncPageState` | `1` / `1` | Encrypted local backups, safe restore preview, Business Sync Queue & Checkpoints, Retry Sync, Sync Conflict Review |
| `lib/core/database/app_database.dart` & `database_tables.dart` | 1,937 + 1,951 | `AppDatabase` (32-byte SQLCipher `PRAGMA key`, `transaction<T>` wrapper), `DatabaseTables` (`syn_replica_identity`, `syn_replica_checkpoints`, `syn_replica_commands`, `sys_policy_leases`) | App-wide | **READ-ONLY / UNTOUCHED IN WAVE 1C** |
| `lib/core/config/app_environment.dart` | 290 | `KallahDbEnv`, `AppEnvironment` | App-wide | **READ-ONLY / UNTOUCHED IN WAVE 1C** (DEV/TST/PRD strict routing & Windows/Android directory isolation) |

---

## 5. Owner Read-Only PowerShell Baseline & Sub-Step Gate Commands (Pending Execution)

> **Verification Status:** **PENDING OWNER EXECUTION** (Flutter SDK is not installed in this isolated workspace; pending Flutter checks are NEVER treated as passed. During Wave 1C execution, each sub-step `1C-1` through `1C-5` will STOP after generating its patch and evidence for owner `flutter analyze` + `flutter test` verification before advancing. Full live DEV and real-device verification occurs in Wave 1E.)

```powershell
# Baseline check on clean, read-only App_Kallah_POS @ Dev_v01 (3c6cc3e2291690dbd56b924bb9ae3af11800e44f)
git rev-parse HEAD
git status --short
flutter --version
flutter analyze
flutter test
```
