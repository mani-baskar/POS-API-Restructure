# Wave 1C Technical Specification — Persistent Trace Correlation & Six-Checkpoint In-App Sync Inspector

> **Scope:** Design specification for Wave 1C (`App_Kallah_POS` `Dev_v01@478b1aa` aligned with approved `App_api.kallah.in` `Dev_v01@707f5a6` + Wave 1A + Hardening + Wave 1B). **No implementation code has been written yet — awaiting Change Manifest approval.**

---

## 1. Six Independent Traceable Checkpoints

Every sync operation is tracked across **six distinct, non-conflated checkpoints**. Reaching an earlier checkpoint NEVER implies a later checkpoint succeeded:

| # | Checkpoint ID (`SyncCheckpoint`) | Trigger Point (Exact POS/API Boundary) | Explicit Distinction Enforced |
|---|---|---|---|
| **1** | `local_save` | Immediately **after** local SQLCipher business write commits (never inside the SQLCipher lock) | Proves local offline-first persistence succeeded; works 100% offline without internet. |
| **2** | `outbox_queued` | Immediately **after** `syn_replica_commands` row is persisted (`state='PENDING'`, `record_uid`, `local_seq`, `base_revision`) | Distinct from `local_save`; correlates `operation_id` (`record_uid`) <-> `trace_id` across offline intervals and app restarts. |
| **3** | `api_transport` | POS `BackendTransport` / `SystemSyncEngine` / `MediaSyncService` / `VoiceModelStore` sends request with `X-Kallah-Trace-Id` and receives HTTP status + `X-Request-Id` + `X-Kallah-Trace-Dropped` + `X-Kallah-Trace-Degraded` | Proves HTTP round-trip only; explicitly captures network timeouts, 401 token-refresh retries, 409 holds, 410 snapshot resets, and API-side degraded telemetry headers. |
| **4** | `server_db_commit` | Confirmed only when the API returns a verified committed receipt/acknowledgement (`status='APPLIED'` / `duplicate_applied` / committed `change_seq` / `manifest` persisted / `report_id` stored) | Distinct from HTTP `200` on `api_transport` (e.g., partial batch rejection, `CONFLICT`, or `RETRYABLE` in `v2_commands` is NEVER marked `server_db_commit = verified`!). Correlates with API Wave 1A `db_transaction` commit logs via `trace_id` + `operation_id`. |
| **5** | `r2_transfer` | Media Sync (`media_sync_service.dart`), Voice Model Sync (`voice_model_store.dart`), and App Updates (`system_sync_engine.dart`) | **Two explicit sub-stages enforced:**<br>• `presign_issued` (API returned presigned URL only — NEVER sufficient for success!)<br>• `object_verified` (actual R2 PUT/GET completed with HTTP `2xx` + byte-length / SHA-256 integrity check passed). |
| **6** | `peer_pull_commit` | Receiving device pulls changes (`v2_changes` / `v2_snapshot` / `system-sync` / `media/manifest` / `voice-models/latest`) and applies them to local SQLCipher | **Two explicit sub-stages enforced:**<br>• `api_pull_received` (HTTP response decoded only — NEVER sufficient for success!)<br>• `sqlite_committed` (local SQLCipher transaction committed AND `syn_replica_checkpoints` advanced without rollback). |

---

## 2. Coverage Matrix Across All Six Existing POS Sync Engines & Domains

