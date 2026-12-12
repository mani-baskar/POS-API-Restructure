# Wave 1C Technical Specification — Persistent Trace Correlation & Six-Checkpoint In-App Sync Inspector (Revision 2)

> **Scope:** Revised technical specification for Wave 1C (`App_Kallah_POS` `Dev_v01@478b1aa` aligned with approved `App_api.kallah.in` `Dev_v01@707f5a6` + Wave 1A + Hardening + Wave 1B). **No implementation code has been written yet — awaiting Revision 2 Change Manifest approval.**

---

## 1. Six Independent Traceable Checkpoints & `NOT_APPLICABLE` States

Every tracked sync operation exposes all **six checkpoints** explicitly using `SyncCheckpointStatus`:
- `notApplicable` (`NOT_APPLICABLE`) — Checkpoint does not apply to this operation type (e.g., CP5 for non-R2 Business v2 commands; CP1/CP2 for pull-only operations; CP4 for read-only `GET` polls).
- `pending` — Expected next stage not yet reached (e.g., offline outbox waiting for network connectivity).
- `inProgress` — Currently executing (e.g., HTTP request in flight or R2 transfer streaming).
- `partial` — Intermediate sub-stage reached only (e.g., `presign_issued`, `upload_accepted`, `api_pull_received`, `download_parsed_unhashed`); **NEVER displayed as verified end-to-end success!**
- `verified` — Stage completion cryptographically/transactionally confirmed.
- `failed` — Stage explicitly failed or rolled back (`reason_code` recorded).

| # | Checkpoint ID (`SyncCheckpoint`) | Exact Sub-Stages (`SyncCheckpointSubStage`) | Exact Trigger & Strict Non-Conflation Rule |
|---|---|---|---|
| **1** | `local_save` | `sqlite_committed` | Emitted **strictly AFTER the owning SQLCipher transaction commits** (never inside an uncommitted `Transaction` callback!). Rollback of either a standalone `commit()` or an outer transaction NEVER emits `local_save`. |
| **2** | `outbox_queued` | `sqlite_committed`, `recovered_from_outbox` | Emitted **strictly AFTER the owning SQLCipher transaction commits** the `syn_replica_commands` (`PENDING`) row, OR on outbox drain when a pre-existing committed `PENDING` row is picked up from SQLCipher after an outer transaction or restart. Never emitted inside an uncommitted transaction. |
| **3** | `api_transport` | `request_sent`, `response_received`, `retry_401_refreshed`, `transport_failed` | Proves HTTP round-trip only (`X-Kallah-Trace-Id`, `X-Request-Id`, `http_status`, `duration_ms`, plus `X-Kallah-Trace-Dropped` and `X-Kallah-Trace-Degraded`). HTTP `200` on CP3 NEVER implies CP4/CP5/CP6 succeeded. |
| **4** | `server_db_commit` | `receipt_applied`, `receipt_duplicate_applied`, `manifest_committed`, `report_stored`, `command_result_acked`, `rejected_or_conflict` | **Write commits ONLY:** Confirmed on `v2_commands` per-operation receipt (`APPLIED`/`duplicate_applied`), `POST /api/v1/media/manifest` (`manifest_committed`), `POST /api/v1/sync/v2/report-issue` (`report_stored`), and `POST /api/v1/devices/commands/<uid>/result` (`command_result_acked`). Read-only `GET` endpoints (`GET /api/v1/media/manifest`, `GET /api/v1/sync/v2/changes`, `GET /api/v1/devices/system-sync`, `GET /api/v1/voice-models/latest`) explicitly set **CP4 = `NOT_APPLICABLE`**! |
| **5** | `r2_transfer` | `presign_issued`, `upload_accepted`, `download_received`, `download_parsed_unhashed`, `object_verified`, `transfer_failed` | **Strict three-way separation:**<br>• `presign_issued` (`partial`): API returned presigned URL only.<br>• `upload_accepted` (`partial`): HTTP PUT to R2 returned `2xx` — **insufficient for `object_verified`!**<br>• `object_verified` (`verified`): Recorded **ONLY** when remote/cryptographic object integrity is verified:<br>&nbsp;&nbsp;– **Media Upload:** `POST /api/v1/media/manifest` succeeds after R2 PUT (confirming server-recorded `object_key`, `sha256`, and `byte_size`), or remote metadata verification succeeds.<br>&nbsp;&nbsp;– **Media Download & App Update Download:** Downloaded bytes pass `SHA-256` + byte-length verification.<br>&nbsp;&nbsp;– **Voice Upload:** Because `/api/v1/voice-models/upload-url` currently has no remote post-PUT verification endpoint, upload stops honestly at `upload_accepted` (`partial`) unless remote verification is present — NEVER falsely marked `object_verified`!<br>&nbsp;&nbsp;– **Voice Download (`VoiceModelStore.pullLatestFromR2`):** Verifies `expected_sha256` / `sha256` and `byte_size` from `/api/v1/voice-models/latest` metadata when provided before marking `object_verified` (`verified`); if server metadata omits a digest, validates non-empty JSON + `TrainedVoiceModel.fromJson` schema and marks `download_parsed_unhashed` (`partial`) — NEVER falsely claiming cryptographic verification! |
| **6** | `peer_pull_commit` | `api_pull_received`, `sqlite_committed`, `local_file_committed`, `pull_commit_failed` | **Strict separation of transport vs. SQLite vs. file/model commit:**<br>• `api_pull_received` (`partial`): Pull response decoded from HTTP.<br>• `sqlite_committed` (`verified`): Local **SQLCipher** transaction committed AND `syn_replica_checkpoints` advanced (`BusinessTransactionEngine` `v2_changes` / `v2_snapshot`).<br>• `local_file_committed` (`verified`): Local **file / model / preferences** write completed atomically (`MediaSyncService` image/font file, `VoiceModelStore` model JSON file, `SystemSyncEngine` APK/EXE download + cached notices/catalog). |

