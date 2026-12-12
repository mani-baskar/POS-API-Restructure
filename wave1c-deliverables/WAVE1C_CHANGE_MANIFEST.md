# Wave 1C Change Manifest — POS Sync Engine Modularization & Six-Checkpoint In-App Sync Inspector (`App_Kallah_POS` — `Dev_v01@3c6cc3e`, Revision 3)

> **APPROVAL GATE:** This document is the **Revision 3 pre-execution Change Manifest**. **Zero** POS Wave 1C structural implementation files or POS patches have been created yet. POS structural implementation (`1C-1` through `1C-5`) will begin **only after** independent review (>95%) and explicit owner approval of Revision 3.
>
> **Strict Guarantees Preserved:**
> - **Refreshed POS Baseline:** `App_Kallah_POS` `Dev_v01@3c6cc3e2291690dbd56b924bb9ae3af11800e44f` (preserving `3c6cc3e` customer/supplier billing profile, contact, email, business address & printing fixes, `478b1aa` held-bill replay fix, `c3357a4` `syncRecord` guard/exception reasons, `0c7fad0` Send Error / `report-issue`, and `b7dfe1b` checkout line retention).
> - **Refreshed API Alignment Baseline:** `App_api.kallah.in` `Dev_v01@eeae347af887c2847e51582365cb403a6cac258e` verified with `wave1a_api_dev.patch` + `wave1a_hardening_ff5d692.patch` + separate `wave1c-deliverables/api_alignment_eeae347/wave1b_api_dev_aligned_eeae347.patch` (preserving `eeae347` customer/supplier billing profile sync fixes without modifying any prior wave deliverables).
> - **Zero Phase 2 UI Restructuring:** All feature pages (`sales`, `inventory`, `customers`, `purchases`, `returns`, `orders`, `cash`, `expenses`, `assets`, `employees`, `suppliers`, `dashboard`, `reports`, `print/*`, `module_foundation.dart`, `ui_kit.dart`) remain 100% untouched.
> - **Zero SQLCipher / Schema / Activation / Outbox / Environment / Dependency Changes:** `AppDatabase`, `DatabaseTables`, `MigrationManager`, `syn_replica_*`, `lib/activation/**`, `AppEnvironment`, `release_channel.dart`, and `pubspec.yaml` remain 100% untouched.
> - **Zero Private Symbol Leakage & Zero Circular Imports:** Verified Dart library privacy boundaries (`domain_adapters.dart` shared `part` library for `_FinancialWriteCapture` & `ModuleDomainAdapter._*`, `system_sync_models.dart` for `SystemNotice`, `replica_contracts.dart` for `replicaBatchSize` / `replicaMaxChanges`).
> - **Mandatory Per-Sub-Step Owner Flutter Gate:** Execution stops after **every** sub-step (`1C-1` through `1C-5`) for owner `flutter analyze` and `flutter test` verification before advancing.
> - **Strict Workspace Isolation:** Staged exclusively inside `POS-API-Restructure/wave1c-deliverables/`. Original repos, `wave0-deliverables/`, `wave1a-deliverables/`, `wave1b-deliverables/`, `Hosting_v01`, `Test_v01`, `Prd_v01`, `Publish`, DBs, R2 buckets, and shared `.env` remain untouched.

---

## 1. Summary of Revision 3 Final Corrections (Preserving All Accepted Revision 2 Architecture)

