# Wave 1C Change Manifest — POS Sync Engine Modularization & Six-Checkpoint In-App Sync Inspector (`App_Kallah_POS` — `Dev_v01@478b1aa`)

> **APPROVAL GATE:** This document is a **pre-execution Change Manifest**. **Zero** Wave 1C structural code files or patches have been generated or applied yet. Structural implementation will begin **only after** independent review (>95%) and explicit owner approval of this manifest.
>
> **Strict Guarantees Preserved:**
> - **Exact POS Baseline:** `App_Kallah_POS` `Dev_v01@478b1aaf15f9721fcd317c913f7e3fa8c35360bc` (preserving `478b1aa` held-bill replay fix, `c3357a4` `syncRecord` guard/exception reasons, `0c7fad0` Send Error / `report-issue`, and `b7dfe1b` checkout line retention).
> - **Companion API Baseline:** `App_api.kallah.in` `Dev_v01@707f5a6b6f4af5d285bcbf088345834862798657` + approved `wave1a_api_dev.patch` + `wave1a_hardening_ff5d692.patch` + approved `wave1b_api_dev.patch` (`98%`).
> - **Zero Phase 2 UI Restructuring:** All feature pages (`sales`, `inventory`, `customers`, `purchases`, `returns`, `orders`, `cash`, `expenses`, `assets`, `employees`, `suppliers`, `dashboard`, `reports`, `ui_kit.dart`) remain 100% untouched.
> - **Zero SQLCipher / Schema / Activation / Outbox Breakage:** `AppDatabase`, `DatabaseTables.version`, `MigrationManager`, `syn_replica_commands`, `syn_replica_checkpoints`, `syn_replica_identity`, `sys_policy_leases`, `lib/activation/**`, and `AppEnvironment` remain 100% untouched.
> - **Zero External Caller Breakage:** All 3 decomposed sync files (`business_transaction_engine.dart`, `sync_policy.dart`, `system_sync_engine.dart`) remain thin Dart barrel compatibility facades (`export ...;`), and all trace correlator parameters are optional (`SyncTraceCorrelator? traceCorrelator`), guaranteeing 100% backward compatibility across all 150 `lib/` files and all 35 existing `test/` files.
> - **Zero New Third-Party Packages:** `pubspec.yaml` remains completely untouched.
> - **Strict Workspace & Environment Isolation:** Staged exclusively inside `POS-API-Restructure/wave1c-deliverables/`. Original repos, `wave0-deliverables/`, `wave1a-deliverables/`, `wave1b-deliverables/`, `Hosting_v01`, `Test_v01`, `Prd_v01`, `Publish`, DBs, R2 buckets, and shared `.env` remain untouched.

---

## 1. Actual Existing Architecture vs. Proposed Target Architecture

### 1.1 Actual Existing POS Sync Monolith Anatomy (`478b1aa`)
1. `lib/core/common/sync/business_transaction/business_transaction_engine.dart` (**5,262 lines**, 16 top-level types):
   - `L15–L87` + `L616–L649`: Replica contracts, exceptions & typedefs (`BusinessReplica`, `ReplicaHold`, `AggregateApplier`, `SnapshotRecovery`, `VerifiedSnapshot`, `LocalBusinessCommand`, `CommandReceipt`, `ReplicaChange`, `ChangePage`)
   - `L88–L615`: HTTP v2 transport (`HttpBusinessReplica` — 528 lines calling all 7 `/api/v1/sync/v2/*` routes)
   - `L650–L1656`: Outbox, peer-pull, recovery & record-check orchestrator (`BusinessTransactionEngine` — 1,007 lines)
   - `L1657–L1883` + `L2042–L2186`: Customer domain adapter & command (`CustomerDomainAdapter`, `CustomerUpsertCommand` — 372 lines)
   - `L1884–L2041`: Branch settings & work items adapters (`BranchSettingsDomainAdapter`, `WorkItemsDomainAdapter` — 158 lines)
   - `L2187–L3253`: Inventory domain adapter & command (`InventoryDomainAdapter`, `InventoryBusinessCommand` — 1,067 lines)
   - `L3254–L5262`: Financial write capture & canonical module/financial adapter (`_FinancialWriteCapture`, `ModuleDomainAdapter` — 2,009 lines, incl. `478b1aa` held-bill replay fix)
