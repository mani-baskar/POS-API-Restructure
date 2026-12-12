# KALLAH API (`Dev_v01`) — Sync Domain Registry & Trace Coverage Matrix

> **Repository:** `dnatechy/App_api.kallah.in`  
> **Branch Scope:** `Dev_v01` ONLY  
> **Baseline Commit SHA:** `86d080a829dd0024b361fcb5b51fe814a0749b91` (`2026-12-11 21:31:04 +0530`)  
> **Paired POS Baseline:** `mani-baskar/App_Kallah_POS` @ `Dev_v01` (`657d031d185d3608e74cf4e13cfba7fe02b98a8c`)  
> **Contract Version:** `V2_CONTRACT_VERSION = 2` (`V2_SCHEMA_MIN = 7`, `V2_SCHEMA_MAX = 11`, `V2_FILTER_VERSION = 1`, `V2_MAX_COMMANDS = 20`, `V2_MAX_CHANGES = 50`, `V2_MAX_SNAPSHOT_ITEMS = 5000`)

---

## 1. ACTUAL EXISTING Sync Engines & Pathways (`Dev_v01@86d080a`)

All six sync engine categories currently exist across **five separate API modules**:

| Sync Engine Category | Actual API Module(s) | Existing Endpoints (Unchanged) | Backing Tables / Storage | Current Traceability Status |
|---|---|---|---|---|
| **1. System Sync** | `devices` (`system_sync.py`, `service.py`) | `GET /api/v1/devices/system-sync`, `/devices/status`, `/devices/activate`, `/devices/activation-check`, `/devices/secret-access/*` | Device registration, policy/entitlement tables, `ops_device_commands` | `g.request_id` only; no persistent trace correlation |
| **2. Business Transaction Sync (v2)** | `sync` (`service.py`, `business/module_graphs.py`, `business/customers.py`) | `GET /api/v1/sync/v2/capabilities`, `POST /sync/v2/commands`, `GET /sync/v2/changes`, `POST /sync/v2/checkpoints`, `GET /sync/v2/snapshot`, `POST /sync/v2/record-check` | `ops_replica_log`, `syn_replica_identity`, `syn_replica_checkpoints`, `org_tenants` (`replica_epoch`, `replica_floor_seq`, `replica_head_seq`) + canonical business tables | Idempotent `record_uid` (`operation_uid`) exists in DB, but no unified trace log, post-commit verification, or per-operation scope |
| **3. Financial Sync (Canonical Graph inside v2 + Legacy Phase 1)** | `sync` (`service.py` lines 2653–4303), `phase1`, `business_counter` | `POST /api/v1/sync/v2/commands`, `POST /sync/v2/record-check`, `GET /sync/operational/sales/changes`, `/api/v1/phase1/*` | Canonical sales, payments, cash register, returns, credit obligation tables + `ops_replica_log` | Atomic SQLAlchemy tx exists; no post-commit confirmation / rollback / guard-rejection trace |
| **4. Settings & Regional Sync** | `sync` (`_v2_apply_branch_settings`, `_v2_apply_regional_name`), `devices` (`REPLICABLE_BRANCH_SETTING_KEYS`) | `POST /api/v1/sync/v2/commands`, `GET /sync/v2/changes`, `GET /devices/system-sync` | `ops_branch_settings`, regional names table (`20261208_regional_names.sql`) | Replicable key allowlist exists; Defect `DEF-SYNC-02` affects POS print-settings enqueueing |
| **5. Media & Voice Sync (R2)** | `media_sync` (`service.py`), `voice_models` (`service.py`) | `POST /api/v1/media/upload-url`, `POST/GET /media/manifest`, `POST /media/download-url`, `GET /media/catalog/search`, `/voice-models/*` | Media manifest tables + Cloudflare R2 (`kallah-dev`) | No separation between presign issuance vs. object verification in trace logs |
| **6. Infrastructure & Operational Read Sync** | `sync` (`operational.py`, `dashboard_sources.py`, `module_sources.py`, `sales_changes.py`), `sync` (v1 legacy), `app_updates` | `GET /sync/operational/policy`, `/policy-v2`, `/lease`, `/dashboard/<kind>`, `/customers/<mode>`, `/entities/<domain>`, `/sync/bootstrap`, `/sync/push`, `/sync/pull`, `/app-updates/latest` | Policy leases, `ops_sync_operations` (v1), R2 app-update manifests (`kallah-dev`) | No trace correlation linking lease/policy/update checks to sync failures |

---

## 2. ACTUAL EXISTING v2 Domain Registry (All 30 Enabled Domains Verified)