| # | Review Requirement | Exact Revision 3 Resolution |
|---:|---|---|
| 1 | Refresh POS Baseline | Updated to verified `Dev_v01` commit `3c6cc3e2291690dbd56b924bb9ae3af11800e44f` (`feat(dev): print customer and supplier billing details`). Verified `0` diffs inside `lib/core/common/sync/**`, `controlling_engine.dart`, `media_sync_service.dart`, `voice_model_store.dart`, `backup_sync_page.dart`, and `app.dart`; all `3c6cc3e` billing/profile/printing fixes remain 100% preserved untouched. |
| 2 | Refresh API Alignment + Separate Baseline Alignment Patch | Updated to `eeae347af887c2847e51582365cb403a6cac258e` (`fix(dev): sync customer and supplier billing profiles`). Generated separate alignment patch `wave1c-deliverables/api_alignment_eeae347/wave1b_api_dev_aligned_eeae347.patch` (SHA-256 `c15f831a...`) porting `eeae347`'s supplier profile fix into `business/suppliers_crm.py` without modifying `wave0`, `wave1a`, or `wave1b`. Verified full chain apply, reverse rollback, `169/169` route parity, and full isolated regression parity (**0 regressions** — exact evidence in `POS_BASELINE_AND_API_ALIGNMENT.md`). |
| 3 | Media Manifest Checkpoint Semantics | Corrected `POST /api/v1/media/manifest` (which writes `manifest.json` in R2, NOT MariaDB): records separate CP5 sub-stage **`r2_manifest_committed`**, sets **CP4 = `NOT_APPLICABLE`**, and never treats manifest persistence as a MariaDB commit or proof of remote media object integrity (`upload_accepted` remains distinct). |
| 4 | Cross-Device Correlation (`v2_changes` Contract Preserved) | Preserved `v2_changes` API response contract unchanged (does not expose `origin_operation_uid`). Peer POS correlates using pull `trace_id` + `request_id` + `change_seq` (`sequence`) + `(aggregate_kind, aggregate_uid, revision)` joined with API Wave 1A server logs; marks unavailable upstream origin checkpoints (CP1/CP2/CP4) explicitly as **`UNVERIFIED`** (`SyncCheckpointStatus.unverified`). |
| 5 | Deterministic Operation Trace ID Across Employee Handoff | Separated immutable **`operationTraceId`** (`jsonEncode(['kallah.trace.op.v1', env, tenantUid, branchUid, installationUid, recordUid])` — NO `userId`!) from **`sessionStoreScopeHash`** (`jsonEncode(['kallah.trace.store.v1', env, tenantUid, branchUid, deviceUid, userId, installationUid])` — INCLUDES `userId`!). Employee B resuming Employee A's pending outbox command preserves the exact same `trace_id` while keeping Employee A's local trace file strictly isolated! |
| 6 | Recovered Outbox vs. Observed Local Commit | Outbox recovery emits **CP2 = `verified (recovered_from_outbox)`** while keeping **CP1 (`local_save`) = `UNVERIFIED (not_observed_locally)`** — never retroactively fabricating an observed local business commit. |
| 7 | Preserve All Rev 2 Safeguards & Mandatory Flutter Gates | All Revision 2 safeguards (Dart `domain_adapters.dart` `part` library, `system_sync_models.dart`, `replica_contracts.dart` shared limits, post-commit transaction buffer, `MediaSyncService.instance` attach/detach + session guard, DEV-only Inspector, and mandatory per-sub-step owner Flutter gates) remain 100% preserved. |

---

## 2. Proposed Clean Target Folder Structure (`lib/core/common/sync/`)