2. `lib/core/common/sync/sync_policy.dart` (**1,024 lines**, 7 top-level types):
   - `L9–L549`: Table classification & sync rules (`TableClass`, `TablePolicy`, `SyncPolicy`)
   - `L550–L792`: Cryptographic hashing/signing helpers (`KallahCrypto`)
   - `L793–L1024`: Signed envelope & offline write-lease verification (`SignedEnvelopeVerifier`, `VerifiedWriteLease`, `WriteLeaseAuthority`)
3. `lib/core/common/sync/system_sync/system_sync_engine.dart` (**1,117 lines**, 5 top-level types):
   - `L26–L936`: System sync & app update engine (`SystemNotice`, `SystemSyncEngine`)
   - `L937–L1117`: UI widgets embedded directly inside the sync engine (`SystemSyncLoadingLine`, `SystemNoticeBar`)
4. Additional Sync Engines & Coordinator (already reasonably sized — instrumented cleanly without breaking structure):
   - `lib/core/common/sync/infrastructure/infrastructure_engine.dart` (**327 lines**)
   - `lib/core/common/controlling/controlling_engine.dart` (**843 lines**, 47 external callers)
   - `lib/core/common/image_process/media_sync_service.dart` (**528 lines**)
   - `lib/core/common/voice_model/voice_model_store.dart` (**885 lines**)
   - `lib/core/common/device_data_access/device_data_request_engine.dart` (**310 lines**)
   - `lib/features/administration/backup_sync_page.dart` (**963 lines**)

### 1.2 Proposed Clean Target Folder Structure (`lib/core/common/sync/`)

```text
lib/core/common/sync/
├── sync_policy.dart                              (MODIFIED -> Thin barrel compatibility facade: exports policy/*)
├── policy/
│   ├── table_policy.dart                         (NEW — TableClass, TablePolicy, SyncPolicy)
│   ├── kallah_crypto.dart                        (NEW — KallahCrypto)
│   └── write_lease_authority.dart                (NEW — SignedEnvelopeVerifier, VerifiedWriteLease, WriteLeaseAuthority)
├── tracing/
│   ├── sync_trace_models.dart                    (NEW — 6 SyncCheckpoint stages, sub-stages, SyncDomain, SyncTraceEvent, SyncOperationTrace, TelemetryHealthSnapshot)
│   ├── sync_trace_sanitizer.dart                 (NEW — Strict field allowlist + credential/key/token/PIN/PII/presigned-URL redactor)
│   ├── sync_trace_store.dart                     (NEW — Non-blocking bounded async JSONL ring-buffer store; env + tenant/branch/installation scoped; zero SQLCipher locks/migrations)
│   └── sync_trace_correlator.dart                (NEW — Persistent operation_id <-> trace_id correlation across retries, restarts, API responses, R2 transfers, and peer-device pull)
├── infrastructure/
│   └── infrastructure_engine.dart                (MODIFIED -> Attach X-Kallah-Trace-Id + capture X-Kallah-Trace-Id/X-Request-Id/X-Kallah-Trace-Dropped/X-Kallah-Trace-Degraded; zero auth/HMAC/env behavior change)
├── system_sync/
│   ├── system_sync_engine.dart                   (MODIFIED -> Re-exports system_sync_widgets.dart + non-blocking trace hooks on system-sync, app-updates, and R2 binary download/SHA-256 verify)
│   └── system_sync_widgets.dart                  (NEW — Extracted UI widgets SystemSyncLoadingLine & SystemNoticeBar)
├── business_transaction/
│   ├── business_transaction_engine.dart          (MODIFIED -> Thin barrel compatibility facade re-exporting all 16 public types)
│   ├── replica_contracts.dart                    (NEW — BusinessReplica, ReplicaHold, AggregateApplier, SnapshotRecovery, VerifiedSnapshot, LocalBusinessCommand, CommandReceipt, ReplicaChange, ChangePage)
│   ├── http_business_replica.dart                (NEW — HttpBusinessReplica + all 7 /api/v1/sync/v2/* calls + CP3/CP4 trace hooks)
│   ├── transaction_orchestrator.dart             (NEW — BusinessTransactionEngine + CP1/CP2/CP4/CP6 post-commit non-blocking trace hooks)
│   └── adapters/
│       ├── customer_adapter.dart                 (NEW — CustomerDomainAdapter, CustomerUpsertCommand)
│       ├── settings_work_items_adapter.dart      (NEW — BranchSettingsDomainAdapter, WorkItemsDomainAdapter)
│       ├── inventory_adapter.dart                (NEW — InventoryDomainAdapter, InventoryBusinessCommand)
│       └── module_financial_adapter.dart         (NEW — _FinancialWriteCapture + ModuleDomainAdapter preserving 478b1aa verbatim)
└── inspector/
    ├── sync_inspector_controller.dart            (NEW — Read-only inspector state, search/filter, outbox summary, TelemetryHealthSnapshot, sanitized export)
    └── sync_inspector_view.dart                  (NEW — Six-Checkpoint In-App Sync Inspector UI widget)
```

