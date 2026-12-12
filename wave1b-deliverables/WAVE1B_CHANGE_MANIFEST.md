# Wave 1B Change Manifest — Incremental Sync Monolith Modularization (`App_api.kallah.in` — `Dev_v01`)

> **APPROVAL GATE:** This document is a **pre-execution Change Manifest**. **Zero** Wave 1B structural files have been created or modified in the API codebase yet. Structural extraction will begin **only after** independent review (>95%) and explicit owner approval of this manifest.
>
> **Strict Guarantees Preserved:**
> - **Branch & Scope:** Exclusively `Dev_v01` (staged strictly inside `wave1b-deliverables/` of `POS-API-Restructure`; original `App_api.kallah.in` and `App_Kallah_POS` remain strictly read-only).
> - **Zero External Behavior Change:** 100% of existing API URLs (`168` on `ff5d692` / `169` on `707f5a6`), HTTP methods, JSON response envelopes, error codes, auth/RBAC checks, Admin compatibility, SQLCipher/offline-first compatibility, DEV/TST/PRD isolation, DB schema, and R2 contracts remain byte-for-byte preserved.
> - **Zero Import Breakage:** `app/modules/sync/service.py` becomes a thin, explicitly verified **compatibility facade** re-exporting every public and test-imported symbol, with dynamic `get_engine()` indirection so existing unit tests that monkeypatch `app.modules.sync.service.get_engine` continue working without modification.
> - **Zero DB / R2 / Hosting / Shared Config Changes:** No DDL, no migrations, no `.env` edits, no `Hosting_v01` / `Test_v01` / `Tst_v01` / `Prd_v01` / `prd_v01` / `Publish` edits.

---

## 1. Current Sync Monolith Inventory (`app/modules/sync/`)

Measured on `App_api.kallah.in@ff5d692` (with delta to `707f5a6` noted explicitly):

| Existing File | Lines (`ff5d692`) | Top-Level Defs | Current Responsibility |
|---|---:|---:|---|
| `app/modules/sync/__init__.py` | 1 | 0 | Package marker |
| `app/modules/sync/routes.py` | 190 (+19 in `707f5a6`) | 17 (+1 `report-issue` in `707f5a6`) | All 17/18 `/api/v1/sync/*` Flask route handlers |
| `app/modules/sync/service.py` | **5,313** (+146 in `707f5a6`) | **89** | **Monolith:** Legacy v1 (`capabilities`, `bootstrap`, `push`, `pull`), v2 transport (`capabilities`, `commands`, `changes`, `checkpoints`, `record_check`, `snapshot`, `report_issue`), schema/context/scope guards, regional names, branch settings, work items, 8 inventory domain adapters, supplier/CRM adapters, and 1,630-line financial canonical graph engine |
| `app/modules/sync/operational.py` | 164 | 6 | Operational policy/lease & customer bootstrap/pull |
| `app/modules/sync/sales_changes.py` | 112 | 2 | Operational sales changes delta feed |
| `app/modules/sync/module_sources.py` | 175 | 2 | Operational entity read sources |
| `app/modules/sync/dashboard_sources.py` | 75 | 1 | Operational dashboard read sources |
| `app/modules/sync/business/customers.py` | 273 | 3 | Customer v2 domain adapter (already partially extracted!) |
| `app/modules/sync/business/module_graphs.py` | 813 | 20 | Extended module graph adapters (currently has a circular lazy import back into `service._v2_validate_regional_snapshot`) |

### Anatomy of `app/modules/sync/service.py` (89 Top-Level Functions)