```text
lib/core/common/sync/
├── sync_policy.dart                              (MODIFIED -> Thin barrel compatibility facade exporting policy/*)
├── policy/
│   ├── table_policy.dart                         (NEW — TableClass, TablePolicy, SyncPolicy)
│   ├── kallah_crypto.dart                        (NEW — KallahCrypto)
│   └── write_lease_authority.dart                (NEW — SignedEnvelopeVerifier, VerifiedWriteLease, WriteLeaseAuthority)
├── tracing/
│   ├── sync_trace_models.dart                    (NEW — 6 checkpoints, sub-stages incl. r2_manifest_committed/not_observed_locally/origin_device_not_visible, SyncCheckpointStatus incl. notApplicable & unverified, SyncOperationStatus vs. TelemetryHealthStatus, PendingCommitTrace)
│   ├── sync_trace_sanitizer.dart                 (NEW — Allowlist validator + credential/key/token/PIN/PII/presigned-URL redactor)
│   ├── sync_trace_store.dart                     (NEW — Non-blocking bounded async JSONL ring-buffer store isolated by canonical sessionStoreScopeHash incl. userId)
│   └── sync_trace_correlator.dart                (NEW — Immutable operationTraceId without userId + sessionStoreScopeHash with userId, post-commit flush, recovered-outbox CP1=UNVERIFIED/CP2=recovered_from_outbox, HTTP header attach/parse, matchesSession guard)
├── infrastructure/
│   └── infrastructure_engine.dart                (MODIFIED -> Optional SyncTraceCorrelator; attach X-Kallah-Trace-Id + capture X-Request-Id/Dropped/Degraded; zero auth/HMAC/env change)
├── system_sync/
│   ├── system_sync_models.dart                   (NEW — SystemNotice shared model breaking engine/widget dependency)
│   ├── system_sync_widgets.dart                  (NEW — SystemSyncLoadingLine & SystemNoticeBar importing system_sync_models.dart)
│   └── system_sync_engine.dart                   (MODIFIED -> Imports system_sync_models.dart, re-exports models+widgets via facade, adds CP3/CP5/CP6 non-blocking trace hooks)
├── business_transaction/
│   ├── business_transaction_engine.dart          (MODIFIED -> Thin barrel compatibility facade re-exporting all 16 public types)
│   ├── replica_contracts.dart                    (NEW — Shared constants replicaBatchSize=10, replicaMaxChanges=50 + BusinessReplica, ReplicaHold, AggregateApplier, SnapshotRecovery, VerifiedSnapshot, LocalBusinessCommand, CommandReceipt, ReplicaChange, ChangePage)
│   ├── http_business_replica.dart                (NEW — HttpBusinessReplica using replicaMaxChanges + CP3/CP4 hooks; zero dependency on transaction_orchestrator.dart)
│   ├── transaction_orchestrator.dart             (NEW — BusinessTransactionEngine preserving static const batch/maxChanges + post-commit CP1/CP2 & recovered-outbox CP1=UNVERIFIED + peer-pull CP1/CP2/CP4=UNVERIFIED + CP6 sqlite_committed + runTracedTransaction)
│   └── adapters/
│       ├── customer_adapter.dart                 (NEW — Standalone library: CustomerDomainAdapter + CustomerUpsertCommand, keeping _upsertParty library-private)
│       ├── settings_work_items_adapter.dart      (NEW — Standalone library: BranchSettingsDomainAdapter + WorkItemsDomainAdapter)
│       ├── domain_adapters.dart                  (NEW — Shared Dart library declaring `part 'inventory_adapter.dart';` and `part 'module_financial_adapter.dart';`)
│       ├── inventory_adapter.dart                (NEW — `part of 'domain_adapters.dart';` — InventoryDomainAdapter, InventoryBusinessCommand, _FinancialWriteCapture)
│       └── module_financial_adapter.dart         (NEW — `part of 'domain_adapters.dart';` — ModuleDomainAdapter with private _operationalTables/_relationshipTables/_uidColumn + 478b1aa verbatim)
└── inspector/
    ├── sync_inspector_controller.dart            (NEW — Read-only controller separating SyncOperationStatus from TelemetryHealthStatus + outbox summary + filter/search + sanitized copy)
    └── sync_inspector_view.dart                  (NEW — Read-only Six-Checkpoint In-App Sync Inspector UI, strictly DEV-gated by default, explicit NOT_APPLICABLE / UNVERIFIED / PARTIAL / DEGRADED badges)
```

---

## 3. Exact Wave 1C POS File Manifest (`22` Created + `10` Modified = `32` POS Files Total)

### 3.1 POS Files to Be Created (`22` Files: `19` Production + `3` Test)