---

## 2. Exact Wave 1C File Manifest (`20` Created + `10` Modified = `30` Files Total)

### 2.1 Files to Be Created (`20` Files: `17` Production + `3` Test)

| # | Path | Kind | Ownership / Responsibility |
|---:|---|---|---|
| 1 | `lib/core/common/sync/policy/table_policy.dart` | Production | `TableClass`, `TablePolicy`, `SyncPolicy` (extracted verbatim from `sync_policy.dart` L9–L549) |
| 2 | `lib/core/common/sync/policy/kallah_crypto.dart` | Production | `KallahCrypto` (extracted verbatim from `sync_policy.dart` L550–L792) |
| 3 | `lib/core/common/sync/policy/write_lease_authority.dart` | Production | `SignedEnvelopeVerifier`, `VerifiedWriteLease`, `WriteLeaseAuthority` (extracted verbatim from `sync_policy.dart` L793–L1024) |
| 4 | `lib/core/common/sync/tracing/sync_trace_models.dart` | Production | Immutable 6-checkpoint trace models, sub-stage enums (`presign_issued`/`object_verified`, `api_pull_received`/`sqlite_committed`), and `TelemetryHealthSnapshot` |
| 5 | `lib/core/common/sync/tracing/sync_trace_sanitizer.dart` | Production | Allowlist field validator + sensitive data/URL/token/key/PIN/PII redaction + route template normalization |
| 6 | `lib/core/common/sync/tracing/sync_trace_store.dart` | Production | Non-blocking bounded async JSONL ring-buffer store (`maxQueue=256`, `maxRecords=1000`, `maxFileBytes=2MB`, `maxEventBytes=2048`), env-isolated path, failure-isolated sink with explicit degraded counters |
| 7 | `lib/core/common/sync/tracing/sync_trace_correlator.dart` | Production | Persistent `operation_id <-> trace_id` correlation across offline saves, retries, restarts, HTTP headers (`X-Kallah-Trace-Id`, `X-Request-Id`, `X-Kallah-Trace-Dropped`, `X-Kallah-Trace-Degraded`), R2 transfers, and peer-device pulls |
| 8 | `lib/core/common/sync/system_sync/system_sync_widgets.dart` | Production | `SystemSyncLoadingLine`, `SystemNoticeBar` extracted verbatim from `system_sync_engine.dart` L937–L1117 |
| 9 | `lib/core/common/sync/business_transaction/replica_contracts.dart` | Production | `BusinessReplica`, `ReplicaHold`, `AggregateApplier`, `SnapshotRecovery`, `VerifiedSnapshot`, `LocalBusinessCommand`, `CommandReceipt`, `ReplicaChange`, `ChangePage` |
| 10 | `lib/core/common/sync/business_transaction/http_business_replica.dart` | Production | `HttpBusinessReplica` (all 7 `/api/v1/sync/v2/*` endpoints + optional `SyncTraceCorrelator` hooks) |
| 11 | `lib/core/common/sync/business_transaction/transaction_orchestrator.dart` | Production | `BusinessTransactionEngine` (offline commit/outbox, drain, peer pull/apply, snapshot recovery, `syncRecord`, `reportLastRecordSyncIssue`, post-commit CP1/CP2/CP4/CP6 tracing) |
| 12 | `lib/core/common/sync/business_transaction/adapters/customer_adapter.dart` | Production | `CustomerDomainAdapter`, `CustomerUpsertCommand` |
| 13 | `lib/core/common/sync/business_transaction/adapters/settings_work_items_adapter.dart` | Production | `BranchSettingsDomainAdapter`, `WorkItemsDomainAdapter` |
| 14 | `lib/core/common/sync/business_transaction/adapters/inventory_adapter.dart` | Production | `InventoryDomainAdapter`, `InventoryBusinessCommand` |
| 15 | `lib/core/common/sync/business_transaction/adapters/module_financial_adapter.dart` | Production | `_FinancialWriteCapture`, `ModuleDomainAdapter` (preserving `478b1aa` held-bill replay fix verbatim) |
| 16 | `lib/core/common/sync/inspector/sync_inspector_controller.dart` | Production | Read-only Sync Inspector controller (correlator + outbox summary + domain/status/trace filters + sanitized JSON export) |
| 17 | `lib/core/common/sync/inspector/sync_inspector_view.dart` | Production | Six-Checkpoint In-App Sync Inspector UI widget with explicit degraded telemetry banner & distinct CP1–CP6 cards |
| 18 | `test/sync_trace_correlator_test.dart` | Test | Unit tests for sanitizer, bounded queue overflow, sink failure isolation, non-blocking billing, restart/retry correlation, env isolation, and degraded telemetry states |
| 19 | `test/sync_facade_parity_test.dart` | Test | Barrel facade parity tests for `business_transaction_engine.dart`, `sync_policy.dart`, `system_sync_engine.dart`, `478b1aa` held-bill replay regression, `c3357a4` guard-reason regression, and 6-engine trace coverage |
| 20 | `test/sync_inspector_widget_test.dart` | Test | Flutter widget tests for Six-Checkpoint Sync Inspector rendering, distinct R2 presign vs. object verification, distinct API pull vs. peer SQLite commit, degraded banner, search/filter, and sanitized export |