---

## 2. Strict Separation: Sync Operation Status vs. Telemetry Health

A core correctness guarantee of Revision 2 is that **normal offline POS operation is NEVER misreported as a telemetry failure**:

| Dimension | Enum Values | Meaning |
|---|---|---|
| **Sync Operation Status** (`SyncOperationStatus`) | `offlinePending`, `inProgress`, `cloudCommitted`, `verifiedEndToEnd`, `held`, `conflict`, `failed` | Reflects the **business synchronization lifecycle** of the operation. An offline bill saved locally (`CP1=verified`, `CP2=verified`, `CP3..CP4=pending`, `CP5=notApplicable`) has `SyncOperationStatus.offlinePending` — healthy normal offline-first POS behavior! |
| **Telemetry Health Status** (`TelemetryHealthStatus`) | `complete`, `enqueued`, `degradedLocal`, `degradedApi`, `degradedBoth` | Reflects **observability completeness only**:<br>• `complete`: `pendingFlushCount == 0` AND `droppedQueueOverflow == 0` AND `sinkFailureCount == 0` AND `truncatedEventCount == 0` AND `apiDegradedResponseCount == 0`.<br>• `enqueued`: Local events queued in memory awaiting async disk flush (0 errors).<br>• `degradedLocal`: Local queue overflow, sink write failure, or payload truncation occurred.<br>• `degradedApi`: Server returned `X-Kallah-Trace-Dropped > 0` or non-empty `X-Kallah-Trace-Degraded`.<br>• `degradedBoth`: Both local and API telemetry degradation occurred. |

---

## 3. Deterministic Trace ID Stability Across Restarts, Retries & Ring-Buffer Eviction

To guarantee 100% trace ID continuity even after ring-buffer eviction, offline intervals, app restarts, and repeated retries:

1. **Canonical Unambiguous Scope Serialization:**
   ```dart
   // Unambiguous JSON array prevents delimiter-collision spoofing (e.g., "a|b"+"c" vs "a"+"b|c").
   final canonicalScope = jsonEncode(<String>[
     'kallah.trace.scope.v1',
     env.name,               // 'dev' | 'tst' | 'prd'
     tenantUid,
     branchUid,
     deviceUid,
     userId.toString(),      // Explicit user/session identity included!
     installationUid,
   ]);
   final scopeHash24 = KallahCrypto.sha256Hex(utf8.encode(canonicalScope)).substring(0, 24);
   ```
2. **Deterministic Operation Trace ID (From First Creation — Zero Random/Fallback Divergence!):**
   - For every business/outbox operation identified by `record_uid` (`operation_id`):
     ```dart
     final canonicalOp = jsonEncode(<String>[
       'kallah.trace.op.v1',
       scopeHash24,
       recordUid,
     ]);
     final traceId = 'tr-pos-${KallahCrypto.sha256Hex(utf8.encode(canonicalOp)).substring(0, 24)}';
     ```
   - Length: **31 characters**, strictly matches API regex `^[A-Za-z0-9_.:-]{8,64}$`, contains zero PII/secrets.
   - **Guaranteed Stability:** Creation at offline save (attempt 0), restart #1, eviction of all 1,000 ring-buffer records, retry #1, retry #2, and final cloud commit all compute the **exact identical `trace_id`**!
   - For non-outbox sync operations (e.g., `system-sync`, `v2_changes` pull, `media` upload/download keyed by `media_uid`, `voice` sync keyed by `model_version`/`sample_uid`, `device_commands` keyed by `command_uid`), deterministic IDs are derived from `[canonicalScope, domain, entityKey]` (for entity-scoped transfers) or `[canonicalScope, domain, cycleEpochMs, cycleSeq]` (for stateless polls), and preserved in-memory for the full HTTP -> CP4/CP5/CP6 lifecycle.

