# Wave 1C Technical Specification — Persistent Trace Correlation & Six-Checkpoint In-App Sync Inspector (Revision 3)

> **Scope:** Revised technical specification for Wave 1C (`App_Kallah_POS` `Dev_v01@3c6cc3e` aligned with `App_api.kallah.in` `Dev_v01@eeae347` + Wave 1A + Hardening + Wave 1B `eeae347` baseline alignment). **No POS structural implementation code has been written yet — awaiting Revision 3 Change Manifest approval.**

---

## 1. Six Independent Traceable Checkpoints (`NOT_APPLICABLE` & `UNVERIFIED` States)

Every tracked sync operation exposes all **six checkpoints** explicitly using `SyncCheckpointStatus`:
- `notApplicable` (`NOT_APPLICABLE`) — Checkpoint does not apply to this operation type (e.g., CP5 for non-R2 Business v2 commands; CP4 for MariaDB-free R2 media manifest calls and read-only `GET` polls; CP1/CP2 for server-originated system/media/voice pulls).
- `unverified` (`UNVERIFIED`) — Expected upstream or cross-device evidence is **not observable** by this device/session (e.g., CP1 when a pending outbox row was recovered from `syn_replica_commands` without an independently observed local business commit; CP1/CP2/CP4 origin linkage on a peer device pulling `v2_changes`, where `origin_operation_uid` is intentionally not exposed by the existing API contract). **NEVER fabricated as `verified`!**
- `pending` — Expected next stage not yet reached (e.g., offline outbox waiting for network connectivity).
- `inProgress` — Currently executing (e.g., HTTP request in flight or R2 transfer streaming).
- `partial` — Intermediate sub-stage reached only (e.g., `presign_issued`, `upload_accepted`, `r2_manifest_committed`, `api_pull_received`, `download_parsed_unhashed`); **NEVER displayed as verified end-to-end or remote-object integrity success!**
- `verified` — Stage completion cryptographically or transactionally confirmed by direct observation.
- `failed` — Stage explicitly failed or rolled back (`reason_code` recorded).