### 2.2 Existing Files to Be Modified (`10` Files)

| # | Path | Exact Scope of Modification |
|---:|---|---|
| 1 | `lib/core/common/sync/sync_policy.dart` | Converted from 1,024 lines to a ~15-line barrel compatibility facade (`export 'policy/table_policy.dart'; export 'policy/kallah_crypto.dart'; export 'policy/write_lease_authority.dart';`) preserving all 18 `lib/` and 4 `test/` callers untouched. |
| 2 | `lib/core/common/sync/business_transaction/business_transaction_engine.dart` | Converted from 5,262 lines to a ~20-line barrel compatibility facade re-exporting `replica_contracts.dart`, `http_business_replica.dart`, `transaction_orchestrator.dart`, and all 4 `adapters/*.dart` files, preserving all 7 `lib/` and 6 `test/` callers untouched. |
| 3 | `lib/core/common/sync/system_sync/system_sync_engine.dart` | Removes embedded UI widgets (re-exported via `export 'system_sync_widgets.dart';`), adds optional `SyncTraceCorrelator? traceCorrelator`, attaches `X-Kallah-Trace-Id` on `/devices/system-sync` & `/app-updates/latest`, and emits distinct CP3, CP5 (`presign_issued` vs. `object_verified` SHA-256), and CP6 checkpoints. |
| 4 | `lib/core/common/sync/infrastructure/infrastructure_engine.dart` | Adds optional `SyncTraceCorrelator? traceCorrelator` to `BackendTransport` and `InfrastructureEngine`; attaches `X-Kallah-Trace-Id` header and captures `X-Kallah-Trace-Id`, `X-Request-Id`, `X-Kallah-Trace-Dropped`, `X-Kallah-Trace-Degraded` response headers non-blockingly; zero change to auth/HMAC/HTTPS/env checks. |
| 5 | `lib/core/common/controlling/controlling_engine.dart` | Adds optional `SyncTraceCorrelator? traceCorrelator` getter & pass-through to all child engines; emits non-blocking correlation events around `syncRecord` (preserving `c3357a4` guard/exception reasons) and `reportRecordSyncIssue`; zero breaking changes to any of the 47 external callers. |
| 6 | `lib/core/common/image_process/media_sync_service.dart` | Adds optional `SyncTraceCorrelator? traceCorrelator`; attaches `X-Kallah-Trace-Id` on `/api/v1/media/*`; emits distinct CP3, CP4 (`/media/manifest`), CP5 (`presign_issued` vs. `object_verified` on R2 PUT/GET), and CP6 checkpoints. |
| 7 | `lib/core/common/voice_model/voice_model_store.dart` | Adds optional `SyncTraceCorrelator? traceCorrelator`; attaches `X-Kallah-Trace-Id` on `/api/v1/voice-models/*`; emits distinct CP3, CP5 (`presign_issued` vs. `object_verified` on R2 PUT/GET), and CP6 checkpoints. |
| 8 | `lib/core/common/device_data_access/device_data_request_engine.dart` | Adds optional `SyncTraceCorrelator? traceCorrelator` to correlate `SyncChannel.commands` (`/devices/commands` claim + result submission) into the same trace timeline. |
| 9 | `lib/features/administration/backup_sync_page.dart` | Adds a clean, read-only **"Sync Inspector"** entry button/panel opening `SyncInspectorView` inside `Backup & Sync` (DEV-visible by default; existing Backup, Restore Preview, Queue & Checkpoints, Retry Sync, and Conflict Review remain 100% preserved). |
| 10 | `lib/app.dart` | Instantiates environment- and session-scoped `SyncTraceStore` + `SyncTraceCorrelator` when starting `ControllingEngine` and disposes/flushes cleanly on session teardown or environment change. |