---

## 4. SQLCipher Transaction Boundary Safety (`commit` & `commitInTransaction`)

`BusinessTransactionEngine.commitInTransaction(Transaction txn, LocalBusinessCommand command)` can run either inside `BusinessTransactionEngine.commit(command)` OR inside an **outer SQLCipher transaction** (e.g., `data_import_service.dart` bulk transactions or `ControllingEngine.commitInTransaction`).

**Strict Post-Commit Rule (Zero Changes to `AppDatabase`):**
1. Inside `commitInTransaction(txn, command, {List<PendingCommitTrace>? postCommitBuffer})`:
   - **NEVER** emits `CP1 (local_save)` or `CP2 (outbox_queued)` while `txn` is open!
   - Constructs an immutable `PendingCommitTrace(operationId: command.operation, domain: command.domain, aggregateUid: command.aggregate, baseRevision: command.baseRevision, ...)` and appends it to `postCommitBuffer` (if provided).
2. Inside `BusinessTransactionEngine.commit(command)` and `enqueueLegacyInventory(...)`:
   - Allocates a transaction-local `final pending = <PendingCommitTrace>[];`.
   - Executes `await database.transaction((txn) => commitInTransaction(txn, command, postCommitBuffer: pending));`.
   - **ONLY AFTER `database.transaction(...)` resolves successfully** calls `traceCorrelator?.recordCommittedLocalWrites(pending)` (which emits CP1 `sqlite_committed` + CP2 `sqlite_committed` asynchronously off the SQLCipher lock!).
   - If `database.transaction(...)` throws and SQLCipher rolls back, `pending` is discarded in `catch` -> **ZERO** CP1/CP2 checkpoints are emitted!
3. For **outer-transaction callers**:
   - `BusinessTransactionEngine` and `ControllingEngine` expose `runTracedTransaction<T>(Future<T> Function(Transaction txn, List<PendingCommitTrace> postCommitBuffer) action)` which wraps `database.transaction`, passes `postCommitBuffer`, flushes CP1+CP2 ONLY if the outer `database.transaction` commits, and discards ALL buffered traces if ANY step in the outer transaction throws/rolls back!
   - If a legacy outer caller invokes `commitInTransaction(txn, command)` without passing `postCommitBuffer`, NO speculative CP1/CP2 event is emitted inside `txn`; when the outbox worker later reads the committed `PENDING` row from `syn_replica_commands`, it emits CP2 (`recovered_from_outbox`) safely after verifying real SQLCipher persistence.

---

## 5. Singleton Lifecycle Safety (`MediaSyncService.instance`)

`MediaSyncService.instance` is a process-wide singleton whose session is already managed via `attachSessionProvider` / `detachSessionProvider`. Wave 1C enforces matching lifecycle ownership for tracing:
- Add `attachTraceCorrelator(SyncTraceCorrelator correlator)` and `detachTraceCorrelator(SyncTraceCorrelator correlator)` (checking `identical(_traceCorrelator, correlator)` before clearing, matching `detachSessionProvider`).
- In `detachSessionProvider(provider)`, if `identical(_sessionProvider, provider)` clears the session provider, also clear `_traceCorrelator = null` defensively unless a newer session already replaced it.
- Before recording any trace event or injecting `X-Kallah-Trace-Id`, `MediaSyncService` checks `correlator.matchesSession(session)` (verifying exact match on `env`, `tenantUid`, `branchUid`, `deviceUid`, `userId`, `installationUid`). A stale correlator from a prior environment, account, or user can **never** receive events or headers from a new session!

---

## 6. Coverage Matrix Across All Six Existing POS Sync Engines & Domains