| Sync Domain / Engine | POS Engine File(s) | Checkpoints Emitted | Persistent Correlation Key(s) |
|---|---|---|---|
| **1. System Sync** | `system_sync/system_sync_engine.dart` | CP3 (`api_transport` on `/devices/system-sync`, `/app-updates/latest`), CP5 (`r2_transfer`: `presign_issued` -> `object_verified` APK/EXE SHA-256), CP6 (`peer_pull_commit`: catalog/policy cache committed) | `trace_id`, `request_id`, `catalog_revision`, `release_version` |
| **2. Business & Financial v2 Sync** | `business_transaction/{http_business_replica,transaction_orchestrator}.dart` | CP1 (`local_save`), CP2 (`outbox_queued`), CP3 (`api_transport` on all 7 `/sync/v2/*` endpoints), CP4 (`server_db_commit` per command receipt), CP6 (`peer_pull_commit`: `api_pull_received` -> `sqlite_committed`) | `trace_id`, `operation_id` (`record_uid`), `request_id`, `aggregate_kind`, `aggregate_uid`, `change_seq`, `attempt_no` |
| **3. Infrastructure & Device Commands** | `infrastructure/infrastructure_engine.dart`, `device_data_access/device_data_request_engine.dart` | CP3 (`api_transport` on `/sync[/v2]/capabilities`, `/devices/commands`, `/devices/commands/<uid>/result`), CP4 (`server_db_commit` on command result ack) | `trace_id`, `request_id`, `command_uid`, `installation_uid` |
| **4. Media Sync (Images & Receipt Fonts)** | `image_process/media_sync_service.dart` | CP3 (`api_transport` on `/media/*`), CP4 (`server_db_commit` on `/media/manifest`), CP5 (`r2_transfer`: `presign_issued` -> `object_verified`), CP6 (`peer_pull_commit`: local media file + manifest committed) | `trace_id`, `request_id`, `media_uid`, `sha256_prefix` (12 chars) |
| **5. Voice Model Sync** | `voice_model/voice_model_store.dart` | CP3 (`api_transport` on `/voice-models/*`), CP5 (`r2_transfer`: `presign_issued` -> `object_verified`), CP6 (`peer_pull_commit`: local model version committed) | `trace_id`, `request_id`, `model_version`, `sha256_prefix` (12 chars) |
| **6. Settings, Policy & Controlling** | `sync/policy/*`, `controlling/controlling_engine.dart` | CP1–CP6 orchestration + `syncRecord` guard/exception reasons (`c3357a4`) + `reportRecordSyncIssue` (`report-issue`) correlation | `trace_id`, `operation_id`, `policy_revision`, `domain`, `aggregate_uid` |

---

## 3. Persistent Correlation Across Retries, App Restarts & Peer Pull

1. **Zero SQLCipher Migration Risk:**
   - Existing `AppDatabase` (`DatabaseTables.version`), `syn_replica_commands`, `syn_replica_checkpoints`, `syn_replica_identity`, and `sys_policy_leases` are **NOT altered**.
   - Local trace correlation is persisted in a dedicated, **environment-scoped, non-blocking ring-buffer file** (`sync_trace_ring_<env>_<scopeHash>.jsonl`) stored inside `AppEnvironment.documentsDirectory()` (or app support dir on DEV/TST Windows), where `<scopeHash>` is the first 16 hex chars of `SHA-256(env + tenantUid + branchUid + installationUid)`.
   - Switching environments (`dev` / `tst` / `prd`) or accounts/branches immediately binds a separate ring-buffer file; zero cross-environment or cross-tenant data mixing is possible.
2. **Survival Across App Restarts & Offline Retries:**
   - When `BusinessTransactionEngine.commit` persists an outbox command (`record_uid = op_123`), `SyncTraceCorrelator` mints (or retrieves) a stable `trace_id` (`tr-pos-<24_hex>`) mapped to `operation_id = op_123` and enqueues CP1 (`local_save`) + CP2 (`outbox_queued`) asynchronously.
   - If the app restarts while offline, `SyncTraceStore.loadIndex()` reconstructs the in-memory `operation_id -> trace_id` and `aggregate_key -> latest trace_id` maps from the bounded JSONL ring buffer on startup (with fallback to a deterministic `tr-pos-op-<sha256(record_uid)[0:20]>` if the original ring-buffer entry was evicted by rotation!).
   - On retry #2, #3, ..., `SyncTraceCorrelator` sends the **same `X-Kallah-Trace-Id`** with incremented `attempt_no`, linking every HTTP retry and final server DB commit to the exact original offline save!
   - On a peer device pulling `change_seq`, `SyncTraceCorrelator` correlates the pulled `aggregate_kind + aggregate_uid + record_uid + change_seq` with the pull request's `X-Kallah-Trace-Id` and emits CP6 (`api_pull_received` -> `sqlite_committed`).

---

## 4. Non-Blocking Guarantee, Memory/Disk Bounds & Honest Degraded Telemetry

1. **Never Blocks Billing or Local SQLCipher:**
   - `SyncTraceCorrelator.record(...)` is synchronous, O(1), non-throwing (`try/catch` isolated), and ONLY pushes a sanitized immutable `SyncTraceEvent` onto an in-memory bounded queue (`maxQueueLength = 256`).
   - Disk flush runs strictly asynchronously on a single serialized microtask/isolate-safe writer **outside** all SQLCipher transactions. Any disk I/O error increments `sinkFailureCount` and NEVER propagates to callers.
