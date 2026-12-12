# Wave 1C Change Manifest — POS Sync Engine Modularization & Six-Checkpoint In-App Sync Inspector (`App_Kallah_POS` — `Dev_v01@478b1aa`, Revision 2)

> **APPROVAL GATE:** This document is a **pre-execution Change Manifest (Revision 2)** addressing all 10 mandatory architectural and correctness findings from independent review. **Zero** Wave 1C structural implementation files or patches have been created yet. Structural execution begins **only after** independent review (>95%) and explicit owner approval of Revision 2.
>
> **Strict Guarantees Preserved:**
> - **Exact POS Baseline:** `App_Kallah_POS` `Dev_v01@478b1aaf15f9721fcd317c913f7e3fa8c35360bc` (preserving `478b1aa` held-bill replay fix, `c3357a4` `syncRecord` guard/exception reasons, `0c7fad0` Send Error / `report-issue`, and `b7dfe1b` checkout line retention).
> - **Companion API Baseline:** `App_api.kallah.in` `Dev_v01@707f5a6b6f4af5d285bcbf088345834862798657` + approved `wave1a_api_dev.patch` + `wave1a_hardening_ff5d692.patch` + approved `wave1b_api_dev.patch` (`98%`).
> - **Zero Phase 2 UI Restructuring:** All feature pages (`sales`, `inventory`, `customers`, `purchases`, `returns`, `orders`, `cash`, `expenses`, `assets`, `employees`, `suppliers`, `dashboard`, `reports`, `ui_kit.dart`) remain 100% untouched.
> - **Zero SQLCipher / Schema / Activation / Outbox / Environment / Dependency Changes:** `AppDatabase`, `DatabaseTables`, `MigrationManager`, `syn_replica_*`, `lib/activation/**`, `AppEnvironment`, `release_channel.dart`, and `pubspec.yaml` remain 100% untouched.
> - **Zero Private Symbol Leakage & Zero Circular Imports:** Verified Dart library privacy boundaries (`domain_adapters.dart` shared `part` library for `_FinancialWriteCapture` & `ModuleDomainAdapter._*`, `system_sync_models.dart` for `SystemNotice`, `replica_contracts.dart` for `replicaBatchSize` / `replicaMaxChanges`).
> - **Mandatory Per-Sub-Step Owner Flutter Gate:** Execution stops after **every** sub-step (`1C-1` through `1C-5`) for owner `flutter analyze` and `flutter test` verification before advancing to the next sub-step.
> - **Strict Workspace Isolation:** Staged exclusively inside `POS-API-Restructure/wave1c-deliverables/`. Original repos, `wave0-deliverables/`, `wave1a-deliverables/`, `wave1b-deliverables/`, `Hosting_v01`, `Test_v01`, `Prd_v01`, `Publish`, DBs, R2 buckets, and shared `.env` remain untouched.

---

## 1. Summary of Revision 2 Architectural Corrections