| # | Checkpoint ID (`SyncCheckpoint`) | Exact Sub-Stages (`SyncCheckpointSubStage`) | Exact Trigger & Strict Non-Conflation Rule |
|---|---|---|---|
| **1** | `local_save` | `sqlite_committed`, `not_observed_locally`, `origin_device_not_visible` | Emitted as `verified (sqlite_committed)` **ONLY** when the owning local SQLCipher transaction commits while directly observed via `commit()`, `enqueueLegacyInventory()`, or `runTracedTransaction()` (never inside an uncommitted `Transaction` callback, never on rollback). When an outbox command is picked up without an independently observed original local business commit (e.g., legacy outer-transaction caller, employee handoff across sessions, or ring-buffer eviction prior to drain), CP1 is explicitly recorded as **`UNVERIFIED (not_observed_locally)`** — NEVER retroactively marked `verified`! On peer-device pulls, CP1 is **`UNVERIFIED (origin_device_not_visible)`**. |
| **2** | `outbox_queued` | `sqlite_committed`, `recovered_from_outbox`, `origin_device_not_visible` | • `verified (sqlite_committed)`: Emitted strictly AFTER the owning SQLCipher transaction commits the `syn_replica_commands` (`PENDING`) row.<br>• `verified (recovered_from_outbox)`: Emitted during outbox drain when a pre-existing committed `PENDING` row is read from SQLCipher `syn_replica_commands` without an observed original local save in the current session trace store. Clearly distinguished from an independently observed original local business commit (CP1 stays `UNVERIFIED (not_observed_locally)`!).<br>• `UNVERIFIED (origin_device_not_visible)` on peer-device pulls. |
| **3** | `api_transport` | `request_sent`, `response_received`, `retry_401_refreshed`, `transport_failed` | Proves HTTP round-trip only (`X-Kallah-Trace-Id`, `X-Request-Id`, `http_status`, `duration_ms`, plus `X-Kallah-Trace-Dropped` and `X-Kallah-Trace-Degraded`). HTTP `200` on CP3 NEVER implies CP4/CP5/CP6 succeeded. |
| **4** | `server_db_commit` | `receipt_applied`, `receipt_duplicate_applied`, `report_stored`, `command_result_acked`, `rejected_or_conflict`, `origin_commit_server_side_only` | **MariaDB / Server DB write commits ONLY:** Confirmed on `v2_commands` per-operation receipt (`APPLIED`/`duplicate_applied`), `POST /api/v1/sync/v2/report-issue` (`report_stored`), and `POST /api/v1/devices/commands/<uid>/result` (`command_result_acked`).<br>• **Media Manifest (`POST` & `GET /api/v1/media/manifest`):** `upsert_manifest()` persists `tenants/{tenant_code}-{branch_code}/media/manifest.json` in **R2**, NOT MariaDB. Therefore **CP4 = `NOT_APPLICABLE`** for both `POST` and `GET /api/v1/media/manifest`!<br>• **Peer Pull (`GET /api/v1/sync/v2/changes`):** Peer POS does not receive origin DB commit proof; CP4 is **`UNVERIFIED (origin_commit_server_side_only)`** (correlatable server-side via `change_seq` + `(aggregate_kind, aggregate_uid, revision)`). |
| **5** | `r2_transfer` | `presign_issued`, `upload_accepted`, `r2_manifest_committed`, `download_received`, `download_parsed_unhashed`, `object_verified`, `transfer_failed` | **Strict separation of presign, upload acceptance, R2 manifest persistence, and object integrity:**<br>• `presign_issued` (`partial`): API returned presigned URL only.<br>• `upload_accepted` (`partial`): HTTP PUT to R2 returned `2xx` — **insufficient for `object_verified`!**<br>• `r2_manifest_committed` (`partial` for media upload flow; `verified` for manifest-only persistence): Emitted specifically when `POST /api/v1/media/manifest` succeeds writing `manifest.json` in R2. **Explicitly NOT a server MariaDB commit (CP4=`NOT_APPLICABLE`) and NOT proof of remote media object integrity** (unless an explicit remote object integrity check/hash verification is performed, media object upload remains `upload_accepted` alongside separate `r2_manifest_committed`!).<br>• `object_verified` (`verified`): Recorded **ONLY** when cryptographic/byte integrity is actually verified:<br>&nbsp;&nbsp;– **Media Download & App Update Download:** Downloaded bytes pass `SHA-256` + byte-length check.<br>&nbsp;&nbsp;– **Voice Upload:** Remains honestly at `upload_accepted` (`partial`) since `/api/v1/voice-models/upload-url` has no remote post-PUT verification endpoint.<br>&nbsp;&nbsp;– **Voice Download (`VoiceModelStore.pullLatestFromR2`):** Verifies `expected_sha256` / `sha256` and `byte_size` from `/api/v1/voice-models/latest` metadata when provided -> `object_verified` (`verified`); if server metadata omits a digest, validates non-empty JSON + `TrainedVoiceModel.fromJson` schema -> `download_parsed_unhashed` (`partial`). |
| **6** | `peer_pull_commit` | `api_pull_received`, `sqlite_committed`, `local_file_committed`, `pull_commit_failed` | **Strict separation of transport vs. SQLite vs. file/model commit:**<br>• `api_pull_received` (`partial`): Pull response decoded from HTTP.<br>• `sqlite_committed` (`verified`): Local **SQLCipher** transaction committed AND `syn_replica_checkpoints` advanced (`BusinessTransactionEngine` `v2_changes` / `v2_snapshot`).<br>• `local_file_committed` (`verified`): Local **file / model / preferences** write completed atomically (`MediaSyncService` image/font file, `VoiceModelStore` model JSON file, `SystemSyncEngine` APK/EXE binary + cached notices/catalog). |

---

## 2. Strict Separation: Sync Operation Status vs. Telemetry Health

- **`SyncOperationStatus`:** `offlinePending`, `inProgress`, `cloudCommitted`, `verifiedEndToEnd`, `partialUnverified`, `held`, `conflict`, `failed`.
  - An offline bill waiting in `syn_replica_commands` (`CP1=verified`, `CP2=verified`, `CP3..CP4=pending`, `CP5=notApplicable`) has `SyncOperationStatus.offlinePending` and `TelemetryHealthStatus.complete` — normal offline operation is **NEVER** reported as a telemetry failure.