### 2.3 Files Explicitly Untouched (Hard Safety Boundary)
- `lib/core/database/app_database.dart`, `lib/core/database/database_tables.dart`, `lib/core/common/migration_manager/migration_manager.dart` (ZERO SQLCipher/schema changes).
- `lib/core/config/app_environment.dart`, `lib/core/config/release_channel.dart`, `lib/activation/**` (ZERO DEV/TST/PRD routing or device activation changes).
- ALL feature modules & shared UI (`lib/features/{sales,inventory,customers,purchases,returns,orders,cash,expenses,assets,employees,suppliers,dashboard,reports}/**`, `lib/ui_kit/ui_kit.dart`) — ZERO Phase 2 UI restructuring.
- `pubspec.yaml` and all 35 existing test files in `test/`.

---

## 3. Dependency Mapping & Strictly Acyclic Import Graph (DAG)

```text
lib/app.dart   &   lib/features/administration/backup_sync_page.dart
     │                                    │
     ▼                                    ▼
controlling/controlling_engine.dart   sync/inspector/{sync_inspector_view,sync_inspector_controller}.dart
     │                                    │
     ├──► system_sync/system_sync_engine.dart (re-exports system_sync_widgets.dart)
     ├──► image_process/media_sync_service.dart
     ├──► voice_model/voice_model_store.dart
     ├──► device_data_access/device_data_request_engine.dart
     ├──► business_transaction/business_transaction_engine.dart (thin barrel facade)
     │        ├──► transaction_orchestrator.dart
     │        │        ├──► http_business_replica.dart
     │        │        ├──► adapters/{customer,settings_work_items,inventory,module_financial}_adapter.dart
     │        │        └──► replica_contracts.dart
     │        └──► infrastructure/infrastructure_engine.dart
     │
     ▼
sync/sync_policy.dart (thin barrel facade -> policy/{table_policy,kallah_crypto,write_lease_authority}.dart)
sync/tracing/sync_trace_correlator.dart -> sync_trace_store.dart -> sync_trace_sanitizer.dart -> sync_trace_models.dart
     │
     ▼
lib/core/config/app_environment.dart  &  lib/core/database/{app_database,database_tables}.dart (READ-ONLY)
```

- **Zero Cycles:** No file under `policy/`, `tracing/`, `business_transaction/adapters/`, or `business_transaction/` ever imports `business_transaction_engine.dart`, `sync_policy.dart`, `controlling_engine.dart`, or `inspector/`.
- **Backward Compatibility Facade Guarantee:**
  - All `18` `lib/` callers and `4` `test/` callers importing `sync_policy.dart` continue resolving `TableClass`, `TablePolicy`, `SyncPolicy`, `KallahCrypto`, `SignedEnvelopeVerifier`, `VerifiedWriteLease`, `WriteLeaseAuthority` unchanged.
  - All `7` `lib/` callers and `6` `test/` callers importing `business_transaction_engine.dart` continue resolving all 16 types unchanged.
  - All `7` `lib/` callers and `2` `test/` callers importing `system_sync_engine.dart` continue resolving `SystemNotice`, `SystemSyncEngine`, `SystemSyncLoadingLine`, `SystemNoticeBar` unchanged.
  - All `47` `lib/` callers and `2` `test/` callers importing `controlling_engine.dart` require zero call-site edits.

