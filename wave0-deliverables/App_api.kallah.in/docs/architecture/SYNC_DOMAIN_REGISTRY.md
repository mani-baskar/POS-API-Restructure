# KALLAH API (`Dev_v01`) — Sync Domain Registry & Trace Coverage Matrix

> **Repository:** `dnatechy/App_api.kallah.in`  
> **Branch Scope:** `Dev_v01` ONLY  
> **Baseline Commit SHA:** `86d080a829dd0024b361fcb5b51fe814a0749b91` (`2026-12-11 21:31:04 +0530`)  
> **Contract Version:** `V2_CONTRACT_VERSION = 2` (`V2_SCHEMA_MIN = 7`, `V2_SCHEMA_MAX = 11`, `V2_FILTER_VERSION = 1`, `V2_MAX_COMMANDS = 20`, `V2_MAX_CHANGES = 50`, `V2_MAX_SNAPSHOT_ITEMS = 5000`)

---

## 1. ACTUAL EXISTING Sync Engines & Pathways (`Dev_v01@86d080a`)

All six sync engine categories currently exist across **five separate API modules**:

| Sync Engine Category | Actual API Module(s) | Existing Endpoints (Unchanged) | Backing Tables / Storage | Current Traceability Status |
|---|---|---|---|---|
| **1. System Sync** | `devices` (`system_sync.py`, `service.py`) | `GET /api/v1/devices/system-sync`, `/devices/status`, `/devices/activate`, `/devices/activation-check`, `/devices/secret-access/*` | Device registration, policy/entitlement tables, `ops_device_commands` | `g.request_id` only; no persistent trace correlation |
| **2. Business Transaction Sync (v2)** | `sync` (`service.py`, `business/module_graphs.py`, `business/customers.py`) | `GET /api/v1/sync/v2/capabilities`, `POST /sync/v2/commands`, `GET /sync/v2/changes`, `POST /sync/v2/checkpoints`, `GET /sync/v2/snapshot`, `POST /sync/v2/record-check` | `ops_replica_log`, `syn_replica_identity`, `syn_replica_checkpoints`, `org_tenants` (`replica_epoch`, `replica_floor_seq`, `replica_head_seq`) + canonical business tables | Idempotent `record_uid` (`operation_uid`) exists in DB, but no unified trace log or DB tx hook |
| **3. Financial Sync (Canonical Graph inside v2 + Legacy Phase 1)** | `sync` (`service.py` lines 2653–4303), `phase1`, `business_counter` | `POST /api/v1/sync/v2/commands`, `POST /sync/v2/record-check`, `GET /sync/operational/sales/changes`, `/api/v1/phase1/*` | Canonical sales, payments, cash register, returns, credit obligation tables + `ops_replica_log` | Atomic SQLAlchemy tx exists; no structured commit/rollback/rejection stage trace |
| **4. Settings & Regional Sync** | `sync` (`_v2_apply_branch_settings`, `_v2_apply_regional_name`), `devices` (`REPLICABLE_BRANCH_SETTING_KEYS`) | `POST /api/v1/sync/v2/commands`, `GET /sync/v2/changes`, `GET /devices/system-sync` | `ops_branch_settings`, regional names table (`20261208_regional_names.sql`) | Replicable key allowlist exists; Defect #2 affects POS print-settings enqueueing |
| **5. Media & Voice Sync (R2)** | `media_sync` (`service.py`), `voice_models` (`service.py`) | `POST /api/v1/media/upload-url`, `POST/GET /media/manifest`, `POST /media/download-url`, `GET /media/catalog/search`, `/voice-models/*` | Media manifest tables + Cloudflare R2 (`kallah-dev`) | No R2 presign/upload/download trace checkpoints |
| **6. Infrastructure & Operational Read Sync** | `sync` (`operational.py`, `dashboard_sources.py`, `module_sources.py`, `sales_changes.py`), `sync` (v1 legacy), `app_updates` | `GET /sync/operational/policy`, `/policy-v2`, `/lease`, `/dashboard/<kind>`, `/customers/<mode>`, `/entities/<domain>`, `/sync/bootstrap`, `/sync/push`, `/sync/pull`, `/app-updates/latest` | Policy leases, `ops_sync_operations` (v1), R2 app-update manifests (`kallah-dev`) | No trace correlation linking lease/policy/update checks to sync failures |