- **`TelemetryHealthStatus`:** `complete`, `enqueued`, `degradedLocal`, `degradedApi`, `degradedBoth`.
  - `complete` **ONLY** when `pendingFlushCount == 0` AND `droppedQueueOverflow == 0` AND `sinkFailureCount == 0` AND `truncatedEventCount == 0` AND `apiDegradedResponseCount == 0`.

---

## 3. Immutable Operation Trace Identity vs. Session Trace-Store Isolation (Employee Handoff Safe!)

Revision 3 **strictly separates** immutable operation trace identity from per-user local trace-store access isolation so that when **Employee B logs in on the same device/branch and resumes syncing Employee A's pending offline outbox command**, the **exact same `X-Kallah-Trace-Id`** is preserved while Employee A's private local trace file remains isolated:

1. **Immutable Operation Trace Identity (`operationTraceId`) — NO `userId`!**
   ```dart
   // Stable across offline intervals, ring-buffer evictions, app restarts, retries,
   // AND employee/user switches on the same device/branch!
   final canonicalOpIdentity = jsonEncode(<String>[
     'kallah.trace.op.v1',
     env.name,           // 'dev' | 'tst' | 'prd'
     tenantUid,
     branchUid,
     installationUid,
     recordUid,          // immutable syn_replica_commands.record_uid (operation_id)
   ]);
   final traceId = 'tr-pos-${KallahCrypto.sha256Hex(utf8.encode(canonicalOpIdentity)).substring(0, 24)}';
   ```
   - Length: **31 characters**, matches API regex `^[A-Za-z0-9_.:-]{8,64}$`, zero PII/secrets.
   - **Verified Properties:**
     - Identical before eviction, after evicting >1,000 ring-buffer events, after restart, and across all retries.
     - Identical when **Employee A (`userId=101`)** saves an offline command (`record_uid = op_xyz`) and **Employee B (`userId=102`)** later logs into the same branch/installation and drains the pending outbox — both correlate to the exact same `trace_id` on the API!
     - When Employee B drains Employee A's pending command, Employee B's local trace store records **CP1 = `UNVERIFIED (not_observed_locally)`** and **CP2 = `verified (recovered_from_outbox)`**, then **CP3 (`api_transport`)** and **CP4 (`server_db_commit`)** under that exact same `operationTraceId`!