| # | Path | Kind | Ownership / Responsibility |
|---:|---|---|---|
| 1 | `lib/core/common/sync/policy/table_policy.dart` | Production | `TableClass`, `TablePolicy`, `SyncPolicy` (`sync_policy.dart` L9–L549 verbatim) |
| 2 | `lib/core/common/sync/policy/kallah_crypto.dart` | Production | `KallahCrypto` (`sync_policy.dart` L550–L792 verbatim) |
| 3 | `lib/core/common/sync/policy/write_lease_authority.dart` | Production | `SignedEnvelopeVerifier`, `VerifiedWriteLease`, `WriteLeaseAuthority` (`sync_policy.dart` L793–L1024 verbatim) |
| 4 | `lib/core/common/sync/tracing/sync_trace_models.dart` | Production | 6 `SyncCheckpoint` values, sub-stages (incl. `r2_manifest_committed`, `not_observed_locally`, `origin_device_not_visible`, `origin_commit_server_side_only`), `SyncCheckpointStatus` (incl. `notApplicable`, `unverified`, `partial`), `SyncOperationStatus`, `TelemetryHealthStatus`, `TelemetryHealthSnapshot`, `SyncTraceEvent`, `SyncOperationTrace`, `PendingCommitTrace` |
| 5 | `lib/core/common/sync/tracing/sync_trace_sanitizer.dart` | Production | Strict field allowlist + credential/key/token/PIN/OTP/PII/presigned-URL redaction + route template normalization |
| 6 | `lib/core/common/sync/tracing/sync_trace_store.dart` | Production | Non-blocking bounded async JSONL ring-buffer store (`maxQueue=256`, `maxRecords=1000`, `maxFileBytes=2MB`, `maxEventBytes=2048`), canonical `sessionStoreScopeHash` (incl. `userId`) file isolation, failure-isolated sink with explicit degraded counters |
| 7 | `lib/core/common/sync/tracing/sync_trace_correlator.dart` | Production | Deterministic immutable `operationTraceId` (without `userId`, stable across employee handoff/eviction/restart/retry), `sessionStoreScopeHash` (with `userId`), post-commit `recordCommittedLocalWrites`, recovered-outbox `CP1=UNVERIFIED`/`CP2=recovered_from_outbox`, HTTP header builder/parser, `matchesSession(session)` guard |
| 8 | `lib/core/common/sync/system_sync/system_sync_models.dart` | Production | `SystemNotice` extracted verbatim (`system_sync_engine.dart` L26–L70) so engine and widgets share it without circular imports |
| 9 | `lib/core/common/sync/system_sync/system_sync_widgets.dart` | Production | `SystemSyncLoadingLine`, `SystemNoticeBar` (`system_sync_engine.dart` L937–L1117 verbatim) importing `system_sync_models.dart` |
| 10 | `lib/core/common/sync/business_transaction/replica_contracts.dart` | Production | Shared `replicaBatchSize = 10`, `replicaMaxChanges = 50` + `BusinessReplica`, `ReplicaHold`, `AggregateApplier`, `SnapshotRecovery`, `VerifiedSnapshot`, `LocalBusinessCommand`, `CommandReceipt`, `ReplicaChange`, `ChangePage` |
| 11 | `lib/core/common/sync/business_transaction/http_business_replica.dart` | Production | `HttpBusinessReplica` (all 7 `/api/v1/sync/v2/*` endpoints using `replicaMaxChanges` + CP3/CP4 hooks; zero import of `transaction_orchestrator.dart`) |
| 12 | `lib/core/common/sync/business_transaction/transaction_orchestrator.dart` | Production | `BusinessTransactionEngine` (preserving `static const batch/maxChanges`, post-commit CP1/CP2 via `postCommitBuffer`, recovered-outbox `CP1=UNVERIFIED` distinction, peer-pull `CP1/CP2/CP4=UNVERIFIED` + `CP6=sqlite_committed`, `runTracedTransaction`) |
| 13 | `lib/core/common/sync/business_transaction/adapters/customer_adapter.dart` | Production | Standalone library: `CustomerDomainAdapter` (private `_upsertParty`) + `CustomerUpsertCommand` |
| 14 | `lib/core/common/sync/business_transaction/adapters/settings_work_items_adapter.dart` | Production | Standalone library: `BranchSettingsDomainAdapter` + `WorkItemsDomainAdapter` |
| 15 | `lib/core/common/sync/business_transaction/adapters/domain_adapters.dart` | Production | Shared Dart library declaring `part 'inventory_adapter.dart';` and `part 'module_financial_adapter.dart';` so all `_` symbols remain strictly private |
| 16 | `lib/core/common/sync/business_transaction/adapters/inventory_adapter.dart` | Production | `part of 'domain_adapters.dart';` — `InventoryDomainAdapter`, `InventoryBusinessCommand`, `_FinancialWriteCapture` |
| 17 | `lib/core/common/sync/business_transaction/adapters/module_financial_adapter.dart` | Production | `part of 'domain_adapters.dart';` — `ModuleDomainAdapter` (keeping `_operationalTables`, `_relationshipTables`, `_uidColumn` private and preserving `478b1aa` verbatim) |
| 18 | `lib/core/common/sync/inspector/sync_inspector_controller.dart` | Production | Read-only inspector controller (correlator + outbox summary + separate `SyncOperationStatus` & `TelemetryHealthStatus` + filters + sanitized copy) |
| 19 | `lib/core/common/sync/inspector/sync_inspector_view.dart` | Production | Read-only Six-Checkpoint In-App Sync Inspector UI widget (DEV-only default, explicit `NOT_APPLICABLE` / `UNVERIFIED` / `PARTIAL` / `DEGRADED` badges) |
| 20 | `test/sync_trace_correlator_test.dart` | Test | Deterministic `operationTraceId` stability after eviction/restart/retry AND across Employee A -> Employee B handoff; separate `sessionStoreScopeHash` user/session file isolation; recovered outbox (`CP1=UNVERIFIED` vs `CP2=recovered_from_outbox`); sanitizer redaction; bounded queue overflow; sink failure isolation; non-blocking billing; `MediaSyncService.instance` attach/detach & stale-session guard; `VoiceModelStore` download integrity verification |
| 21 | `test/sync_facade_parity_test.dart` | Test | Barrel facade parity (`business_transaction_engine.dart`, `sync_policy.dart`, `system_sync_engine.dart`), `BusinessTransactionEngine.maxChanges` parity, normal & outer-transaction commit/rollback CP1/CP2 boundary tests, `478b1aa` held-bill replay regression, `c3357a4` guard-reason regression, media `POST /media/manifest` (`CP4=NOT_APPLICABLE`, `CP5=r2_manifest_committed` distinct from `upload_accepted`), peer `v2_changes` pull (`CP1/CP2/CP4=UNVERIFIED`, `CP6=sqlite_committed`), and CP6 `sqlite_committed` vs `local_file_committed` |
| 22 | `test/sync_inspector_widget_test.dart` | Test | Six-Checkpoint Sync Inspector rendering, `NOT_APPLICABLE` & `UNVERIFIED` & `PARTIAL` badges, separate offline-pending operation status vs. `COMPLETE` telemetry health, explicit `DEGRADED` banner, DEV-only gating on non-DEV env, filter/search, and zero-PII export |