| # | Review Finding | Exact Revision 2 Resolution |
|---:|---|---|
| 1 | Dart Private Symbol Boundary (`_FinancialWriteCapture` + `ModuleDomainAdapter._*`) | Introduced shared Dart library `business_transaction/adapters/domain_adapters.dart` owning `part 'inventory_adapter.dart';` (containing `InventoryDomainAdapter`, `InventoryBusinessCommand`, `_FinancialWriteCapture`) and `part 'module_financial_adapter.dart';` (containing `ModuleDomainAdapter` with `_operationalTables`, `_relationshipTables`, `_uidColumn`, and `478b1aa`). **Zero** private symbols exposed publicly. |
| 2 | `SystemNotice` Circular Dependency | Extracted `SystemNotice` into `system_sync/system_sync_models.dart`. Both `system_sync_engine.dart` and `system_sync_widgets.dart` depend strictly downward on `system_sync_models.dart` (zero cycles; both re-exported by `system_sync_engine.dart` facade). |
| 3 | `HttpBusinessReplica` -> `BusinessTransactionEngine.maxChanges` Dependency | Moved `replicaBatchSize = 10` and `replicaMaxChanges = 50` into `business_transaction/replica_contracts.dart`. `HttpBusinessReplica` uses `replicaMaxChanges` directly (zero import of `transaction_orchestrator.dart`); `BusinessTransactionEngine` preserves `static const batch = replicaBatchSize;` and `static const maxChanges = replicaMaxChanges;` via compatibility facade. |
| 4 | Trace ID Stability Across Eviction/Restart/Retry | Made operation trace IDs deterministic from **first creation**: `tr-pos-<sha256(jsonEncode(['kallah.trace.op.v1', scopeHash24, recordUid]))[0:24]>`. Identical before eviction, after ring-buffer eviction, after restart, and across all retries. |
| 5 | Checkpoint Accuracy (CP4/CP5/CP6 + `NOT_APPLICABLE` + Status Separation) | Distinguished `POST /media/manifest` (CP4) vs. `GET /media/manifest` (`CP4=NOT_APPLICABLE`); distinguished CP5 `presign_issued` vs. `upload_accepted` (HTTP PUT 2xx) vs. `object_verified` (integrity/remote verified); added `VoiceModelStore.pullLatestFromR2` digest/schema verification (`object_verified` vs. `download_parsed_unhashed`); distinguished CP6 `sqlite_committed` vs. `local_file_committed`; added `NOT_APPLICABLE` state; strictly separated `SyncOperationStatus` (`offlinePending`) from `TelemetryHealthStatus` (`complete`). |
| 6 | Transaction Boundaries (`commitInTransaction` in Outer Transactions) | `commitInTransaction` NEVER emits CP1/CP2 inside an open `Transaction`. Buffers `PendingCommitTrace` records and flushes CP1/CP2 ONLY after the owning `database.transaction(...)` resolves cleanly (`commit`, `enqueueLegacyInventory`, or `runTracedTransaction`). Rollbacks discard all buffered traces -> 0 false commit checkpoints. |
| 7 | `MediaSyncService.instance` Singleton Lifecycle | Added symmetric `attachTraceCorrelator` / `detachTraceCorrelator` (identity-checked, synced with `detachSessionProvider`) plus per-event `correlator.matchesSession(session)` guard preventing stale correlator reuse across env/account/user changes. |
| 8 | Security & Scope Isolation | Scope key uses unambiguous `jsonEncode(['kallah.trace.scope.v1', env, tenantUid, branchUid, deviceUid, userId, installationUid])` hashed to `scopeHash24`. Strict sanitization allowlist. Sync Inspector strictly DEV-only (`KallahDbEnv.dev`) unless an existing verified diagnostics permission authorizes access. |
| 9 | Mandatory Per-Sub-Step Owner Flutter Test Gates | Each sub-step (`1C-1`..`1C-5`) generates its checkpoint patch + static evidence and **STOPS** for owner `flutter analyze` + `flutter test` verification before proceeding. Pending Flutter tests are never treated as passed. |
| 10 | Updated File Counts, DAG, Rollback & Test Matrix | All 3 documents synchronized to exact counts: **`22` Created (`19` production + `3` test) + `10` Modified = `32` files total**. |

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
│   ├── sync_trace_models.dart                    (NEW — 6 checkpoints, sub-stages, NOT_APPLICABLE, SyncOperationStatus vs. TelemetryHealthStatus, PendingCommitTrace)
│   ├── sync_trace_sanitizer.dart                 (NEW — Allowlist validator + credential/key/token/PIN/PII/presigned-URL redactor)
│   ├── sync_trace_store.dart                     (NEW — Non-blocking bounded async JSONL ring-buffer store scoped by canonical JSON hash of env+tenant+branch+device+user+installation)
│   └── sync_trace_correlator.dart                (NEW — Deterministic trace_id from first creation, post-commit flush, HTTP header attach/parse, session match guard)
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
│   ├── transaction_orchestrator.dart             (NEW — BusinessTransactionEngine preserving static const batch/maxChanges + post-commit CP1/CP2 & CP4/CP6 hooks + runTracedTransaction)
│   └── adapters/
│       ├── customer_adapter.dart                 (NEW — Standalone library: CustomerDomainAdapter + CustomerUpsertCommand, keeping _upsertParty library-private)
│       ├── settings_work_items_adapter.dart      (NEW — Standalone library: BranchSettingsDomainAdapter + WorkItemsDomainAdapter)
│       ├── domain_adapters.dart                  (NEW — Shared Dart library declaring `part 'inventory_adapter.dart';` and `part 'module_financial_adapter.dart';`)
│       ├── inventory_adapter.dart                (NEW — `part of 'domain_adapters.dart';` — InventoryDomainAdapter, InventoryBusinessCommand, _FinancialWriteCapture)
│       └── module_financial_adapter.dart         (NEW — `part of 'domain_adapters.dart';` — ModuleDomainAdapter with private _operationalTables/_relationshipTables/_uidColumn + 478b1aa verbatim)
└── inspector/
    ├── sync_inspector_controller.dart            (NEW — Read-only controller separating SyncOperationStatus from TelemetryHealthStatus + outbox summary + filter/search + sanitized copy)
    └── sync_inspector_view.dart                  (NEW — Read-only Six-Checkpoint In-App Sync Inspector UI, strictly DEV-gated by default)