| Logical Cluster | Line Range (`ff5d692`) | Approx. Lines | Functions |
|---|---|---:|---|
| 1. Shared Primitives, SQL Constants & Legacy v1 Sync | `L1–L397` | ~397 | `BRANCH_SQL`, `SCOPE_SQL`, `CATALOG_SQL`, `CHANGE_SQL`, `OPERATION_SQL`, `INSERT_RECEIPT_SQL`, `SEQUENCE_SQL`, `INSERT_CHANGE_SQL`, `_active`, `_enabled`, `capabilities`, `_actor`, `_positive`, `_uuid`, `_row`, `_lock_clause`, `_branch`, `bootstrap`, `_validate_op`, `_receipt`, `push`, `pull` |
| 2. v2 Constants, Schema Readiness, Scope & Capabilities | `L400–L893` | ~494 | `V2_*` constants, `_v2_now_ms`, `_v2_has_schema`, `_v2_has_device_commands_table`, `_v2_load_context`, `_v2_ensure_epoch`, `_v2_table_has_columns`, `_v2_enabled_domains_for_policy`, `_v2_verify_scope`, `_v2_scope_envelope`, `_v2_stream_domains`, `v2_capabilities` |
| 3. Regional Names, Branch Settings & Work Items | `L895–L1237` + `L2191–L2278` | ~430 | `_v2_regional_authorized`, `_v2_regional_source`, `_v2_regional_aggregate`, `_v2_validate_regional_snapshot`, `_v2_apply_regional_name`, `_v2_apply_branch_settings`, `_v2_apply_work_items`, `record_direct_branch_setting_change` |
| 4. Inventory Domains (8 Adapters + Units/Decimals/Identity) | `L1240–L2188` | ~949 | `_v2_paise_to_decimal_str`, `_v2_decimal_to_paise`, `_v2_milli_to_decimal_str`, `_v2_decimal_to_milli`, `_v2_get_identity`, `_v2_inventory_revision`, `_v2_upsert_identity`, `_v2_table_cols`, `_v2_authorize_inventory_command`, `_v2_apply_inv_unit`, `_v2_resolve_category_id`, `_v2_apply_inv_category`, `_v2_ensure_uncategorized_id`, `_v2_resolve_unit_id`, `_v2_resolve_product_id`, `_v2_apply_inv_product`, `_v2_apply_inv_branch_item`, `_v2_apply_inv_stock_movement`, `_v2_apply_inv_unit_conversion`, `_v2_apply_inv_stock_reservation`, `_v2_apply_inv_stock_cost` |
| 5. Module Adapters (Suppliers & CRM Groups) | `L2281–L2598` | ~318 | `_v2_authorize_module_command`, `_v2_projection_required`, `_v2_supplier_projection`, `_v2_supplier_snapshot_items`, `_v2_apply_supplier`, `_v2_crm_group_image`, `_v2_apply_crm_group`, `_v2_crm_group_snapshot_items` |
| 6. Financial Canonical Graph Engine & Ledgers | `L2600–L4301` | **~1,702** | `_v2_graph_uid`, `_v2_graph_int`, `_v2_graph_stamp`, `_v2_graph_host`, `_v2_actor_matches`, `_v2_graph_actor`, `_v2_financial_ready`, `_v2_financial_graph`, `_v2_validate_sale_graph`, `_v2_graph_mapped_values`, `_v2_financial_key`, `_v2_financial_permission`, `_v2_validate_financial_authority`, `_v2_financial_native_validate`, `_v2_cash_balance`, `_v2_validate_financial_ledgers`, `_v2_financial_apply_row`, `_v2_financial_stamp_ms`, `_v2_financial_projection`, `_v2_apply_financial_graph`, `_v2_apply_module_domain` |
| 7. v2 Transport Endpoints (Commands, Changes, Checkpoints, Record-Check, Snapshot, Report-Issue) | `L4304–L5313` (+146 in `707f5a6`) | ~1,010 | `v2_commands`, `v2_changes`, `v2_checkpoints`, `_v2_check_sale_rows` (`_v2_sale_row_diff` in `707f5a6`), `v2_record_check`, `v2_snapshot`, (`v2_report_issue` in `707f5a6`) |

---

## 2. Proposed Clean Target Folder Structure (`app/modules/sync/`)

All files stay strictly inside `app/modules/sync/` so no blueprint registration or external module path changes. Existing files (`routes.py`, `operational.py`, `sales_changes.py`, `module_sources.py`, `dashboard_sources.py`, `business/customers.py`, `business/module_graphs.py`) remain in place.