| Sync Domain / Engine | POS File(s) | CP1 | CP2 | CP3 | CP4 | CP5 | CP6 |
|---|---|---|---|---|---|---|---|
| **1. System Sync** | `system_sync/system_sync_engine.dart` | `N/A` | `N/A` | `/devices/system-sync`, `/app-updates/latest` | `N/A` | App update R2 `presign_issued` -> `object_verified` (SHA-256) | `api_pull_received` -> `local_file_committed` (cache/binary) |
| **2. Business & Financial v2 (Push)** | `business_transaction/{transaction_orchestrator,http_business_replica}.dart` | `sqlite_committed` (post-commit only) | `sqlite_committed` (post-commit only) | `POST /sync/v2/commands` | Per-op `receipt_applied` / `receipt_duplicate_applied` / `rejected_or_conflict` | `N/A` | `N/A` |
| **2b. Business & Financial v2 (Peer Pull / Snapshot)** | `business_transaction/{transaction_orchestrator,http_business_replica}.dart` | `N/A` | `N/A` | `GET /sync/v2/changes`, `GET /sync/v2/snapshot`, `POST /sync/v2/checkpoints` | `N/A` (or `report_stored` on `POST /sync/v2/report-issue`) | `N/A` | `api_pull_received` -> `sqlite_committed` (SQLCipher + checkpoint advance) |
| **3. Infrastructure & Device Commands** | `infrastructure/infrastructure_engine.dart`, `device_data_access/device_data_request_engine.dart` | `N/A` | `N/A` | `/sync[/v2]/capabilities`, `/devices/commands` | `command_result_acked` on `POST /devices/commands/<uid>/result` (`N/A` on `GET`) | `N/A` | `N/A` |
| **4a. Media Sync (Upload + Manifest Push)** | `image_process/media_sync_service.dart` | `N/A` | `N/A` | `POST /media/upload-url`, `POST /media/manifest` | `manifest_committed` (`POST /media/manifest` ONLY) | `presign_issued` -> `upload_accepted` (R2 PUT 2xx) -> `object_verified` (post-manifest confirmation) | `N/A` |
| **4b. Media Sync (Manifest Pull + Download)** | `image_process/media_sync_service.dart` | `N/A` | `N/A` | `GET /media/manifest`, `POST /media/download-url` | **`N/A`** (read-only `GET /media/manifest`) | `presign_issued` -> `object_verified` (R2 GET + SHA-256/byte check) | `api_pull_received` -> `local_file_committed` |
| **5a. Voice Model Sync (Upload)** | `voice_model/voice_model_store.dart` | `N/A` | `N/A` | `POST /voice-models/upload-url` | `N/A` | `presign_issued` -> `upload_accepted` (partial; honest since no remote verify endpoint) | `N/A` |
| **5b. Voice Model Sync (Pull)** | `voice_model/voice_model_store.dart` | `N/A` | `N/A` | `GET /voice-models/latest` | **`N/A`** (read-only `GET`) | `presign_issued` -> `object_verified` (if server digest verified) OR `download_parsed_unhashed` (partial if no server digest) | `api_pull_received` -> `local_file_committed` (local model JSON file) |
| **6. Settings, Policy & Controlling** | `sync/policy/*`, `controlling/controlling_engine.dart` | Via v2 push | Via v2 push | `syncRecord`, `reportRecordSyncIssue` | `report_stored` on `report-issue` | `N/A` | Via v2 pull |

---

## 7. Security, Non-Blocking Bounds & Strictly DEV-Gated Inspector Access

1. **Non-Blocking & Bounded Storage:**
   - Synchronous O(1) non-throwing enqueue (`maxQueueLength = 256`), serialized async disk flush outside SQLCipher locks, ring-buffer cap `maxRecords = 1000` / `maxFileBytes = 2 MB` / `maxEventBytes = 2048`.
   - File path: `<envIsolatedDir>/sync_traces/sync_trace_ring_<env>_<scopeHash24>.jsonl` (includes `env`, `tenantUid`, `branchUid`, `deviceUid`, `userId`, `installationUid` via canonical JSON serialization).
   - Zero billing or SQLCipher impact if trace disk I/O fails or overflows (`sinkFailureCount` / `droppedQueueOverflow` incremented transparently).
2. **Strict Sanitization Allowlist:**
   - Only structural sync metadata fields allowed; blocks/redacts `Authorization`, `Bearer`, `access_token`, `refresh_token`, `PRAGMA key`, `databaseKey`, `sqlcipher`, `password`, `pin`, `otp`, `secret`, `license_key`, `X-Amz-Signature`, `X-Amz-Credential`, raw presigned URL query strings, 10–15 digit phone numbers, email addresses, and free-text customer/bill payloads.
3. **Strict Inspector Access Gate (DEV-Only Default):**
   - Visible and accessible **ONLY when `AppEnvironment.buildEnvironment == KallahDbEnv.dev`** unless an existing verified diagnostics permission in the active signed session policy explicitly authorizes access (no ad-hoc bypass toggle; hidden and disabled on `tst` and `prd` builds).
   - Strictly read-only UI inside `Backup & Sync` displaying: Telemetry Health Banner (separate from Sync Operation Status), Scope Strip, Search/Filter bar, Six-Checkpoint Timeline Cards (including explicit `NOT_APPLICABLE` & `PARTIAL` states), and one-tap sanitized JSON summary copy.
