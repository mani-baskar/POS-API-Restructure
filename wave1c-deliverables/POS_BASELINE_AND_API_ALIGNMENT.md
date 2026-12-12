# Wave 1C Baseline Alignment — POS `Dev_v01@478b1aa` & Approved API `Dev_v01@707f5a6` (Revision 2)

> **Strict Read-Only & Pre-Execution Governance Notice:**
> - Original repositories (`App_Kallah_POS` and `App_api.kallah.in`) were inspected strictly read-only. Zero commits, pushes, merges, or deployments have been made.
> - `wave0-deliverables/`, `wave1a-deliverables/`, and `wave1b-deliverables/` are 100% preserved untouched.
> - **Zero Wave 1C structural implementation code has been written yet.** Execution begins only after independent review (>95%) and explicit owner approval of `WAVE1C_CHANGE_MANIFEST.md` (Revision 2).

---

## 1. Verified POS `Dev_v01` Baseline (`App_Kallah_POS`)

| Field | Wave 0 Rev 2 | Wave 1B Preflight | **Wave 1C Baseline (Current Verified)** |
|---|---|---|---|
| Repository | `https://github.com/mani-baskar/App_Kallah_POS` | Same | Same |
| Branch | `Dev_v01` | `Dev_v01` | `Dev_v01` |
| Commit SHA | `657d031d185d3608e74cf4e13cfba7fe02b98a8c` | `c3357a4e7024aeb8fa27bbc1becc453cfaea284f` | **`478b1aaf15f9721fcd317c913f7e3fa8c35360bc`** |
| Commit Timestamp | `2026-12-12 07:30:42 +0530` | `2026-12-12 10:53:30 +0530` | **`2026-12-12 12:40:10 +0530`** |
| Commit Subject | `fix(dev): keep record sync results visible above details` | `fix(dev): surface exact syncRecord guard/exception reasons for Send Error` | **`fix(dev): allow sync to replay an already removed held bill line`** |
| Dart Source Files (`lib/**/*.dart`) | 150 | 150 | 150 |
| Dart Test Files (`test/**/*.dart`) | 35 | 35 | 35 |
| Third-Party Dependencies (`pubspec.yaml`) | Baseline | Baseline | **Unchanged (0 new packages needed for Wave 1C)** |

### Mandatory Latest POS Sync Fixes Preserved Verbatim in Wave 1C
1. **`478b1aaf` (`c3357a4..478b1aa`, +44 / -1 across 3 files):** Inside `ModuleDomainAdapter` (`business_transaction_engine.dart:5061`), keeps a matching deleted `pos_sale_lines` row intact when a released held bill replays a line that was already removed while held, while continuing to throw `StateError` on new deletions of active posted lines.
2. **`c3357a4e` (`0c7fad0..c3357a4`, +63 / -5 across 2 files):** `ControllingEngine.syncRecord` surfaces explicit unavailable guard reasons (`business_writes_disabled`, `replica_missing`, `epoch_mismatch`, `filter_mismatch`, `installation_mismatch`) and sanitized exception summaries in `lastRecordSyncIssue` for Send Error reporting.
3. **`0c7fad0d` & `a61e6c26`:** Distinct Record Sync status, bounded diff display, and Send Error button wired to `POST /api/v1/sync/v2/report-issue`.
4. **`b7dfe1b6`:** Retains unchanged held bill lines at checkout.

---

## 2. Approved Companion API Baseline (`App_api.kallah.in` `Dev_v01`)

| Layer | Reference / Artifact | Verification Status | SHA-256 |
|---|---|---|---|
| Base Commit | `707f5a6b6f4af5d285bcbf088345834862798657` (`Dev_v01`, `169` routes incl. `report-issue` + `v2_changes` branch-row lock) | Verified (`420` baseline tests) | — |
| Wave 1A Patch | `wave1a-deliverables/wave1a_api_dev.patch` | Approved (`95.8%`) & verified on `707f5a6` | `e4b0715badef8d4d2d5e414b0f9c9dd1c9989bccc05250d0f09d7097eb67df33` |
| Pre-1B Hardening Patch | `wave1b-deliverables/wave1a_hardening_ff5d692.patch` | Verified on `707f5a6` (`23/23` obs tests, `169/169` routes) | `e639c03d9c6458692d97204925a8ccb2d4ef67273ab8f5ae8638a2a7c0413215` |
| Wave 1B Patch | `wave1b-deliverables/wave1b_api_dev.patch` | **Approved (`98%`)** (`450` tests, `0` regressions, `169/169` routes, `143/143` facade parity) | `1ab9ffe4044f97b970fd2516f90ba2d26f59126478c1e36678a9ad0b0c4afd01` |