### 3.2 POS Existing Files to Be Modified (`10` Files)

| # | Path | Exact Scope of Modification |
|---:|---|---|
| 1 | `lib/core/common/sync/sync_policy.dart` | Thin barrel compatibility facade (`export 'policy/table_policy.dart'; export 'policy/kallah_crypto.dart'; export 'policy/write_lease_authority.dart';`) preserving all 18 `lib/` and 4 `test/` callers unchanged. |
| 2 | `lib/core/common/sync/business_transaction/business_transaction_engine.dart` | Thin barrel compatibility facade re-exporting `replica_contracts.dart`, `http_business_replica.dart`, `transaction_orchestrator.dart`, `adapters/customer_adapter.dart`, `adapters/settings_work_items_adapter.dart`, and `adapters/domain_adapters.dart` preserving all 16 public types and all 7 `lib/` / 6 `test/` callers unchanged. |
| 3 | `lib/core/common/sync/system_sync/system_sync_engine.dart` | Imports `system_sync_models.dart`, re-exports `system_sync_models.dart` and `system_sync_widgets.dart`, adds optional `SyncTraceCorrelator? traceCorrelator`, attaches `X-Kallah-Trace-Id`, and emits CP3, CP5 (`presign_issued` -> `object_verified` SHA-256), and CP6 (`local_file_committed`). |
| 4 | `lib/core/common/sync/infrastructure/infrastructure_engine.dart` | Adds optional `SyncTraceCorrelator? traceCorrelator` to `BackendTransport` and `InfrastructureEngine`; attaches `X-Kallah-Trace-Id` and captures `X-Kallah-Trace-Id`, `X-Request-Id`, `X-Kallah-Trace-Dropped`, `X-Kallah-Trace-Degraded`; zero auth/HMAC/HTTPS/env change. |
| 5 | `lib/core/common/controlling/controlling_engine.dart` | Adds optional `SyncTraceCorrelator? traceCorrelator` getter, `runTracedTransaction` helper, pass-through to child engines, symmetric `attachTraceCorrelator` / `detachTraceCorrelator` calls on `MediaSyncService.instance`, and correlation around `syncRecord` (`c3357a4`) & `reportRecordSyncIssue`; zero breaking change to any of the 47 external callers. |
| 6 | `lib/core/common/image_process/media_sync_service.dart` | Adds `attachTraceCorrelator` / `detachTraceCorrelator` (matching `attachSessionProvider` / `detachSessionProvider` singleton lifecycle) + `matchesSession(session)` guard; attaches `X-Kallah-Trace-Id`; sets **CP4 = `NOT_APPLICABLE`** for both `POST` and `GET /media/manifest`; records CP5 `presign_issued` -> `upload_accepted` (R2 PUT 2xx) + separate `r2_manifest_committed` (`POST /media/manifest` R2 write, never proof of remote object integrity); records CP5 `object_verified` on verified R2 GET download and CP6 `local_file_committed`. |
| 7 | `lib/core/common/voice_model/voice_model_store.dart` | Adds optional `SyncTraceCorrelator? traceCorrelator` + `matchesSession(session)` guard; attaches `X-Kallah-Trace-Id`; verifies `pullLatestFromR2()` digest/byte-size when provided (`object_verified` vs. `download_parsed_unhashed`); emits CP5 `upload_accepted` (`partial`) on PUT and CP6 `local_file_committed` on local model JSON write. |
| 8 | `lib/core/common/device_data_access/device_data_request_engine.dart` | Adds optional `SyncTraceCorrelator? traceCorrelator` correlating `SyncChannel.commands` (`GET /devices/commands` CP3 + `POST .../result` CP3/CP4). |
| 9 | `lib/features/administration/backup_sync_page.dart` | Adds DEV-only read-only **"Sync Inspector"** entry opening `SyncInspectorView` inside `Backup & Sync` (hidden on TST/PRD unless an existing verified diagnostics permission authorizes it; preserves all existing Backup, Restore Preview, Queue & Checkpoints, Retry Sync, and Conflict Review sections untouched). |
| 10 | `lib/app.dart` | Instantiates `SyncTraceStore` (scoped by `sessionStoreScopeHash` incl. `userId`) + `SyncTraceCorrelator` (computing immutable `operationTraceId` without `userId`) on active session, passes to `ControllingEngine`, and flushes/disposes/detaches cleanly on session switch, logout, or environment change. |