```text
app/modules/sync/
├── __init__.py                     (unchanged)
├── routes.py                       (unchanged URLs/methods; keeps blueprint="sync")
├── service.py                      (MODIFIED -> Compatibility Facade re-exporting all 89+ public & legacy symbols)
├── operational.py                  (unchanged)
├── sales_changes.py                (unchanged)
├── module_sources.py               (unchanged)
├── dashboard_sources.py            (unchanged)
├── shared/
│   ├── __init__.py                 (NEW)
│   ├── primitives.py               (NEW — SQL constants, _positive, _uuid, _row, _lock_clause, _branch, _actor, decimal/milli/paise helpers, dynamic engine accessor)
│   └── identity.py                 (NEW — _v2_get_identity, _v2_inventory_revision, _v2_upsert_identity, _v2_table_cols, _v2_table_has_columns, _v2_projection_required)
├── v1/
│   ├── __init__.py                 (NEW)
│   └── phase0_service.py           (NEW — _active, _enabled, capabilities, bootstrap, _validate_op, _receipt, push, pull)
├── v2/
│   ├── __init__.py                 (NEW)
│   ├── constants.py                (NEW — V2_CONTRACT_VERSION, V2_SCHEMA_*, V2_ENABLED_DOMAINS, V2_PAGE_DOMAINS, V2_REGIONAL_NAME_PARENTS, regexes)
│   ├── context.py                  (NEW — _v2_now_ms, _v2_has_schema, _v2_has_device_commands_table, _v2_load_context, _v2_ensure_epoch, _v2_enabled_domains_for_policy, _v2_verify_scope, _v2_scope_envelope, _v2_stream_domains, v2_capabilities)
│   ├── commands.py                 (NEW — v2_commands orchestrator + per-operation tracing)
│   ├── changes.py                  (NEW — v2_changes + v2_checkpoints + per-change tracing)
│   ├── record_check.py             (NEW — _v2_check_sale_rows / _v2_sale_row_diff + v2_record_check + v2_report_issue if rebased to 707f5a6)
│   └── snapshot.py                 (NEW — v2_snapshot signed recovery builder)
└── business/
    ├── __init__.py                 (NEW)
    ├── customers.py                (unchanged — already modularized)
    ├── module_graphs.py            (MODIFIED — replace lazy circular import from service.py with clean import from business/regional_names.py)
    ├── regional_names.py           (NEW — _REGIONAL_ENTITIES, _REGIONAL_LANGUAGES, _v2_regional_authorized, _v2_regional_source, _v2_regional_aggregate, _v2_validate_regional_snapshot, _v2_apply_regional_name)
    ├── settings_work_items.py      (NEW — _v2_apply_branch_settings, _v2_apply_work_items, record_direct_branch_setting_change)
    ├── inventory.py                (NEW — _v2_authorize_inventory_command, _v2_resolve_*, all 8 _v2_apply_inv_* adapters)
    ├── suppliers_crm.py            (NEW — _v2_authorize_module_command, _v2_supplier_*, _v2_crm_group_*, _v2_apply_module_domain router)
    └── financial_graph.py          (NEW — _V2_FINANCIAL_DOMAINS, _v2_graph_*, _v2_financial_*, _v2_validate_sale_graph, _v2_validate_financial_authority, _v2_cash_balance, _v2_validate_financial_ledgers, _v2_apply_financial_graph)
```

---

## 3. Exact Wave 1B File Manifest (Created vs. Modified vs. Untouched)

### Files to Be Created (18 Files)
1. `app/modules/sync/shared/__init__.py`
2. `app/modules/sync/shared/primitives.py`
3. `app/modules/sync/shared/identity.py`
4. `app/modules/sync/v1/__init__.py`
5. `app/modules/sync/v1/phase0_service.py`
6. `app/modules/sync/v2/__init__.py`
7. `app/modules/sync/v2/constants.py`
8. `app/modules/sync/v2/context.py`
9. `app/modules/sync/v2/commands.py`
10. `app/modules/sync/v2/changes.py`
11. `app/modules/sync/v2/record_check.py`
12. `app/modules/sync/v2/snapshot.py`
13. `app/modules/sync/business/__init__.py`
14. `app/modules/sync/business/regional_names.py`
15. `app/modules/sync/business/settings_work_items.py`
16. `app/modules/sync/business/inventory.py`
17. `app/modules/sync/business/suppliers_crm.py`
18. `app/modules/sync/business/financial_graph.py`
19. `.ai/tests/test_sync_module_facade_parity.py` (NEW — automated import, symbol, monkeypatch-indirection, circular-import, and route-parity verification suite)

*(Total Created: **19** files)*

### Files to Be Modified (2 Files — Plus Optional 2 Hardening Files if Combined)
1. `app/modules/sync/service.py` — Reduced from ~5,313 lines to a thin, strictly typed compatibility facade (~220 lines) re-exporting every public, internal, constant, and SQL symbol.
2. `app/modules/sync/business/module_graphs.py` — Single-line import cleanup replacing `from app.modules.sync.service import _v2_validate_regional_snapshot` with `from app.modules.sync.business.regional_names import _v2_validate_regional_snapshot` to eliminate the existing circular dependency.