### A. Core Operational Domains (3)
- `customer` — Customer directory & canonical profile sync
- `branch_settings` — Replicable branch settings (`ops_branch_settings`, gated by `REPLICABLE_BRANCH_SETTING_KEYS`, including `inventory.print_categories`, `inventory.product_print_rules`, `ext.feature_config`)
- `work_items` — Shared branch maintenance/work queue items

### B. Inventory Domains (`V2_INVENTORY_DOMAINS` — 8)
- `inv_unit`, `inv_category`, `inv_product`, `inv_branch_item`, `inv_stock_movement`, `inv_unit_conversion`, `inv_stock_reservation`, `inv_stock_cost`

### C. Business & Financial Module Domains (`V2_MODULE_DOMAINS` — 15)
- **Financial Graph Domains:** `sales_document`, `order_document`, `purchase_document`, `return_document`, `cash_register`, `credit_obligation`, `expense_entry`
- **Supplier & CRM Domains:** `supplier`, `supplier_catalog`, `crm_group`, `crm_engagement`
- **Branch Operations & Reporting Domains:** `staff_hr`, `branch_ops`, `asset_ops`, `report_def`

### D. Regional Name Domains (`V2_REGIONAL_NAME_DOMAINS` — 4, Parent-Scoped)
- `regional_name_product` (parent: `inv_product`)
- `regional_name_category` (parent: `inv_category`)
- `regional_name_customer` (parent: `customer`)
- `regional_name_supplier` (parent: `supplier`)

> **Total Verified v2 Sync Domains:** `3 + 8 + 15 + 4 = 30` domains across `18` page streams in `V2_PAGE_DOMAINS`.

---

## 3. Persistent Operation Correlation Contract (Zero DDL Required for Wave 1A)

Multi-operation batches (up to `20` commands per `POST /sync/v2/commands` or `POST /sync/push`), retries, replays, app restarts, and concurrent transactions MUST maintain **independent per-operation correlation** via `ContextVar` + SQLAlchemy `Connection.info` (never a single shared mutable attribute on Flask `g`):

| Correlation Key | POS Persistent Store (SQLCipher) | API Persistent Store (MariaDB `dnatechy_kallah`) | Lifecycle Role |
|---|---|---|---|
| `operation_uid` | `syn_replica_commands.record_uid` | `ops_replica_log.record_uid` (v2) / `ops_sync_operations.operation_id` (v1) | Durable anchor surviving retries, duplicate replays (`REPLAYED` vs `APPLIED`), and app restarts |
| `installation_uid` + `local_seq` | `syn_replica_commands.(installation_uid, local_seq)` | `ops_replica_log.(installation_uid, local_seq)` | Per-device monotonic ordering and idempotency conflict detection |
| `aggregate_kind` + `aggregate_uid` | `syn_replica_commands.(aggregate_kind, aggregate_uid)` | `ops_replica_log.(aggregate_kind, aggregate_uid)` | Entity-level tracking across devices (e.g., bill, payment, customer, product) |
| `change_seq` + `result_revision` | `syn_replica_checkpoints.applied_seq` & `syn_replica_identity.server_revision` | `ops_replica_log.(change_seq, result_revision)` | Links committed writes to `peer_pull_served` and `peer_checkpoint_confirmed` |
| `X-Kallah-Trace-Id` *(Proposed Wave 1A)* | Generated per sync batch/action; echoed in HTTP headers | Read/minted in `before_request`, echoed in `after_request` header, bound to each per-operation scope | Correlates a specific HTTP attempt with each independent operation inside the batch |

---

## 4. Known Existing Sync Defects (Scheduled for Separately Approved Wave 1D Patches)