### 3.3 POS Files Explicitly Untouched (Hard Safety Boundary)
- `lib/core/database/app_database.dart`, `lib/core/database/database_tables.dart`, `lib/core/common/migration_manager/migration_manager.dart` (ZERO SQLCipher/schema changes).
- `lib/core/config/app_environment.dart`, `lib/core/config/release_channel.dart`, `lib/activation/**` (ZERO DEV/TST/PRD routing or device activation changes).
- ALL `3c6cc3e` customer/supplier/billing/printing files (`lib/core/common/module_foundation/module_foundation.dart`, `lib/core/common/print/*`, `lib/features/{sales,inventory,customers,purchase,returns,orders,cash,expenses,assets,employees,suppliers,dashboard,reports}/**`, `lib/features/administration/data_import_service.dart`, `lib/ui_kit/ui_kit.dart`) — ZERO Phase 2 UI restructuring.
- `pubspec.yaml` and all 35 existing test files in `test/`.

### 3.4 Companion API Baseline Alignment Artifact (Already Verified Inside `wave1c-deliverables/`)
- `wave1c-deliverables/api_alignment_eeae347/wave1b_api_dev_aligned_eeae347.patch` (SHA-256: `c15f831afb32768d1be54a84dc1ddf5ca50a413a0b2cbbf55f397c931e89c767`) — Separate alignment patch keeping `wave0`, `wave1a`, and `wave1b` deliverables 100% untouched while aligning approved Wave 1B cleanly to `App_api.kallah.in@eeae347`.

---

## 4. Strictly Acyclic Dependency DAG (Zero Circular Imports)

```text
lib/app.dart   &   lib/features/administration/backup_sync_page.dart
     │                                    │
     ▼                                    ▼
controlling/controlling_engine.dart   sync/inspector/{sync_inspector_view -> sync_inspector_controller}.dart
     │
     ├──► system_sync/system_sync_engine.dart (facade re-exporting models + widgets)
     │        ├──► system_sync/system_sync_widgets.dart ──► system_sync/system_sync_models.dart (SystemNotice)
     │        └──► system_sync/system_sync_models.dart (SystemNotice)
     │
     ├──► image_process/media_sync_service.dart (singleton: attach/detach correlator + session match guard)
     ├──► voice_model/voice_model_store.dart
     ├──► device_data_access/device_data_request_engine.dart
     │
     ├──► business_transaction/business_transaction_engine.dart (thin barrel facade ONLY)
     │        ├──► business_transaction/transaction_orchestrator.dart
     │        │        ├──► business_transaction/replica_contracts.dart (replicaBatchSize, replicaMaxChanges, interfaces)
     │        │        ├──► business_transaction/adapters/customer_adapter.dart
     │        │        ├──► business_transaction/adapters/settings_work_items_adapter.dart
     │        │        └──► business_transaction/adapters/domain_adapters.dart
     │        │                 ├── part 'inventory_adapter.dart' (_FinancialWriteCapture stays library-private)
     │        │                 └── part 'module_financial_adapter.dart' (ModuleDomainAdapter._* stay library-private)
     │        │
     │        └──► business_transaction/http_business_replica.dart  (NO edge to transaction_orchestrator.dart!)
     │                 ├──► business_transaction/replica_contracts.dart (uses replicaMaxChanges directly)
     │                 ├──► business_transaction/adapters/{customer,settings_work_items,domain_adapters}.dart
     │                 └──► infrastructure/infrastructure_engine.dart
     │
     ▼
sync/sync_policy.dart (thin barrel facade -> policy/{table_policy,kallah_crypto,write_lease_authority}.dart)
sync/tracing/sync_trace_correlator.dart -> sync_trace_store.dart -> sync_trace_sanitizer.dart -> sync_trace_models.dart
     │
     ▼
lib/core/config/app_environment.dart  &  lib/core/database/{app_database,database_tables}.dart (READ-ONLY)
```

---