```

---

## 3. Exact Wave 1C File Manifest (`22` Created + `10` Modified = `32` Files Total)

### 3.1 Files to Be Created (`22` Files: `19` Production + `3` Test)

| # | Path | Kind | Ownership / Responsibility |
|---:|---|---|---|
| 1 | `lib/core/common/sync/policy/table_policy.dart` | Production | `TableClass`, `TablePolicy`, `SyncPolicy` (`sync_policy.dart` L9–L549 verbatim) |
| 2 | `lib/core/common/sync/policy/kallah_crypto.dart` | Production | `KallahCrypto` (`sync_policy.dart` L550–L792 verbatim) |
| 3 | `lib/core/common/sync/policy/write_lease_authority.dart` | Production | `SignedEnvelopeVerifier`, `VerifiedWriteLease`, `WriteLeaseAuthority` (`sync_policy.dart` L793–L1024 verbatim) |
| 4 | `lib/core/common/sync/tracing/sync_trace_models.dart` | Production | 6 `SyncCheckpoint` values, sub-stages, `SyncCheckpointStatus` (incl. `notApplicable` & `partial`), `SyncOperationStatus`, `TelemetryHealthStatus`, `TelemetryHealthSnapshot`, `SyncTraceEvent`, `SyncOperationTrace`, `PendingCommitTrace` |
| 5 | `lib/core/common/sync/tracing/sync_trace_sanitizer.dart` | Production | Strict field allowlist + credential/key/token/PIN/OTP/PII/presigned-URL redaction + route template normalization |
| 6 | `lib/core/common/sync/tracing/sync_trace_store.dart` | Production | Non-blocking bounded async JSONL ring-buffer store (`maxQueue=256`, `maxRecords=1000`, `maxFileBytes=2MB`, `maxEventBytes=2048`), canonical user+session-scoped file path, failure-isolated sink with explicit degraded counters |
| 7 | `lib/core/common/sync/tracing/sync_trace_correlator.dart` | Production | Deterministic `trace_id` from first creation (`tr-pos-<sha256[0:24]>`), post-commit `recordCommittedLocalWrites`, HTTP header builder/parser, `matchesSession(session)` guard |
| 8 | `lib/core/common/sync/system_sync/system_sync_models.dart` | Production | `SystemNotice` extracted verbatim (`system_sync_engine.dart` L26–L70) so engine and widgets share it without circular imports |
| 9 | `lib/core/common/sync/system_sync/system_sync_widgets.dart` | Production | `SystemSyncLoadingLine`, `SystemNoticeBar` (`system_sync_engine.dart` L937–L1117 verbatim) importing `system_sync_models.dart` |
| 10 | `lib/core/common/sync/business_transaction/replica_contracts.dart` | Production | Shared `replicaBatchSize = 10`, `replicaMaxChanges = 50` + `BusinessReplica`, `ReplicaHold`, `AggregateApplier`, `SnapshotRecovery`, `VerifiedSnapshot`, `LocalBusinessCommand`, `CommandReceipt`, `ReplicaChange`, `ChangePage` |
| 11 | `lib/core/common/sync/business_transaction/http_business_replica.dart` | Production | `HttpBusinessReplica` (all 7 `/api/v1/sync/v2/*` endpoints using `replicaMaxChanges` + CP3/CP4 trace hooks; zero import of `transaction_orchestrator.dart`) |
| 12 | `lib/core/common/sync/business_transaction/transaction_orchestrator.dart` | Production | `BusinessTransactionEngine` (preserving `static const batch/maxChanges`, post-commit CP1/CP2 via `postCommitBuffer`, `runTracedTransaction`, CP4/CP6 `sqlite_committed` hooks) |
| 13 | `lib/core/common/sync/business_transaction/adapters/customer_adapter.dart` | Production | Standalone library: `CustomerDomainAdapter` (private `_upsertParty`) + `CustomerUpsertCommand` |
| 14 | `lib/core/common/sync/business_transaction/adapters/settings_work_items_adapter.dart` | Production | Standalone library: `BranchSettingsDomainAdapter` + `WorkItemsDomainAdapter` |
| 15 | `lib/core/common/sync/business_transaction/adapters/domain_adapters.dart` | Production | Shared Dart library declaring `part 'inventory_adapter.dart';` and `part 'module_financial_adapter.dart';` so all `_` symbols remain strictly private |
| 16 | `lib/core/common/sync/business_transaction/adapters/inventory_adapter.dart` | Production | `part of 'domain_adapters.dart';` — `InventoryDomainAdapter`, `InventoryBusinessCommand`, `_FinancialWriteCapture` |
| 17 | `lib/core/common/sync/business_transaction/adapters/module_financial_adapter.dart` | Production | `part of 'domain_adapters.dart';` — `ModuleDomainAdapter` (keeping `_operationalTables`, `_relationshipTables`, `_uidColumn` private and preserving `478b1aa` verbatim) |
| 18 | `lib/core/common/sync/inspector/sync_inspector_controller.dart` | Production | Read-only inspector controller (correlator + outbox summary + separate `SyncOperationStatus` & `TelemetryHealthStatus` + filters + sanitized copy) |
| 19 | `lib/core/common/sync/inspector/sync_inspector_view.dart` | Production | Read-only Six-Checkpoint In-App Sync Inspector UI widget (DEV-only default, explicit `NOT_APPLICABLE` / `PARTIAL` / `DEGRADED` states) |
| 20 | `test/sync_trace_correlator_test.dart` | Test | Deterministic trace ID stability after eviction/restart/retry, canonical user/session scope isolation, sanitizer redaction, bounded queue overflow, sink failure isolation, non-blocking billing, `MediaSyncService.instance` attach/detach & stale-session guard, `VoiceModelStore` download integrity verification |
| 21 | `test/sync_facade_parity_test.dart` | Test | Barrel facade parity (`business_transaction_engine.dart`, `sync_policy.dart`, `system_sync_engine.dart`), `BusinessTransactionEngine.maxChanges` parity, normal & outer-transaction commit/rollback CP1/CP2 boundary tests, `478b1aa` held-bill replay regression, `c3357a4` guard-reason regression, and 6-domain checkpoint accuracy (`POST` vs `GET` manifest, R2 `upload_accepted` vs `object_verified`, CP6 `sqlite_committed` vs `local_file_committed`) |
| 22 | `test/sync_inspector_widget_test.dart` | Test | Six-Checkpoint Sync Inspector rendering, `NOT_APPLICABLE` badges, separate offline-pending operation status vs. `COMPLETE` telemetry health, explicit `DEGRADED` banner, DEV-only gating on non-DEV env, filter/search, and zero-PII export |

### 3.2 Existing Files to Be Modified (`10` Files)

| # | Path | Exact Scope of Modification |
|---:|---|---|
| 1 | `lib/core/common/sync/sync_policy.dart` | Thin barrel compatibility facade (`export 'policy/table_policy.dart'; export 'policy/kallah_crypto.dart'; export 'policy/write_lease_authority.dart';`) preserving all 18 `lib/` and 4 `test/` callers unchanged. |
| 2 | `lib/core/common/sync/business_transaction/business_transaction_engine.dart` | Thin barrel compatibility facade re-exporting `replica_contracts.dart`, `http_business_replica.dart`, `transaction_orchestrator.dart`, `adapters/customer_adapter.dart`, `adapters/settings_work_items_adapter.dart`, and `adapters/domain_adapters.dart` preserving all 16 public types and all 7 `lib/` / 6 `test/` callers unchanged. |
| 3 | `lib/core/common/sync/system_sync/system_sync_engine.dart` | Imports `system_sync_models.dart`, re-exports `system_sync_models.dart` and `system_sync_widgets.dart`, adds optional `SyncTraceCorrelator? traceCorrelator`, attaches `X-Kallah-Trace-Id`, and emits CP3, CP5 (`presign_issued` -> `object_verified` SHA-256), and CP6 (`local_file_committed`). |
| 4 | `lib/core/common/sync/infrastructure/infrastructure_engine.dart` | Adds optional `SyncTraceCorrelator? traceCorrelator` to `BackendTransport` and `InfrastructureEngine`; attaches `X-Kallah-Trace-Id` and captures `X-Kallah-Trace-Id`, `X-Request-Id`, `X-Kallah-Trace-Dropped`, `X-Kallah-Trace-Degraded`; zero auth/HMAC/HTTPS/env change. |
| 5 | `lib/core/common/controlling/controlling_engine.dart` | Adds optional `SyncTraceCorrelator? traceCorrelator` getter, `runTracedTransaction` helper, pass-through to child engines, symmetric `attachTraceCorrelator` / `detachTraceCorrelator` calls on `MediaSyncService.instance`, and correlation around `syncRecord` (`c3357a4`) & `reportRecordSyncIssue`; zero breaking change to any of the 47 external callers. |
| 6 | `lib/core/common/image_process/media_sync_service.dart` | Adds `attachTraceCorrelator` / `detachTraceCorrelator` (matching `attachSessionProvider` / `detachSessionProvider` singleton lifecycle) + `matchesSession(session)` guard; attaches `X-Kallah-Trace-Id`; emits CP3, CP4 (`POST /media/manifest` only; `GET` is `NOT_APPLICABLE`), CP5 (`presign_issued` -> `upload_accepted` -> `object_verified` post-manifest / verified download), CP6 (`local_file_committed`). |
| 7 | `lib/core/common/voice_model/voice_model_store.dart` | Adds optional `SyncTraceCorrelator? traceCorrelator` + `matchesSession(session)` guard; attaches `X-Kallah-Trace-Id`; verifies `pullLatestFromR2()` digest/byte-size when provided by server metadata (emitting `object_verified` vs. `download_parsed_unhashed`); emits CP5 `upload_accepted` (partial) on PUT and CP6 `local_file_committed` on local model JSON write. |
| 8 | `lib/core/common/device_data_access/device_data_request_engine.dart` | Adds optional `SyncTraceCorrelator? traceCorrelator` correlating `SyncChannel.commands` (`GET /devices/commands` CP3 + `POST .../result` CP3/CP4). |
| 9 | `lib/features/administration/backup_sync_page.dart` | Adds DEV-only read-only **"Sync Inspector"** entry opening `SyncInspectorView` inside `Backup & Sync` (hidden on TST/PRD unless an existing verified diagnostics permission authorizes it; preserves all existing Backup, Restore Preview, Queue & Checkpoints, Retry Sync, and Conflict Review sections untouched). |
| 10 | `lib/app.dart` | Instantiates canonical user/session/env-scoped `SyncTraceStore` + `SyncTraceCorrelator` on active session, passes to `ControllingEngine`, and flushes/disposes/detaches cleanly on session switch, logout, or environment change. |

### 3.3 Files Explicitly Untouched (Hard Safety Boundary)
- `lib/core/database/app_database.dart`, `lib/core/database/database_tables.dart`, `lib/core/common/migration_manager/migration_manager.dart` (ZERO SQLCipher/schema changes).
- `lib/core/config/app_environment.dart`, `lib/core/config/release_channel.dart`, `lib/activation/**` (ZERO DEV/TST/PRD routing or device activation changes).
- ALL feature business & UI modules (`lib/features/{sales,inventory,customers,purchases,returns,orders,cash,expenses,assets,employees,suppliers,dashboard,reports}/**`, `lib/features/administration/data_import_service.dart`, `lib/ui_kit/ui_kit.dart`) — ZERO Phase 2 UI restructuring.
- `pubspec.yaml` and all 35 existing test files in `test/`.

---

## 4. Corrected Strictly Acyclic Dependency DAG (Zero Circular Imports)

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

- **Verified Zero Cycles:**
  - `system_sync_engine.dart` -> `system_sync_widgets.dart` -> `system_sync_models.dart` (strictly downward, zero back-edge).
  - `http_business_replica.dart` -> `replica_contracts.dart` + `adapters/*` + `infrastructure_engine.dart` (ZERO import of `transaction_orchestrator.dart`!).
  - `transaction_orchestrator.dart` -> `replica_contracts.dart` + `adapters/*` + `tracing/*` (ZERO import of `business_transaction_engine.dart`!).
  - `adapters/*` -> `replica_contracts.dart` + `policy/*` + `database/*` (ZERO import of `http_business_replica.dart`, `transaction_orchestrator.dart`, or `business_transaction_engine.dart`!).

---

## 5. Incremental Rollout Plan & Mandatory Per-Sub-Step Owner Verification Gates

> **MANDATORY STOP-AND-VERIFY RULE:** Because Flutter/Dart SDK is not installed in the sandbox, after **every** sub-step (`1C-1` through `1C-5`), implementation **STOPS immediately** after generating the exact sub-step checkpoint patch and static audit evidence. The next sub-step will **NOT** begin until the owner runs `flutter analyze` and the listed `flutter test` commands on an isolated local copy of `App_Kallah_POS@478b1aa` and confirms **0 errors / 0 regressions**. Pending Flutter checks are NEVER treated as passed.

| Sub-Step | Exact Scope & Checkpoint Patch | Automated Sandbox Gate (Before Stopping) | Mandatory Owner Flutter Gate (STOP & WAIT Before Next Sub-Step!) |
|---|---|---|---|
| **1C-1** | Extract `policy/{table_policy,kallah_crypto,write_lease_authority}.dart` + thin `sync_policy.dart` facade; extract `system_sync/{system_sync_models,system_sync_widgets}.dart` + facade re-exports in `system_sync_engine.dart`.<br>**Patch:** `checkpoints/wave1c_1_policy_and_system_sync.patch` | Static Dart import/cycle/privacy scan + `git apply --check` + `git apply --reverse --check` | `flutter analyze`<br>`flutter test test/sqlite_system_sync_test.dart test/media_sync_engine_test.dart test/administration_module_test.dart test/device_data_request_engine_test.dart test/widget_test.dart` |
| **1C-2** | Extract `business_transaction/{replica_contracts,http_business_replica,transaction_orchestrator}.dart` + `adapters/{customer_adapter,settings_work_items_adapter,domain_adapters,inventory_adapter,module_financial_adapter}.dart` (preserving `478b1aa` verbatim) + thin `business_transaction_engine.dart` facade.<br>**Patch:** `checkpoints/wave1c_2_business_transaction_modularization.patch` | Static Dart private-symbol & DAG scan (`0` public `_` leaks, `0` cycles) + `git apply --check` + `git apply --reverse --check` | `flutter analyze`<br>`flutter test test/sales_billing_test.dart test/inventory_module_test.dart test/sqlite_system_sync_test.dart test/common_engines_test.dart test/administration_module_test.dart test/device_data_request_engine_test.dart` |
| **1C-3** | Implement `tracing/{sync_trace_models,sync_trace_sanitizer,sync_trace_store,sync_trace_correlator}.dart` + `test/sync_trace_correlator_test.dart` (deterministic trace IDs, canonical user/session scope, non-blocking ring buffer, honest degraded telemetry).<br>**Patch:** `checkpoints/wave1c_3_tracing_foundation.patch` | Static Dart scan + `git apply --check` + `git apply --reverse --check` | `flutter analyze`<br>`flutter test test/sync_trace_correlator_test.dart` |
| **1C-4** | Wire optional `SyncTraceCorrelator` into `infrastructure_engine`, `http_business_replica`, `transaction_orchestrator` (post-commit `postCommitBuffer` + `runTracedTransaction`), `system_sync_engine`, `media_sync_service` (`attachTraceCorrelator`/`detachTraceCorrelator` + session match guard), `voice_model_store` (download integrity verification), `device_data_request_engine`, `controlling_engine`, `app.dart` + add `test/sync_facade_parity_test.dart`.<br>**Patch:** `checkpoints/wave1c_4_engine_trace_wiring.patch` | Static Dart scan + `git apply --check` + `git apply --reverse --check` | `flutter analyze`<br>`flutter test test/sync_facade_parity_test.dart test/sync_trace_correlator_test.dart test/media_sync_engine_test.dart test/voice_model_engine_test.dart test/sqlite_system_sync_test.dart test/sales_billing_test.dart` |
| **1C-5** | Implement Six-Checkpoint In-App Sync Inspector (`inspector/{sync_inspector_controller,sync_inspector_view}.dart`), wire DEV-only read-only entry in `backup_sync_page.dart`, add `test/sync_inspector_widget_test.dart`, generate cumulative `wave1c_pos_dev.patch`.<br>**Patch:** `checkpoints/wave1c_5_sync_inspector.patch` + final `wave1c_pos_dev.patch` | Static Dart scan + full cumulative `git apply --check` + `git apply --reverse --check` (zero-diff rollback verified) | `flutter analyze`<br>`flutter test` (ALL **38** test files: `35` existing + `3` new — **0 failures, 0 regressions**) |

---

## 6. Test Matrix Summary (`3` New Test Files + `35` Existing Untouched Test Files)

| Test Suite | Required Verifications Covered |
|---|---|
| `test/sync_trace_correlator_test.dart` (NEW) | Deterministic `trace_id` identical before eviction, after evicting >1,000 events, after simulated restart, and across retries; canonical scope isolation across `env`/`tenant`/`branch`/`device`/`userId`/`installation`; sanitizer blocking Bearer tokens, SQLCipher keys, PINs, OTPs, phones, emails, and presigned R2 query signatures; bounded queue overflow (`maxQueue=256`); sink I/O failure isolation never throwing into billing; `MediaSyncService.instance` `attachTraceCorrelator`/`detachTraceCorrelator` & stale-session mismatch rejection; `VoiceModelStore.pullLatestFromR2` SHA-256 verified (`object_verified`) vs. unhashed metadata (`download_parsed_unhashed`) vs. corrupted digest rejection. |
| `test/sync_facade_parity_test.dart` (NEW) | All 16 types exported from `business_transaction_engine.dart`; `BusinessTransactionEngine.batch == 10` & `maxChanges == 50`; all 7 types from `sync_policy.dart`; `SystemNotice`, `SystemSyncEngine`, `SystemSyncLoadingLine`, `SystemNoticeBar` from `system_sync_engine.dart`; normal `commit()` post-commit CP1/CP2 emission vs. rollback (0 CP1/CP2 events); outer transaction (`runTracedTransaction` / `commitInTransaction`) multi-command commit vs. late-step rollback (0 CP1/CP2 events for ALL commands); `478b1aa` held-bill replay regression; `c3357a4` `syncRecord` guard-reason regression; CP4 `POST /media/manifest` vs. `GET /media/manifest` (`NOT_APPLICABLE`); CP5 `presign_issued` vs. `upload_accepted` vs. `object_verified`; CP6 `sqlite_committed` vs. `local_file_committed`. |
| `test/sync_inspector_widget_test.dart` (NEW) | Renders all 6 checkpoints with explicit `NOT_APPLICABLE` & `PARTIAL` badges; offline outbox item displays `offlinePending` operation status alongside `COMPLETE` telemetry health (never flagged as telemetry failure); displays explicit `DEGRADED / INCOMPLETE` telemetry banner when local drops/sink failures OR API `X-Kallah-Trace-Degraded` occur; hidden/disabled on non-DEV (`tst`/`prd`) builds without verified diagnostics permission; filter/search by `trace_id`/`operation_id`/domain; sanitized JSON export contains zero secrets/PII. |
| Existing `35` Test Files (`test/*.dart`) | Unmodified; full `flutter test` must pass with **0 regressions** at Sub-Step `1C-5` gate (owner workstation execution). |

---

## 7. Non-Destructive Rollback Manifest

- **Per-Sub-Step Rollback:** `git apply --reverse wave1c-deliverables/checkpoints/wave1c_<N>_*.patch` cleanly reverts any individual sub-step.
- **Full Wave 1C Rollback:** `git apply --reverse wave1c-deliverables/wave1c_pos_dev.patch` cleanly removes all **22** created files and restores all **10** modified files to exact byte-for-byte `App_Kallah_POS` `Dev_v01@478b1aaf15f9721fcd317c913f7e3fa8c35360bc` state.
- **Data Preservation Guarantee:** Zero SQLCipher schema/table/migration modifications (`DatabaseTables.version`, `AppDatabase`, `syn_replica_commands`, `syn_replica_checkpoints`, `syn_replica_identity`, `sys_policy_leases`, and `lib/activation/**` are 100% untouched). Existing encrypted SQLite data, activation keys, and pending offline outbox records remain completely intact across apply and rollback.

---

**Awaiting independent review (>95%) and explicit owner approval of this Revision 2 Wave 1C Change Manifest before starting Sub-Step `1C-1`.**