2. **Current-Session Trace-Store Access Isolation (`sessionStoreScopeHash`) — INCLUDES `userId`!**
   ```dart
   // Unambiguous JSON array prevents delimiter-collision spoofing and isolates local
   // trace files strictly per environment, tenant, branch, device, user, and installation.
   final canonicalSessionScope = jsonEncode(<String>[
     'kallah.trace.store.v1',
     env.name,
     tenantUid,
     branchUid,
     deviceUid,
     userId.toString(),
     installationUid,
   ]);
   final sessionStoreScopeHash24 =
       KallahCrypto.sha256Hex(utf8.encode(canonicalSessionScope)).substring(0, 24);
   // Local file: <envIsolatedDir>/sync_traces/sync_trace_ring_<env>_<sessionStoreScopeHash24>.jsonl
   ```
   - Employee B's Sync Inspector only opens Employee B's scoped ring-buffer file (never reads Employee A's local trace history), while still correlating the resumed outbox command to the exact same server-side `trace_id`!

---

## 4. Cross-Device Correlation Without Changing API Response Contracts

- **API Fact Verified (`eeae347` `v2_changes` L4596–L4605):** `GET /api/v1/sync/v2/changes` returns `sequence` (`change_seq`), `aggregate_kind`, `aggregate_uid`, `base_revision`, `revision`, `branch_uid`, `tenant_uid`, and `aggregate`. It does **NOT** return `origin_operation_uid` or originating device `trace_id` to peer POS devices.
- **Zero Contract Change Rule:** Wave 1C does **NOT** add fields to `v2_changes` or alter any API response contract.
- **Peer-Device Correlation Strategy:**
  1. Peer POS sends its own pull `X-Kallah-Trace-Id` (`tr-pos-<sha256(pull_cycle)>`) on `GET /api/v1/sync/v2/changes` and captures server `X-Request-Id` + `X-Kallah-Trace-Degraded` + `X-Kallah-Trace-Dropped`.
  2. For each pulled change applied locally, Peer POS records:
     - Pull `trace_id` + `request_id` + `change_seq` (`sequence`) + `aggregate_kind` + `aggregate_uid` + `revision`
     - **CP1 (`local_save`):** `UNVERIFIED (origin_device_not_visible)`
     - **CP2 (`outbox_queued`):** `UNVERIFIED (origin_device_not_visible)`
     - **CP3 (`api_transport`):** `verified (response_received)`
     - **CP4 (`server_db_commit`):** `UNVERIFIED (origin_commit_server_side_only)`
     - **CP5 (`r2_transfer`):** `NOT_APPLICABLE`
     - **CP6 (`peer_pull_commit`):** `partial (api_pull_received)` -> `verified (sqlite_committed)` ONLY after SQLCipher apply & `syn_replica_checkpoints` commit!
  3. **End-to-End Operational Join (Server-Side):** Operators join Device A's push (`trace_id`, `operation_id`, `change_seq`, `aggregate_kind`, `aggregate_uid`) with Device B's pull (`trace_id`, `request_id`, `change_seq`, `aggregate_kind`, `aggregate_uid`) using API Wave 1A structured server logs — with zero API contract changes and honest `UNVERIFIED` markers on the peer POS client!

---

## 5. SQLCipher Transaction Boundaries & Singleton Lifecycle (Preserved from Rev 2)

1. **`commit` & `commitInTransaction` Post-Commit Safety:**
   - `commitInTransaction(txn, command, {List<PendingCommitTrace>? postCommitBuffer})` NEVER emits CP1/CP2 inside an open `Transaction`.
   - `commit()`, `enqueueLegacyInventory()`, and `runTracedTransaction()` flush CP1 (`sqlite_committed`) + CP2 (`sqlite_committed`) strictly **after** `database.transaction(...)` resolves cleanly; any exception/rollback discards the entire buffer -> **0** false commit checkpoints!
   - If a legacy outer-transaction caller invokes `commitInTransaction` without `postCommitBuffer`, NO premature CP1/CP2 is emitted; on later outbox drain, `CP1 = UNVERIFIED (not_observed_locally)` and `CP2 = verified (recovered_from_outbox)` are emitted strictly after reading the genuinely committed `PENDING` row.
2. **`MediaSyncService.instance` Singleton Lifecycle:**
   - Symmetric `attachTraceCorrelator(SyncTraceCorrelator)` / `detachTraceCorrelator(SyncTraceCorrelator)` matching `attachSessionProvider` / `detachSessionProvider` (identity-checked, cleared on `detachSessionProvider` / `ControllingEngine.dispose()` / `lib/app.dart` session teardown).
   - Per-call `correlator.matchesSession(session)` guard verifies exact match on `(env, tenantUid, branchUid, deviceUid, userId, installationUid)` before emitting any event or attaching `X-Kallah-Trace-Id`.

---

## 6. Complete Six-Engine Checkpoint Coverage Matrix (Revision 3)

| Sync Domain / Engine | POS File(s) | CP1 (`local_save`) | CP2 (`outbox_queued`) | CP3 (`api_transport`) | CP4 (`server_db_commit`) | CP5 (`r2_transfer`) | CP6 (`peer_pull_commit`) |
|---|---|---|---|---|---|---|---|
| **1. System Sync** | `system_sync/system_sync_engine.dart` | `N/A` | `N/A` | `/devices/system-sync`, `/app-updates/latest` | `N/A` | App update R2 `presign_issued` -> `object_verified` (SHA-256) | `api_pull_received` -> `local_file_committed` (binary/cache) |
| **2a. Business & Financial v2 (Observed Push)** | `business_transaction/{transaction_orchestrator,http_business_replica}.dart` | `verified (sqlite_committed)` (post-commit only) | `verified (sqlite_committed)` (post-commit only) | `POST /sync/v2/commands` | `receipt_applied` / `receipt_duplicate_applied` / `rejected_or_conflict` | `N/A` | `N/A` |
| **2b. Business & Financial v2 (Recovered Outbox / Employee Handoff Push)** | `business_transaction/{transaction_orchestrator,http_business_replica}.dart` | **`UNVERIFIED (not_observed_locally)`** | `verified (recovered_from_outbox)` | `POST /sync/v2/commands` (same deterministic `operationTraceId`!) | `receipt_applied` / `receipt_duplicate_applied` / `rejected_or_conflict` | `N/A` | `N/A` |
| **2c. Business & Financial v2 (Peer Pull / Snapshot)** | `business_transaction/{transaction_orchestrator,http_business_replica}.dart` | **`UNVERIFIED (origin_device_not_visible)`** | **`UNVERIFIED (origin_device_not_visible)`** | `GET /sync/v2/changes`, `GET /sync/v2/snapshot`, `POST /sync/v2/checkpoints` | **`UNVERIFIED (origin_commit_server_side_only)`** (or `report_stored` on `report-issue`) | `N/A` | `api_pull_received` -> `sqlite_committed` (SQLCipher + checkpoint) |
| **3. Infrastructure & Device Commands** | `infrastructure/infrastructure_engine.dart`, `device_data_access/device_data_request_engine.dart` | `N/A` | `N/A` | `/sync[/v2]/capabilities`, `/devices/commands` | `command_result_acked` on `POST .../result` (`N/A` on `GET`) | `N/A` | `N/A` |
| **4a. Media Sync (Upload + Manifest Push)** | `image_process/media_sync_service.dart` | `N/A` | `N/A` | `POST /media/upload-url`, `POST /media/manifest` | **`N/A`** (`POST /media/manifest` persists `manifest.json` in R2, NOT MariaDB!) | `presign_issued` -> `upload_accepted` (R2 PUT 2xx; NOT remote object integrity proof!) + separate `r2_manifest_committed` (`POST /media/manifest` R2 write) | `N/A` |
| **4b. Media Sync (Manifest Pull + Download)** | `image_process/media_sync_service.dart` | `N/A` | `N/A` | `GET /media/manifest`, `POST /media/download-url` | **`N/A`** (read-only R2 manifest) | `presign_issued` -> `object_verified` (R2 GET + SHA-256/byte check) | `api_pull_received` -> `local_file_committed` |
| **5a. Voice Model Sync (Upload)** | `voice_model/voice_model_store.dart` | `N/A` | `N/A` | `POST /voice-models/upload-url` | `N/A` | `presign_issued` -> `upload_accepted` (`partial`; no remote verify endpoint) | `N/A` |
| **5b. Voice Model Sync (Pull)** | `voice_model/voice_model_store.dart` | `N/A` | `N/A` | `GET /voice-models/latest` | **`N/A`** | `presign_issued` -> `object_verified` (if server digest verified) OR `download_parsed_unhashed` (`partial` if no server digest) | `api_pull_received` -> `local_file_committed` (local JSON file) |
| **6. Settings, Policy & Controlling** | `sync/policy/*`, `controlling/controlling_engine.dart` | Via v2 push | Via v2 push | `syncRecord`, `reportRecordSyncIssue` | `report_stored` on `POST /sync/v2/report-issue` | `N/A` | Via v2 pull |

---

## 7. Security, Non-Blocking Bounds & DEV-Only Inspector Access (Preserved from Rev 2)

- **Non-Blocking & Bounded Storage:** O(1) synchronous non-throwing enqueue (`maxQueueLength = 256`), serialized async disk flush outside SQLCipher locks, ring-buffer cap `maxRecords = 1000` / `maxFileBytes = 2 MB` / `maxEventBytes = 2048`. Zero impact on billing or local SQLCipher transactions on overflow/sink error.
- **Strict Sanitization Allowlist:** Structural sync metadata only; blocks/redacts `Authorization`, `Bearer`, `access_token`, `refresh_token`, `PRAGMA key`, `databaseKey`, `sqlcipher`, `password`, `pin`, `otp`, `secret`, `license_key`, `X-Amz-Signature`, `X-Amz-Credential`, raw presigned R2 query strings, 10–15 digit phone numbers, email addresses, and free-text customer/bill payloads.
- **Strictly DEV-Only Inspector Access:** Enabled ONLY when `AppEnvironment.buildEnvironment == KallahDbEnv.dev` unless an existing verified diagnostics permission in the active signed session policy explicitly authorizes it (hidden and disabled on `tst`/`prd`).