---

## 3. POS <-> API End-to-End Trace & Header Contract Alignment

Wave 1C aligns POS HTTP transports directly with the approved Wave 1A + Hardening API trace headers without changing any existing payload, URL, status code, or HMAC signature calculation:

| Header / Field | Direction | Format / Values | Existing Auth/HMAC Impact |
|---|---|---|---|
| `X-Kallah-Trace-Id` | POS -> API (request) & API -> POS (response) | `^[A-Za-z0-9_.:-]{8,64}$` — **Deterministic from first creation:** for outbox commands, `tr-pos-<sha256(canonicalScope + record_uid)[0:24]>` (31 chars, zero PII/secrets, identical across restarts, retries, and ring-buffer evictions) | **None.** `HttpBusinessReplica.installationProof` signs only `method`, `uri`, and `body` SHA-256 (`X-Kallah-Installation`, `X-Kallah-Timestamp`, `X-Kallah-Body-Sha256`). |
| `X-Request-Id` | API -> POS (response) | Flask server request correlation ID | Read-only capture on response; stored alongside `trace_id` in local trace store. |
| `X-Kallah-Trace-Dropped` | API -> POS (response, optional) | Non-negative integer string | Captured so Sync Inspector flags API-side dropped telemetry explicitly (`degraded_api` / `degraded_both`). |
| `X-Kallah-Trace-Degraded` | API -> POS (response, optional) | Comma-separated enum: `QUEUE_OVERFLOW`, `SINK_FAILURE`, `EVENT_TRUNCATED`, `ENQUEUE_ERROR`, `MISSING_EVENTS` | Captured so Sync Inspector NEVER represents degraded API telemetry as verified complete. |
| `X-Kallah-Env` | POS -> API (request, existing) | `dev` / `tst` / `prd` (from `AppEnvironment.sessionHeaders`) | **Preserved untouched.** Zero cross-environment fallback. |
| `X-Kallah-Regional-Names` | POS -> API (request, existing) | `'1'` on `/api/v1/sync/v2/*` | **Preserved untouched.** |

---

## 4. Actual Existing POS Sync Architecture Inventory (Measured at `478b1aa`)

This table documents the **actual current codebase** strictly separated from the proposed Wave 1C target architecture, including exact cross-class private symbol boundaries audited directly in Dart source:

| Existing File | Lines | Primary Declarations & Verified Internal Couplings | External Callers (`lib` / `test`) | Current Endpoints / Responsibility |
|---|---:|---|---:|---|
| `lib/core/common/sync/business_transaction/business_transaction_engine.dart` | **5,262** | 16 top-level types. Verified Dart internal couplings:<br>• `HttpBusinessReplica` (L547, L556) references `BusinessTransactionEngine.maxChanges`<br>• `CustomerUpsertCommand` (L2152) calls `CustomerDomainAdapter._upsertParty`<br>• `InventoryBusinessCommand` (L3146) instantiates `_FinancialWriteCapture`<br>• `_FinancialWriteCapture` (L3262–L3338) reads `ModuleDomainAdapter._operationalTables`, `_relationshipTables`, `_uidColumn`<br>• `commitInTransaction` called directly from `data_import_service.dart` (5 sites) & `ControllingEngine.commitInTransaction` | `7` / `6` | **Monolith:** v2 HTTP transport (7 `/api/v1/sync/v2/*` endpoints), outbox commit/drain, peer pull/apply, snapshot recovery, record-check/report-issue, and all domain/financial adapters |
| `lib/core/common/sync/system_sync/system_sync_engine.dart` | **1,117** | `SystemNotice`, `SystemSyncEngine`, plus UI widgets `SystemSyncLoadingLine`, `SystemNoticeBar` (L937–L1117). Verified coupling: both `SystemSyncEngine` and `SystemNoticeBar` depend on `SystemNotice`. | `7` / `2` | `GET /api/v1/devices/system-sync`, `GET /api/v1/app-updates/latest`, R2 binary download + SHA-256 verify, notice bar UI |
| `lib/core/common/sync/sync_policy.dart` | **1,024** | `TableClass`, `TablePolicy`, `SyncPolicy`, `KallahCrypto`, `SignedEnvelopeVerifier`, `VerifiedWriteLease`, `WriteLeaseAuthority` (0 cross-class private refs) | `18` / `4` | Table classification, crypto primitives, signed envelope verification, offline write leases |
| `lib/core/common/controlling/controlling_engine.dart` | **843** | `SyncChannel`, `ControllingEngine` | **`47`** / `2` | Central multi-channel coordinator (`system`, `outbox`, `page`, `recovery`, `commands`, `health`, media cycle, `syncRecord`, `reportRecordSyncIssue`) |
| `lib/core/common/sync/infrastructure/infrastructure_engine.dart` | **327** | `InstallationProof`, `BackendTransport`, `BackendHttpError`, `ApiReadiness`, `InfrastructureEngine` | `7` / `3` | Bounded HTTPS JSON transport (auth bearer, `X-Kallah-Env`, 401 single-refresh retry), `/api/v1/sync[/v2]/capabilities` |
| `lib/core/common/image_process/media_sync_service.dart` | **528** | `MediaSyncSummary`, `MediaSyncService` (process-wide singleton `MediaSyncService.instance` with `attachSessionProvider` / `detachSessionProvider` lifecycle!) | `2` / `1` | `POST /api/v1/media/upload-url`, R2 PUT, `POST` & `GET /api/v1/media/manifest`, `POST /api/v1/media/download-url`, R2 GET, `GET /api/v1/media/catalog/search` |
| `lib/core/common/voice_model/voice_model_store.dart` | **885** | 8 classes incl. `VoiceR2SyncSummary`, `VoiceModelStore` (`pullLatestFromR2` currently decodes JSON without SHA-256/byte-size verification!) | `2` / `1` | `POST /api/v1/voice-models/upload-url`, R2 PUT, `GET /api/v1/voice-models/latest`, R2 GET + local JSON model file commit |
| `lib/core/common/device_data_access/device_data_request_engine.dart` | **310** | `DeviceCommandChannel`, `HttpDeviceCommandChannel`, `DeviceDataRequestEngine` | `2` / `1` | `GET /api/v1/devices/commands`, `POST /api/v1/devices/commands/<uid>/result` via `BackendTransport` |
| `lib/features/administration/backup_sync_page.dart` | **963** | `BackupSyncPage`, `_BackupSyncPageState` | `1` / `1` | Encrypted local backups, safe restore preview, Business Sync Queue & Checkpoints, Retry Sync, Sync Conflict Review |
| `lib/core/database/app_database.dart` & `database_tables.dart` | 1,937 + 1,951 | `AppDatabase` (32-byte SQLCipher `PRAGMA key`, `transaction<T>` wrapper), `DatabaseTables` (`syn_replica_identity`, `syn_replica_checkpoints`, `syn_replica_commands`, `sys_policy_leases`) | App-wide | **READ-ONLY / UNTOUCHED IN WAVE 1C** |
| `lib/core/config/app_environment.dart` | 290 | `KallahDbEnv`, `AppEnvironment` | App-wide | **READ-ONLY / UNTOUCHED IN WAVE 1C** (DEV/TST/PRD strict routing & Windows/Android directory isolation) |

---

## 5. Owner Read-Only PowerShell Baseline & Sub-Step Gate Commands (Pending Execution)

> **Verification Status:** **PENDING OWNER EXECUTION** (Flutter SDK is not installed in this isolated workspace; pending Flutter checks are NEVER treated as passed. During Wave 1C execution, each sub-step `1C-1` through `1C-5` will STOP after generating its patch and evidence for owner `flutter analyze` + `flutter test` verification before advancing. Full live DEV and real-device verification occurs in Wave 1E.)

```powershell
# Baseline check on clean, read-only App_Kallah_POS @ Dev_v01 (478b1aaf15f9721fcd317c913f7e3fa8c35360bc)
git rev-parse HEAD
git status --short
flutter --version
flutter analyze
flutter test
```