---

## 2. ACTUAL EXISTING v2 Domain Registry (All 30 Enabled Domains Verified)

### A. Core Operational Domains (3)
- `customer` — Customer directory & canonical profile sync
- `branch_settings` — Replicable branch settings (`ops_branch_settings`, gated by `REPLICABLE_BRANCH_SETTING_KEYS`, including `inventory.print_categories`, `inventory.product_print_rules`, `ext.feature_config`)
- `work_items` — Shared branch maintenance/work queue items

### B. Inventory Domains (`V2_INVENTORY_DOMAINS` — 8)
- `inv_unit` — Units of measure
- `inv_category` — Product categories
- `inv_product` — Catalog products
- `inv_branch_item` — Branch-scoped item pricing/configuration
- `inv_stock_movement` — Stock ledger adjustments & movements (with row lock)
- `inv_unit_conversion` — Unit conversion factors
- `inv_stock_reservation` — Reserved stock balances
- `inv_stock_cost` — Stock costing records

### C. Business & Financial Module Domains (`V2_MODULE_DOMAINS` — 15)
- **Financial Graph Domains:** `sales_document`, `order_document`, `purchase_document`, `return_document`, `cash_register`, `credit_obligation`, `expense_entry`
- **Supplier & CRM Domains:** `supplier`, `supplier_catalog`, `crm_group`, `crm_engagement`
- **Branch Operations & Reporting Domains:** `staff_hr`, `branch_ops`, `asset_ops`, `report_def`

### D. Regional Name Domains (`V2_REGIONAL_NAME_DOMAINS` — 4, Parent-Scoped)
- `regional_name_product` (parent: `inv_product`)
- `regional_name_category` (parent: `inv_category`)
- `regional_name_customer` (parent: `customer`)
- `regional_name_supplier` (parent: `supplier`)

> **Total Verified v2 Sync Domains:** `3 + 8 + 15 + 4 = 30` domains, mapped across `18` page stream filters in `V2_PAGE_DOMAINS` (`customers`, `people`, `suppliers`, `sales`, `orders`, `purchase`, `returns`, `cash`, `credit`, `credit_dues`, `expenses`, `employees`, `branches`, `assets`, `reports`, `dashboard`, `administration`, `inventory`).

---

## 3. Persistent Correlation Keys (Already Persisted — Zero DDL Needed for Wave 1A)

To correlate retries, app restarts, and peer-device pulls durably without breaking MariaDB schema parity:

| Correlation Key | POS Persistent Store (SQLCipher) | API Persistent Store (MariaDB `dnatechy_kallah`) | Lifecycle Role |
|---|---|---|---|
| `operation_uid` | `syn_replica_commands.record_uid` | `ops_replica_log.record_uid` (v2) / `ops_sync_operations.operation_id` (v1) | Survives retries, app restarts, and duplicate replays; primary durable correlation anchor |
| `installation_uid` + `local_seq` | `syn_replica_commands.(installation_uid, local_seq)` | `ops_replica_log.(installation_uid, local_seq)` | Guarantees per-device ordering and idempotency conflict detection |
| `aggregate_kind` + `aggregate_uid` | `syn_replica_commands.(aggregate_kind, aggregate_uid)` | `ops_replica_log.(aggregate_kind, aggregate_uid)` | Links every entity mutation (e.g., sale bill, customer, product) across devices |
| `change_seq` + `result_revision` | `syn_replica_checkpoints.applied_seq` & `syn_replica_identity.server_revision` | `ops_replica_log.(change_seq, result_revision)` | Links committed server writes directly to **Peer-Device Pull** (`GET /sync/v2/changes`) |
| `X-Kallah-Trace-Id` *(Proposed Wave 1A)* | Generated per sync batch/action; echoed in HTTP headers | Read/minted in `before_request`, echoed in `after_request` header, logged with `operation_uid` | Links individual HTTP attempts, DB commit/rollback events, and R2 operations |