| Defect ID | Affected Engine / Domain | Verified Code Location | Root Cause Summary | Wave |
|---|---|---|---|---|
| **DEF-SYNC-01** | Financial Sync (`sales_document`) | POS `lib/features/sales/sales_service.dart` (`voidPostedBill`) ↔ API `app/modules/sync/service.py` (financial-graph guard) | `voidPostedBill` sends financial soft-delete tombstones that the API financial-graph guard currently rejects. | Wave 1D (Separate Patch #1) |
| **DEF-SYNC-02** | Settings Sync (`branch_settings`) | POS `lib/core/common/feature_json_store.dart` (lines 74, 85, 101) ↔ API `app/modules/devices/system_sync.py` | Uses `inventory.products.update` (missing from `InventoryFunctionKeys`) and catches offline/write failure by marking local `sync_status = 'SYNCED'` without enqueuing an outbox command. | Wave 1D (Separate Patch #2) |

---

## 5. PROPOSED TARGET Precision Checkpoint & Failure-Truth Matrix (Not Yet Applied)

Every checkpoint distinguishes **attempted/issued** states from **actually committed/verified** states, and **explicitly handles dropped diagnostic events**:

| Checkpoint | Exact Semantic Guarantee (Strict Truth Rule) |
|---|---|
| **1. Local Save (POS)** | Recorded only after atomic SQLCipher local write transaction succeeds. |
| **2. Outbox (POS)** | Recorded only after `syn_replica_commands` row (`operation_uid`, `local_seq`, `request_hash`) is durably committed in SQLCipher. |
| **3. API Transport (POS+API)** | Records HTTP method, route, status code, duration, `X-Kallah-Trace-Id`, and `X-Request-ID`. Does NOT imply DB commit or peer delivery. |
| **4. DB Transaction Commit / Rollback (API)** | `db_commit_confirmed` is emitted **ONLY AFTER** the underlying DBAPI commit returns cleanly without exception; otherwise `db_commit_failed` or `db_rollback` is emitted with per-operation `operation_uid` + `attempt_outcome` (`APPLIED`, `REPLAYED`, `REJECTED`, `CONFLICT`, `ROLLED_BACK`). |
| **5. R2 Operations (Separated into 3 Sub-Stages)** | **5a. `r2_presign_issued`** (API issued presigned URL — does NOT prove transfer) · **5b. `r2_object_verified`** (API confirmed object existence/ETag/SHA-256 in `kallah-dev`) · **5c. `r2_transfer_verified`** (POS verified actual HTTP PUT upload or GET download + checksum, Wave 1C). |
| **6. Peer-Device Pull (Separated into 3 Sub-Stages)** | **6a. `peer_pull_served`** (API `v2_changes` served rows with `origin_operation_uid` + `change_seq` — does NOT prove peer write) · **6b. `peer_sqlite_committed`** (Peer POS atomically committed rows into SQLCipher, Wave 1C) · **6c. `peer_checkpoint_confirmed`** (Peer POS posted `applied_seq >= change_seq` to `POST /sync/v2/checkpoints` and API DB commit succeeded). |
| **Dropped-Event Safety Rule** | If the bounded async trace queue drops events, API emits `trace_telemetry_degraded` + `X-Kallah-Trace-Dropped` header and POS Sync Inspector marks the trace **`TELEMETRY_INCOMPLETE`**. Missing or dropped diagnostic events MUST **never** be interpreted as sync success; durable DB/receipt/checkpoint truth always governs sync state. |

### Target Sync-Engine Coverage Matrix (All 6 Engines)

| Sync Engine / Domain Group | 1. Local Save | 2. Outbox | 3. API Transport | 4. Post-Commit DB | 5a/b/c. R2 Presign vs Verify | 6a/b/c. Pull Served vs SQLite Commit vs Checkpoint |
|---|---|---|---|---|---|---|
| **System Sync** (`/devices/*`) | POS policy/device save | Device ack / secret req | `X-Kallah-Trace-Id` | Post-commit / rollback | N/A | Policy/command refresh + local commit |
| **Business Transaction Sync** (Inventory, Customers, Suppliers, CRM, Ops) | Atomic SQLCipher write | `syn_replica_commands` | `X-Kallah-Trace-Id` | Per-op `ops_replica_log` post-commit | N/A | `peer_pull_served` → `peer_sqlite_committed` → `peer_checkpoint_confirmed` |
| **Financial Sync** (Sales, Payments, Cash, Returns, Credit, Purchases, Phase 1) | Atomic SQLCipher financial tx | `syn_replica_commands` + `request_hash` | `X-Kallah-Trace-Id` | Per-op atomic graph post-commit / guard reject | N/A | `peer_pull_served` → `peer_sqlite_committed` → `peer_checkpoint_confirmed` + `/record-check` |
| **Settings & Regional Sync** (`branch_settings`, 4 regional domains) | Atomic SQLCipher write | `syn_replica_commands` | `X-Kallah-Trace-Id` | Per-op post-commit | N/A | `peer_pull_served` → `peer_sqlite_committed` → `peer_checkpoint_confirmed` |
| **Media & Voice Sync** (`/media/*`, `/voice-models/*`) | Local metadata save | Media queue state | `X-Kallah-Trace-Id` | Manifest post-commit | `r2_presign_issued` vs `r2_object_verified` vs `r2_transfer_verified` | Peer manifest pull → R2 download verify → local commit |
| **Infrastructure Sync** (`/sync/operational/*`, legacy v1 `/sync/*`, `/app-updates/*`) | Local lease/cache save | v1 ops / lease renewal | `X-Kallah-Trace-Id` | Per-op post-commit | `r2_object_verified` + `r2_presign_issued` (`app_updates`) | Peer lease/capability/update verification |