*(If approved to bundle Pre-Wave-1B Hardening into Wave 1B, `app/core/tracing.py` and `.ai/tests/test_trace_observability.py` from `wave1a_hardening_ff5d692.patch` bring total modified files to **4**; otherwise they apply cleanly as a separate 2-file prerequisite patch.)*

### Files Explicitly Untouched
- `app/modules/sync/routes.py` (all 17/18 routes keep calling `service.*` through the facade; zero URL or decorator changes).
- All other 14 API blueprints (`auth`, `devices`, `diagnostics`, `inventory`, `suppliers`, `phase1`, `purchases`, `capabilities`, `business_counter`, `app_updates`, `voice_models`, `media_sync`, `health`, `platform_admin`).
- `app/core/database.py`, `app/core/security.py`, `app/core/errors.py`, `app/integrations/r2.py`.
- All 59 existing test files in `.ai/tests/`.

---

## 4. Complete External Dependency & Compatibility Facade Contract

Audited via AST + grep across the entire `App_api.kallah.in` repository (`app/` + `.ai/tests/`):

| Symbol Imported from `app.modules.sync.service` | Caller Count | Representative Callers | Wave 1B Ownership & Facade Guarantee |
|---|---:|---|---|
| `get_engine` | **28 files** | `business_catalog.py`, `pilot.py`, `business_counter/*`, `inventory/stock.py`, `phase1/service.py`, `suppliers/*`, `test_operational_sync.py`, `test_phase0_sync.py` | **CRITICAL:** Extracted modules MUST call `resolve_engine()` which reads `app.modules.sync.service.get_engine` dynamically at call time so `monkeypatch`/`patch.object(sync_service, "get_engine", ...)` in all 28 callers and tests continues working 100%! |
| `_positive` | **24 files** | `business_catalog.py`, `business_counter/*`, `suppliers/*`, `purchases/*` | Owned by `shared/primitives.py`; re-exported identically from `service.py` |
| `_branch` | **12 files** | `business_catalog.py`, `business_counter/reports.py`, `inventory/stock.py`, `phase1/service.py`, `test_device_qa_policy.py` | Owned by `shared/primitives.py`; re-exported from `service.py` |
| `_lock_clause`, `_uuid` | **8 files** each | `business_counter/{assets,customer,employees,expenses,...}.py` | Owned by `shared/primitives.py`; re-exported from `service.py` |
| `_row` | **6 files** | `business_counter/service.py`, `inventory/stock.py`, `phase1/service.py` | Owned by `shared/primitives.py`; re-exported from `service.py` |
| `OPERATION_SQL`, `SEQUENCE_SQL` | **5 files** each | `business_counter/service.py`, `inventory/stock.py`, `phase1/service.py` | Owned by `shared/primitives.py`; re-exported from `service.py` |
| `_actor`, `SCOPE_SQL` | **3 / 2 files** | `inventory/stock.py`, `suppliers/{access,repository}.py` | Owned by `shared/primitives.py`; re-exported from `service.py` |
| `_v2_table_cols` | **2 files** | `business_counter/reports.py`, `phase1/service.py` | Owned by `shared/identity.py`; re-exported from `service.py` |
| `V2_CONTRACT_VERSION`, `_v2_has_schema` | **1 file** | `app/modules/diagnostics/routes.py` | Owned by `v2/constants.py` & `v2/context.py`; re-exported from `service.py` |
| `record_direct_branch_setting_change` | **1 file** | `app/modules/devices/service.py` | Owned by `business/settings_work_items.py`; re-exported from `service.py` |
| `capabilities`, `bootstrap`, `push`, `pull` | **7+ files** | `sync/routes.py`, `inventory/routes.py`, `test_phase0_*`, `test_stock_*` | Owned by `v1/phase0_service.py`; re-exported from `service.py` |
| `v2_capabilities`, `v2_commands`, `v2_changes`, `v2_checkpoints`, `v2_record_check`, `v2_snapshot` (+ `v2_report_issue`) | **2+ files** | `sync/routes.py`, `test_operational_sync.py` | Owned by `v2/{context,commands,changes,record_check,snapshot}.py`; re-exported from `service.py` |
| `_v2_apply_module_domain`, `_v2_apply_regional_name`, `_v2_authorize_module_command`, `_v2_crm_group_snapshot_items`, `_v2_supplier_snapshot_items`, `_v2_validate_regional_snapshot` | **1 test file** | `.ai/tests/test_operational_sync.py` | Owned by `business/{suppliers_crm,regional_names}.py`; ALL re-exported identically from `service.py` |