---

## 4. Known Existing Sync Defects (Scheduled for Separately Approved Wave 1D Patches)

| Defect ID | Affected Engine / Domain | Verified Code Location | Root Cause Summary | Wave |
|---|---|---|---|---|
| **DEF-SYNC-01** | Financial Sync (`sales_document`) | POS `lib/features/sales/sales_service.dart` (`voidPostedBill`) ↔ API `app/modules/sync/service.py` (financial-graph guard) | `voidPostedBill` sends financial soft-delete tombstones that the API financial-graph guard currently rejects. | Wave 1D (Separate Patch #1) |
| **DEF-SYNC-02** | Settings Sync (`branch_settings`) | POS `lib/core/common/feature_json_store.dart` (lines 74, 85, 101) ↔ API `app/modules/devices/system_sync.py` | Uses `inventory.products.update` (missing from `InventoryFunctionKeys`) and catches offline/write failure by marking local `sync_status = 'SYNCED'` without enqueuing an outbox command. | Wave 1D (Separate Patch #2) |

---

## 5. PROPOSED TARGET 6-Checkpoint Trace Coverage Matrix (Not Yet Applied)

| Sync Engine / Domain Group | 1. Local Save (POS) | 2. Outbox (POS) | 3. API Transport (POS+API) | 4. DB Commit / Rollback (API) | 5. R2 Operation (API+POS) | 6. Peer-Device Pull (API+POS) |
|---|---|---|---|---|---|---|
| **System Sync** (activation, status, policy, device commands) | Local policy/device state save | Device ack / secret request | `X-Kallah-Trace-Id` on `/devices/*` | SQLAlchemy begin/commit/rollback | N/A | Policy/command refresh on peer |
| **Business Transaction Sync** (Inventory, Customers, Suppliers, CRM, Ops) | Atomic SQLCipher write | `syn_replica_commands` enqueue/retry | `X-Kallah-Trace-Id` on `/sync/v2/*` | `ops_replica_log` commit/rollback + `operation_uid` | N/A | `/sync/v2/changes` + `change_seq` + checkpoint |
| **Financial Sync** (Sales, Payments, Cash, Returns, Credit, Purchases) | Atomic SQLCipher financial tx | `syn_replica_commands` + `request_hash` | `X-Kallah-Trace-Id` on `/sync/v2/commands` & `/record-check` | Atomic financial graph commit/rollback + guard reject reason | N/A | Peer `/sync/v2/changes` + `/sync/v2/record-check` parity |
| **Settings & Regional Sync** (`branch_settings`, regional names) | Atomic SQLCipher setting/name write | `syn_replica_commands` enqueue/retry | `X-Kallah-Trace-Id` + `X-Kallah-Regional-Names` | `ops_branch_settings` / regional table commit/rollback | N/A | Peer `/sync/v2/changes` + `/devices/system-sync` |
| **Media & Voice Sync** (product images, logos, receipt fonts, voice) | Local file/manifest metadata save | Media sync queue state | `X-Kallah-Trace-Id` on `/media/*` & `/voice-models/*` | Media manifest DB commit/rollback | `kallah-dev` presign PUT/GET + upload/download verify | Peer manifest fetch + R2 download verify |
| **Infrastructure Sync** (leases, capabilities, v1 legacy, app updates) | Local lease/cache persistence | v1 ops / lease renewal | `X-Kallah-Trace-Id` on `/sync/operational/*`, `/sync/*`, `/app-updates/*` | Read/write tx hook | `kallah-dev` update manifest & installer presign | Peer capability/lease/update verification |