---

## 4. Incremental Rollout Plan (5 Reversible Sub-Steps Inside Wave 1C)

Upon owner approval of this manifest, Wave 1C will be executed in 5 small, isolated, checkpointed increments against `App_Kallah_POS` `Dev_v01@478b1aa` (staged strictly in `wave1c-deliverables/checkpoints/` plus one final `wave1c_pos_dev.patch`):

| Sub-Step | Extracted / Added Slice | Verification Gate Before Advancing |
|---|---|---|
| **1C-1** | Extract `sync/policy/{table_policy,kallah_crypto,write_lease_authority}.dart` + thin `sync_policy.dart` facade; extract `system_sync/system_sync_widgets.dart` + re-export in `system_sync_engine.dart` | Static Dart import/cycle/symbol check + owner/CI `flutter analyze` + `sqlite_system_sync_test`, `media_sync_engine_test`, `administration_module_test`, `device_data_request_engine_test` |
| **1C-2** | Extract `business_transaction/{replica_contracts,http_business_replica,transaction_orchestrator}.dart` + all 4 `adapters/*.dart` (preserving `478b1aa` verbatim) + thin `business_transaction_engine.dart` facade | Static Dart import/cycle/symbol check + `test/sync_facade_parity_test.dart` + `sales_billing_test`, `inventory_module_test`, `sqlite_system_sync_test`, `common_engines_test` |
| **1C-3** | Implement `sync/tracing/{sync_trace_models,sync_trace_sanitizer,sync_trace_store,sync_trace_correlator}.dart` + `test/sync_trace_correlator_test.dart` (strictly non-blocking, env-isolated, bounded ring buffer, honest degraded telemetry) | `test/sync_trace_correlator_test.dart` (redaction, queue overflow, sink failure, restart/retry correlation, env isolation, non-blocking commit timing) |
| **1C-4** | Wire optional `SyncTraceCorrelator` across all 6 sync engines (`infrastructure_engine`, `http_business_replica`, `transaction_orchestrator`, `system_sync_engine`, `media_sync_service`, `voice_model_store`, `device_data_request_engine`, `controlling_engine`, `app.dart`) | Full 6-domain trace header (`X-Kallah-Trace-Id`) & CP1–CP6 correlation check + existing `media_sync_engine_test`, `voice_model_engine_test`, `sqlite_system_sync_test`, `sales_billing_test` |
| **1C-5** | Implement Six-Checkpoint In-App Sync Inspector (`inspector/{sync_inspector_controller,sync_inspector_view}.dart`), wire read-only entry in `backup_sync_page.dart`, add `test/sync_inspector_widget_test.dart`, generate final `wave1c_pos_dev.patch` + reverse rollback verification | Full `flutter analyze` + full `flutter test` (`38` test files: `35` existing + `3` new) + `git apply --check` + `git apply --reverse --check` |

> **Important Sandbox Verification Note:** Because Flutter/Dart SDK is not installed in the sandbox container, static AST/import/symbol/patch-apply/rollback verification will be executed automatically during Wave 1C implementation, while `flutter analyze`, `flutter test`, and live DEV real-device verification will be explicitly marked **PENDING OWNER EXECUTION** (and live DEV end-to-end verification completed in Wave 1E) — never marked passed without real execution.

---

## 5. Non-Destructive Rollback Guarantee

- **Single Command Rollback:** `git apply --reverse wave1c_pos_dev.patch` cleanly restores `App_Kallah_POS` `Dev_v01@478b1aa` to exact zero-diff state.
- **Data Preservation:** Because Wave 1C makes **zero** schema changes to SQLCipher (`AppDatabase` / `DatabaseTables.version`), rolling back preserves 100% of encrypted SQLite records, device activation keys, pending `syn_replica_commands` outbox entries, and `syn_replica_checkpoints`. Any orphaned local `sync_trace_ring_*.jsonl` files are strictly diagnostic and harmlessly ignored after rollback.

---

**Awaiting independent review (>95%) and explicit owner approval of this Wave 1C Change Manifest before beginning Wave 1C structural implementation.**