2. **Strict Memory & Disk Caps:**
   - In-memory index cap: `maxOperationsInMemory = 500`, `maxEventsPerOperation = 24`.
   - On-disk ring-buffer cap: `maxFileBytes = 2 * 1024 * 1024` (2 MB) with atomic temp-file compaction retaining the newest `1,000` sanitized events.
   - Per-event serialized byte cap: `maxEventBytes = 2048` (oversized detail maps are deterministically truncated and flagged `DEGRADED_EVENT_TRUNCATED`).
3. **Explicit Degraded Telemetry Accounting (Zero False Success):**
   - `TelemetryHealthSnapshot` tracks:
     - `eventsEnqueued`
     - `eventsPersisted`
     - `pendingFlushCount`
     - `droppedQueueOverflow`
     - `sinkFailureCount`
     - `truncatedEventCount`
     - `apiDegradedResponseCount` (from `X-Kallah-Trace-Dropped` / `X-Kallah-Trace-Degraded`)
   - Telemetry status is `COMPLETE` **only** when `pendingFlushCount == 0` AND all degradation counters == `0`. Otherwise the inspector prominently renders **`TELEMETRY DEGRADED / INCOMPLETE`** with exact counts and reasons — never claiming full verification when events were dropped or failed to persist.

---

## 5. Security & Sensitive Data Sanitization (`sync_trace_sanitizer.dart`)

- **Strict Field Allowlist:** Only structural sync metadata is accepted (`trace_id`, `operation_id`, `request_id`, `domain`, `checkpoint`, `sub_stage`, `status`, `attempt_no`, `http_status`, `duration_ms`, `route_template`, `aggregate_kind`, `aggregate_uid_short`, `change_seq`, `reason_code`, `env`, `degraded_reasons`, `ts_ms`).
- **Explicit Redaction / Rejection Patterns:**
  - Never accepts or logs `Authorization`, `Bearer`, `refresh_token`, `access_token`, `PRAGMA key`, `databaseKey`, `sqlcipher`, `password`, `pin`, `otp`, `secret`, `license_key`, `X-Amz-Signature`, `X-Amz-Credential`, raw presigned R2 URLs (only normalized host + path prefix without query string!), customer phone numbers (10–15 digits), email addresses, or bill/customer free-text payloads.
  - Route paths are normalized to template form (`/api/v1/sync/v2/commands`, `/api/v1/devices/commands/<uid>/result`) before storage.

---

## 6. Six-Checkpoint In-App Sync Inspector UI (`sync_inspector_view.dart`)

- **Non-Intrusive Entry Point:** Added as a clean **"Sync Inspector"** action/section inside existing `lib/features/administration/backup_sync_page.dart` (preserving all existing Encrypted Local Backups, Safe Restore Preview, Business Sync Queue & Checkpoints, Retry Sync, and Sync Conflict Review sections untouched!).
- **Environment & Access Gate:**
  - Enabled by default on `KallahDbEnv.dev` (`AppEnvironment.buildEnvironment == KallahDbEnv.dev`).
  - On non-DEV builds, hidden unless explicitly permitted by authorized admin diagnostics policy; strictly **read-only** (never mutates SQLCipher tables, activation state, or outbox rows).
- **What the Inspector Displays:**
  1. **Telemetry Health Banner:** Live `COMPLETE` vs. `DEGRADED / INCOMPLETE` indicator with exact queue, persisted, dropped, sink-failure, and API-degraded counters.
  2. **Environment & Scope Strip:** Current `env` (`dev`), `installation_uid` (short prefix), pending outbox count (`syn_replica_commands`), and active sync hold (if any).
  3. **Filter & Search Bar:** Filter by `trace_id`, `operation_id`, sync domain (`System`, `Business/Financial`, `Infrastructure`, `Media`, `Voice`, `Settings`), or status (`Verified`, `In Progress`, `Failed`, `Degraded`).
  4. **Six-Checkpoint Timeline Cards:** Each tracked operation shows all 6 checkpoints with distinct icons/badges:
     - `1. Local Save` -> `2. Outbox` -> `3. API Transport (HTTP + Request ID)` -> `4. Server DB Commit` -> `5. R2 Transfer (Presign vs. Verified)` -> `6. Peer Pull (Received vs. SQLite Committed)`
  5. **One-Tap Sanitized Copy:** Copies a pre-sanitized JSON trace summary (`trace_id`, `operation_id`, `request_id`, checkpoint timeline, `reason_code`, `telemetry_health`) for instant cross-lookup against API Wave 1A logs — zero credentials, tokens, or customer PII.
