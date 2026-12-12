# Wave 1B Execution & Verification Report — Sync Monolith Modularization (`App_api.kallah.in` — `Dev_v01@707f5a6`)

> **Workspace Isolation Confirmed:** All Wave 1B implementation, sub-step checkpoints, patches, tests, and verification reports were executed strictly inside isolated ephemeral copies of `Dev_v01@707f5a6` and staged exclusively in `POS-API-Restructure/wave1b-deliverables/`.
> - **Wave 0 (`wave0-deliverables/`) & Wave 1A (`wave1a-deliverables/`):** 100% preserved untouched.
> - **Original Repositories (`App_api.kallah.in`, `App_Kallah_POS`):** Strictly read-only. Zero commits, pushes, merges, or deployments.
> - **Protected Infrastructure:** Zero changes to `Hosting_v01`, `Test_v01`, `Tst_v01`, `prd_v01`, `Prd_v01`, `Publish`, databases, R2 buckets, or shared `.env`.
> - **Integration Gate:** Integration into the original `App_api.kallah.in` `Dev_v01` repository requires separate explicit owner approval.

---

## 1. Preflight Verification Evidence (Mandatory Pre-1B-1 Gate)

### 1.1 POS Baseline Refreshed
- Updated `wave1b-deliverables/POS_BASELINE_REFRESH.md` to latest `App_Kallah_POS` `Dev_v01` commit **`c3357a4e7024aeb8fa27bbc1becc453cfaea284f`** (`2026-12-12 10:53:30 +0530` — `fix(dev): surface exact syncRecord guard/exception reasons for Send Error`).
- Companion API dependency verified: `c3357a4` depends directly on `App_api.kallah.in@707f5a6` (`POST /api/v1/sync/v2/report-issue` + `v2_changes` branch-row lock).

### 1.2 Patch Chain & Route Parity on Fresh Isolated `707f5a6b6f4af5d285bcbf088345834862798657`
| Check | Command / Target | Result |
|---|---|---|
| Base Checkout | `App_api.kallah.in` `Dev_v01` @ `707f5a6b6f4af5d285bcbf088345834862798657` | Verified clean detached HEAD |
| Wave 1A Apply Check | `git apply --check wave1a-deliverables/wave1a_api_dev.patch` | **PASS** (0 errors, SHA-256 `e4b0715badef8d4d2d5e414b0f9c9dd1c9989bccc05250d0f09d7097eb67df33`) |
| Hardening Apply Check | `git apply --check wave1b-deliverables/wave1a_hardening_ff5d692.patch` | **PASS** (0 errors, SHA-256 `e639c03d9c6458692d97204925a8ccb2d4ef67273ab8f5ae8638a2a7c0413215`) |
| Flask `url_map` Route Parity | Untouched `707f5a6` vs. Patched `707f5a6` | **169 / 169 EXACT MATCH** (includes `POST /api/v1/sync/v2/report-issue` -> `sync.v2_report_issue`) |
| Standalone Observability Suite | `.ai/scripts/test/run_tests.py -p test_trace_observability.py -v` | **23 / 23 OK** (`1.446s`, `0` skipped) |

---

## 2. Incremental Sub-Step Checkpoints (`1B-1` through `1B-5`)

Every sub-step was extracted verbatim from `app/modules/sync/service.py`, checked with AST undefined-name validation and `compileall`, gated by its required test suite, committed to an isolated local checkpoint tag, and exported as an exact incremental patch under `wave1b-deliverables/checkpoints/`:

| Sub-Step | Extracted Scope | Gate Verification Results | Checkpoint Patch & SHA-256 |
|---|---|---|---|
| **1B-1** | `shared/primitives.py` (with dynamic `resolve_engine()` & `resolve_branch()`), `shared/identity.py` (including `_v2_validate_regional_snapshot`), `v2/constants.py` | `compileall` PASS; `test_phase0_sync` **12/12 OK**; `test_operational_sync` **38/38 OK**; `test_phase1_workflow` **13/13 OK** | `checkpoints/wave1b_1_shared_constants.patch`<br>`d9bdcd52e74a19cc1533ca655f3d516ef280bb840053fdb9cc1cb5ae635b174e` |
| **1B-2** | `v1/phase0_service.py` (`capabilities`, `bootstrap`, `_validate_op`, `_receipt`, `push`, `pull`) | AST import check PASS; `compileall` PASS; `test_phase0_sync` **12/12 OK**; `test_phase0_readiness` **9/9 OK**; `test_trace_observability` **23/23 OK** | `checkpoints/wave1b_2_v1_phase0.patch`<br>`64ef8f03d77e992efa33eff116d2e50e90b7a508e64caaaa8ca8f1d640abf136` |
| **1B-3** | `business/inventory.py`, `business/suppliers_crm.py`, `business/regional_names.py`, `business/settings_work_items.py` + circular import removed in `business/module_graphs.py` | AST import check PASS; `CYCLE_CHECK=PASS` (`import app.modules.sync.business.module_graphs`); `test_operational_sync` **38/38 OK**; `test_device_system_sync` **22/22 OK** | `checkpoints/wave1b_3_business_domains.patch`<br>`38b9ced7d3e9ff0118f1d36ac05da20effef3e8dfb2b0d729456b1cb0eaf6b5b` |
| **1B-4** | `business/financial_graph.py` (~1,714 lines) + clean top-level DAG imports in `suppliers_crm.py` & `regional_names.py` | AST import check PASS; `compileall` PASS; `test_operational_sync` **38/38 OK** (all 14 `FinancialSyncV2Tests`); `test_phase1_workflow` **13/13 OK** | `checkpoints/wave1b_4_financial_graph.patch`<br>`884d843009580a84ed66205ec78529117d4651ffd4bea13e54434cec174456b6` |
| **1B-5** | `v2/context.py`, `v2/commands.py`, `v2/changes.py`, `v2/record_check.py` (incl. `v2_report_issue`), `v2/snapshot.py` + thin `service.py` facade (183 lines) + `.ai/tests/test_sync_module_facade_parity.py` | AST import check PASS (15/15 files); `test_sync_module_facade_parity` **7/7 OK**; `143/143` symbol parity; `169/169` route parity; Full 450-test regression suite **0 regressions** | `checkpoints/wave1b_5_v2_facade_and_tests.patch`<br>`3de519b0077805e3396630e842769d8c529581ecf0d519d8875be7efe9be4f1d` |

### Final Cumulative Wave 1B Patch
- **Patch File:** `wave1b-deliverables/wave1b_api_dev.patch`
- **SHA-256:** `1ab9ffe4044f97b970fd2516f90ba2d26f59126478c1e36678a9ad0b0c4afd01`
- **Applies Cleanly On:** `App_api.kallah.in@707f5a6` + `wave1a_api_dev.patch` + `wave1a_hardening_ff5d692.patch`

---

## 3. Complete Wave 1B File Manifest (`19` New Files + `2` Modified Files)

All 21 files are staged verbatim under `wave1b-deliverables/App_api.kallah.in/`:

| Status | Path | Lines | Responsibility |
|---|---|---:|---|
| **MODIFIED** | `app/modules/sync/service.py` | **183** (was `5,573`) | Thin compatibility facade re-exporting all 143 pre-Wave-1B symbols + `resolve_engine` / `resolve_branch`. Zero `def` statements, zero business SQL. |
| **MODIFIED** | `app/modules/sync/business/module_graphs.py` | 813 | Single-line import update replacing circular `from app.modules.sync.service import _v2_validate_regional_snapshot` with `from app.modules.sync.shared.identity import _v2_validate_regional_snapshot`. |
| **NEW** | `app/modules/sync/shared/__init__.py` | 1 | Shared sync subpackage marker |
| **NEW** | `app/modules/sync/shared/primitives.py` | 204 | SQL constants (`BRANCH_SQL`..`INSERT_CHANGE_SQL`), `_active`, `_enabled`, `_actor`, `_positive`, `_uuid`, `_row`, `_lock_clause`, `_branch`, decimal/paise/milli helpers, dynamic `resolve_engine()` & `resolve_branch()` hooks |
| **NEW** | `app/modules/sync/shared/identity.py` | 104 | `_v2_table_has_columns`, `_REGIONAL_LANGUAGES`, `_v2_projection_required`, `_v2_validate_regional_snapshot`, `_v2_get_identity`, `_v2_inventory_revision`, `_v2_upsert_identity`, `_v2_table_cols` |
| **NEW** | `app/modules/sync/v1/__init__.py` | 1 | Legacy v1 sync subpackage marker |
| **NEW** | `app/modules/sync/v1/phase0_service.py` | 301 | Legacy Phase-0 sync (`capabilities`, `bootstrap`, `_validate_op`, `_receipt`, `push`, `pull`) |
| **NEW** | `app/modules/sync/v2/__init__.py` | 1 | Sync v2 subpackage marker |
| **NEW** | `app/modules/sync/v2/constants.py` | 128 | `V2_CONTRACT_VERSION`, schema bounds, `V2_*_DOMAINS`, `V2_PAGE_DOMAINS`, `V2_REGIONAL_NAME_PARENTS`, regexes |
| **NEW** | `app/modules/sync/v2/context.py` | 380 | `_v2_now_ms`, `_v2_has_schema`, `_v2_has_device_commands_table`, `_v2_load_context`, `_v2_ensure_epoch`, `_v2_enabled_domains_for_policy`, `_v2_verify_scope`, `_v2_scope_envelope`, `_v2_stream_domains`, `v2_capabilities` |
| **NEW** | `app/modules/sync/v2/commands.py` | 344 | `v2_commands` batched command ingestion with per-operation idempotency & tracing |
| **NEW** | `app/modules/sync/v2/changes.py` | 184 | `v2_changes` (preserving `707f5a6` `lock_branch=True`) + `v2_checkpoints` |
| **NEW** | `app/modules/sync/v2/record_check.py` | 276 | `_v2_sale_row_diff`, `_v2_check_sale_rows`, `v2_record_check`, `v2_report_issue` (from `707f5a6`) |
| **NEW** | `app/modules/sync/v2/snapshot.py` | 587 | `v2_snapshot` signed recovery builder across all enabled sync domains |
| **NEW** | `app/modules/sync/business/__init__.py` | 1 | Business domain adapters subpackage marker |
| **NEW** | `app/modules/sync/business/inventory.py` | 887 | `_v2_authorize_inventory_command`, resolvers, and all 8 `_v2_apply_inv_*` adapters |
| **NEW** | `app/modules/sync/business/suppliers_crm.py` | 358 | `_v2_authorize_module_command`, supplier/CRM adapters & snapshots, `_v2_apply_module_domain` |
| **NEW** | `app/modules/sync/business/regional_names.py` | 151 | `_REGIONAL_ENTITIES`, regional name authorization, source lookup, aggregation, and apply |
| **NEW** | `app/modules/sync/business/settings_work_items.py` | 301 | `_v2_apply_branch_settings`, `_v2_apply_work_items`, `record_direct_branch_setting_change` |
| **NEW** | `app/modules/sync/business/financial_graph.py` | 1,714 | `_V2_FINANCIAL_DOMAINS`, canonical financial graph engine, authority/ledger validators, cash balance, projections |
| **NEW** | `.ai/tests/test_sync_module_facade_parity.py` | 267 | Automated Wave 1B facade parity, DAG/cycle check, zero-back-import check, monkeypatch indirection, `v2_report_issue`, and 169-route verification suite |

---

## 4. Full Isolated Regression Suite Comparison (`707f5a6` Base)

Executed identically with `/tmp/api_test_venv/bin/python -B .ai/scripts/test/run_tests.py -v` in isolated checkouts of `App_api.kallah.in@707f5a6`:

| Run | Total Tests | Passed | Pre-Existing Failures | Pre-Existing Errors | Env-Gated MySQL Skips | New Failures | New Errors | Duration |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1. Untouched `707f5a6` Baseline | 420 | 350 | 36 | 26 | 8 | — | — | 88.282s |
| 2. `707f5a6` + Wave 1A + Hardening | 443 | 373 (`+23`) | 36 | 26 | 8 | **0** | **0** | 83.645s |
| 3. `707f5a6` + Wave 1A + Hardening + **Wave 1B** | **450** | **380 (`+30`)** | **36** | **26** | **8** | **0** | **0** | 101.655s |

### Standalone Targeted Verification Runs on Final Wave 1B State
- `test_sync_module_facade_parity.py`: **7 / 7 OK** (`9.895s`, `0` skipped)
- `test_trace_observability.py`: **23 / 23 OK** (`1.322s`, `0` skipped)
- `test_operational_sync.py`: **38 / 38 OK** (`9.933s`, `0` skipped)
- `test_phase0_sync.py`: **12 / 12 OK** (`2.044s`, `0` skipped)
- `test_phase0_readiness.py`: **9 / 9 OK** (`0.023s`, `0` skipped)
- `test_phase1_workflow.py`: **13 / 13 OK** (`3.298s`, `0` skipped)
- `test_device_system_sync.py`: **22 / 22 OK** (`0.753s`, `0` skipped)

---

## 5. Parity, Acyclic DAG & Non-Destructive Rollback Verification

| Verification Gate | Result | Exact Evidence |
|---|---|---|
| **Route Parity** | **PASS (169 / 169)** | Exact tuple match `(rule, methods, endpoint)` against untouched `707f5a6`, including all 11 `/api/v1/sync/*` endpoints and `POST /api/v1/sync/v2/report-issue` |
| **Facade Symbol Parity** | **PASS (143 / 143 + 2 helpers)** | Exact `dir(app.modules.sync.service)` name, type, and `inspect.signature()` parity (`MISSING=[]`, `SIG_DIFFS={}`, `ADDED=['resolve_branch', 'resolve_engine']`) |
| **Monkeypatch Compatibility** | **PASS** | `patch.object(sync_service, "get_engine", ...)` and `patch.object(sync_service, "_branch", ...)` verified dynamically across `primitives`, `v1`, and all 5 `v2` transport modules + real SQLite `v2_report_issue` test |
| **Zero Circular Imports / Zero Back-Imports** | **PASS (18 / 18 modules)** | Every sync submodule imports cleanly in an isolated subprocess; `0` back-imports to `app.modules.sync.service` inside `shared/`, `v1/`, `v2/`, `business/` |
| **Forward Patch Apply (`707f5a6` fresh copy)** | **PASS** | `wave1a_api_dev.patch` -> `wave1a_hardening_ff5d692.patch` -> `wave1b_api_dev.patch` applied cleanly via `git apply --check` + `git apply` |
| **Reverse Rollback Verification** | **PASS (Zero Diff)** | `git apply --reverse --check wave1b_api_dev.patch` + `git apply --reverse wave1b_api_dev.patch` returned `git status --short` completely empty (zero DB/R2/config impact) |

---

## 6. Verification Status Boundary (Implemented vs. Pending Owner Verification)

- **VERIFIED (Automated, Isolated `707f5a6` Runtime):** Full patch chain (`Wave 1A` + `Hardening` + `Wave 1B`), all 5 incremental sub-steps & checkpoints, 450-test regression suite (`0` regressions), 169/169 Flask route parity, 143/143 facade symbol & signature parity, 18/18 isolated acyclic module imports, and clean reverse rollback.
- **PENDING OWNER VERIFICATION (Outside Sandbox):**
  - The 8 environment-gated live MySQL tests (`test_phase0_mysql`, `test_phase1_mysql`, `test_phase1_schema_mysql`, `test_purchase_mysql`, `test_stock_mysql`, `test_device_qa_mysql`) against a disposable DEV MySQL instance.
  - Owner workstation Flutter checks (`flutter analyze`, `flutter test`) on `App_Kallah_POS@c3357a4`.
  - Integration into original `App_api.kallah.in` `Dev_v01` (awaiting separate explicit owner approval).