### Acyclic Dependency Direction (Strictly Enforced)

```text
routes.py
   │
   ▼
service.py (thin compatibility facade only — zero business SQL!)
   │
   ├──► v1/phase0_service.py ──────────────────────┐
   │                                                ▼
   └──► v2/{commands,changes,record_check,snapshot}.py
           │                                        │
           ├──► v2/context.py ──► v2/constants.py   │
           │                                        ▼
           └──► business/{customers,regional_names,settings_work_items,
                          inventory,suppliers_crm,financial_graph,module_graphs}.py
                                  │
                                  ▼
                    shared/{identity,primitives}.py
                                  │
                                  ▼
                    app/core/{database,tracing,errors,pilot,business_access,device_crypto}
```

- **Zero cycles:** `module_graphs.py` imports `_v2_validate_regional_snapshot` from `business/regional_names.py` instead of `service.py`.
- **Dynamic Engine Hook:** `shared/primitives.py` exposes `resolve_engine()` which looks up `sys.modules["app.modules.sync.service"].get_engine()` if loaded (falling back to `app.core.database.get_engine()`), preserving 100% monkeypatch compatibility for `test_phase0_sync.py`, `test_operational_sync.py`, `test_stock_adjustments.py`, and `test_phase1_workflow.py`!

---

## 5. Incremental Extraction Strategy (5 Reversible Sub-Steps Inside Wave 1B)

To guarantee zero regressions, extraction is executed in 5 small, verified increments inside an isolated `Dev_v01` copy before generating a single clean `wave1b_api_dev.patch`:

| Sub-Step | Extracted Slice | Verification Gate Before Advancing |
|---|---|---|
| **1B-1** | Extract `shared/primitives.py`, `shared/identity.py`, `v2/constants.py` + wire re-exports in `service.py` | `compileall` + `test_phase0_sync` (12/12) + `test_operational_sync` (36/36) + `test_phase1_workflow` (13/13) |
| **1B-2** | Extract `v1/phase0_service.py` (`capabilities`, `bootstrap`, `push`, `pull`) | `test_phase0_sync` (12/12) + `test_phase0_readiness` (9/9) + `test_trace_observability` (23/23) |
| **1B-3** | Extract `business/regional_names.py`, `business/settings_work_items.py`, `business/inventory.py`, `business/suppliers_crm.py` + break circular import in `business/module_graphs.py` | `test_operational_sync` (36/36) + `test_device_system_sync` (22/22) + cycle check (`python -B -c "import app.modules.sync.business.module_graphs"`) |
| **1B-4** | Extract `business/financial_graph.py` (~1,702 lines) | `test_operational_sync` (36/36 including all 14 `FinancialSyncV2Tests`) + `test_phase1_workflow` (13/13) |
| **1B-5** | Extract `v2/context.py`, `v2/commands.py`, `v2/changes.py`, `v2/record_check.py`, `v2/snapshot.py` + add `.ai/tests/test_sync_module_facade_parity.py` | Full isolated regression suite (`run_tests.py -v`) proving **0 regressions** vs. untouched baseline + 100% `url_map` route parity + 100% facade symbol parity + clean `git apply --reverse --check` |

---

## 6. Rollback & Baseline Alignment Decision Requested Before Approval

1. **Rollback:** Single non-destructive command (`git apply --reverse wave1b_api_dev.patch`). Zero DB/R2/config state is modified.
2. **Target Base Commit Confirmation:** Please confirm upon approval whether Wave 1B implementation should be generated against:
   - **Option A (Recommended):** Latest `App_api.kallah.in` `Dev_v01` HEAD **`707f5a6`** (so `POST /api/v1/sync/v2/report-issue` and the `v2_changes` branch-row lock are included cleanly from day 1, with `wave1a_api_dev.patch` + `wave1a_hardening_ff5d692.patch` verified on `707f5a6`), OR
   - **Option B:** Commit **`ff5d692`** (matching the exact pre-Wave-1B re-verification commit).

**Awaiting explicit owner approval of this Wave 1B Change Manifest before implementing any Wave 1B structural extraction.**