## 5. Incremental Rollout Plan & Mandatory Per-Sub-Step Owner Verification Gates (`3c6cc3e` Base)

> **MANDATORY STOP-AND-VERIFY RULE:** After **every** sub-step (`1C-1` through `1C-5`), implementation **STOPS immediately** after generating its checkpoint patch and static audit evidence. The next sub-step will **NOT** begin until the owner executes `flutter analyze` and the listed `flutter test` commands on an isolated local copy of `App_Kallah_POS@3c6cc3e` and confirms **0 errors / 0 regressions**. Pending Flutter checks are NEVER treated as passed.

| Sub-Step | Exact Scope & Checkpoint Patch | Automated Sandbox Gate (Before Stopping) | Mandatory Owner Flutter Gate (STOP & WAIT Before Next Sub-Step!) |
|---|---|---|---|
| **1C-1** | Extract `policy/{table_policy,kallah_crypto,write_lease_authority}.dart` + thin `sync_policy.dart` facade; extract `system_sync/{system_sync_models,system_sync_widgets}.dart` + facade re-exports in `system_sync_engine.dart`.<br>**Patch:** `checkpoints/wave1c_1_policy_and_system_sync.patch` | Static Dart import/cycle/privacy scan + `git apply --check` + `git apply --reverse --check` | `flutter analyze`<br>`flutter test test/sqlite_system_sync_test.dart test/media_sync_engine_test.dart test/administration_module_test.dart test/device_data_request_engine_test.dart test/widget_test.dart` |
| **1C-2** | Extract `business_transaction/{replica_contracts,http_business_replica,transaction_orchestrator}.dart` + `adapters/{customer_adapter,settings_work_items_adapter,domain_adapters,inventory_adapter,module_financial_adapter}.dart` (preserving `478b1aa` & `3c6cc3e` verbatim) + thin `business_transaction_engine.dart` facade.<br>**Patch:** `checkpoints/wave1c_2_business_transaction_modularization.patch` | Static Dart private-symbol & DAG scan (`0` public `_` leaks, `0` cycles) + `git apply --check` + `git apply --reverse --check` | `flutter analyze`<br>`flutter test test/sales_billing_test.dart test/purchase_module_test.dart test/print_engine_test.dart test/inventory_module_test.dart test/sqlite_system_sync_test.dart test/common_engines_test.dart test/administration_module_test.dart test/device_data_request_engine_test.dart` |
| **1C-3** | Implement `tracing/{sync_trace_models,sync_trace_sanitizer,sync_trace_store,sync_trace_correlator}.dart` + `test/sync_trace_correlator_test.dart` (immutable `operationTraceId` across employee handoff/eviction/restart/retry, separate user-scoped `sessionStoreScopeHash`, non-blocking ring buffer, honest degraded telemetry).<br>**Patch:** `checkpoints/wave1c_3_tracing_foundation.patch` | Static Dart scan + `git apply --check` + `git apply --reverse --check` | `flutter analyze`<br>`flutter test test/sync_trace_correlator_test.dart` |
| **1C-4** | Wire optional `SyncTraceCorrelator` into `infrastructure_engine`, `http_business_replica`, `transaction_orchestrator` (post-commit `postCommitBuffer` + `runTracedTransaction` + recovered-outbox `CP1=UNVERIFIED` + peer-pull `CP1/CP2/CP4=UNVERIFIED`), `system_sync_engine`, `media_sync_service` (`attachTraceCorrelator`/`detachTraceCorrelator` + `CP4=NOT_APPLICABLE` + `r2_manifest_committed` separate from `upload_accepted`), `voice_model_store` (download integrity verification), `device_data_request_engine`, `controlling_engine`, `app.dart` + add `test/sync_facade_parity_test.dart`.<br>**Patch:** `checkpoints/wave1c_4_engine_trace_wiring.patch` | Static Dart scan + `git apply --check` + `git apply --reverse --check` | `flutter analyze`<br>`flutter test test/sync_facade_parity_test.dart test/sync_trace_correlator_test.dart test/media_sync_engine_test.dart test/voice_model_engine_test.dart test/sqlite_system_sync_test.dart test/sales_billing_test.dart test/purchase_module_test.dart` |
| **1C-5** | Implement Six-Checkpoint In-App Sync Inspector (`inspector/{sync_inspector_controller,sync_inspector_view}.dart`), wire DEV-only read-only entry in `backup_sync_page.dart`, add `test/sync_inspector_widget_test.dart`, generate cumulative `wave1c_pos_dev.patch`.<br>**Patch:** `checkpoints/wave1c_5_sync_inspector.patch` + final `wave1c_pos_dev.patch` | Static Dart scan + full cumulative `git apply --check` + `git apply --reverse --check` (zero-diff rollback verified) | `flutter analyze`<br>`flutter test` (ALL **38** test files: `35` existing + `3` new — **0 failures, 0 regressions**) |

---

## 6. Test Matrix Summary (`3` New Test Files + `35` Existing Untouched Test Files)

| Test Suite | Required Verifications Covered |
|---|---|
| `test/sync_trace_correlator_test.dart` (NEW) | Immutable `operationTraceId` identical before eviction, after evicting >1,000 events, after restart, across retries, **AND when Employee B (`userId=102`) resumes Employee A's (`userId=101`) pending outbox command**; separate `sessionStoreScopeHash` local trace-file isolation per `(env, tenant, branch, device, userId, installation)`; recovered outbox emits `CP2=verified (recovered_from_outbox)` with `CP1=UNVERIFIED (not_observed_locally)`; sanitizer blocking Bearer tokens, SQLCipher keys, PINs, OTPs, phones, emails, and presigned R2 query signatures; bounded queue overflow (`maxQueue=256`); sink I/O failure isolation; `MediaSyncService.instance` `attachTraceCorrelator`/`detachTraceCorrelator` & stale-session mismatch rejection; `VoiceModelStore.pullLatestFromR2` SHA-256 verified (`object_verified`) vs. unhashed (`download_parsed_unhashed`) vs. corrupted digest rejection. |
| `test/sync_facade_parity_test.dart` (NEW) | All 16 types exported from `business_transaction_engine.dart`; `BusinessTransactionEngine.batch == 10` & `maxChanges == 50`; all 7 types from `sync_policy.dart`; `SystemNotice`, `SystemSyncEngine`, `SystemSyncLoadingLine`, `SystemNoticeBar` from `system_sync_engine.dart`; normal `commit()` post-commit CP1/CP2 emission vs. rollback (0 CP1/CP2 events); outer transaction (`runTracedTransaction` / `commitInTransaction`) multi-command commit vs. late-step rollback (0 CP1/CP2 events for ALL commands); `478b1aa` held-bill replay regression; `c3357a4` `syncRecord` guard-reason regression; media `POST /media/manifest` sets `CP4=NOT_APPLICABLE` + `CP5=r2_manifest_committed` (distinct from `upload_accepted`, never claiming remote object integrity); peer `v2_changes` pull marks `CP1/CP2/CP4=UNVERIFIED` and `CP6=sqlite_committed`; CP6 distinguishes `sqlite_committed` vs `local_file_committed`. |
| `test/sync_inspector_widget_test.dart` (NEW) | Renders all 6 checkpoints with explicit `NOT_APPLICABLE`, `UNVERIFIED`, and `PARTIAL` badges; offline outbox item displays `offlinePending` operation status alongside `COMPLETE` telemetry health; explicit `DEGRADED / INCOMPLETE` telemetry banner when local drops/sink failures OR API `X-Kallah-Trace-Degraded` occur; hidden/disabled on non-DEV (`tst`/`prd`) builds without verified diagnostics permission; filter/search; zero-PII export. |
| Existing `35` Test Files (`test/*.dart`) | Unmodified (including `3c6cc3e` tests in `print_engine_test.dart`, `purchase_module_test.dart`, `sales_billing_test.dart`); full `flutter test` must pass with **0 regressions** at Sub-Step `1C-5` gate. |

---

## 7. Non-Destructive Rollback Manifest

- **POS Per-Sub-Step Rollback:** `git apply --reverse wave1c-deliverables/checkpoints/wave1c_<N>_*.patch` cleanly reverts any individual sub-step.
- **POS Full Wave 1C Rollback:** `git apply --reverse wave1c-deliverables/wave1c_pos_dev.patch` cleanly removes all **22** created files and restores all **10** modified files to exact byte-for-byte `App_Kallah_POS` `Dev_v01@3c6cc3e2291690dbd56b924bb9ae3af11800e44f` state (zero SQLCipher/activation/outbox impact).
- **API `eeae347` Alignment Rollback:** `git apply --reverse wave1c-deliverables/api_alignment_eeae347/wave1b_api_dev_aligned_eeae347.patch` cleanly reverts the `eeae347` Wave 1B alignment to zero diff (verified on isolated `eeae347` checkout).

---

**Awaiting independent review (>95%) and explicit owner approval of this Revision 3 Wave 1C Change Manifest before starting Sub-Step `1C-1`.**
