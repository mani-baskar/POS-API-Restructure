# KALLAH API (`Dev_v01`) — Module Ownership & Dependency Map

> **Repository:** `dnatechy/App_api.kallah.in`  
> **Branch Scope:** `Dev_v01` ONLY  
> **Baseline Commit SHA:** `86d080a829dd0024b361fcb5b51fe814a0749b91` (`2026-12-11 21:31:04 +0530`)  
> **Extraction Method:** Verified AST import graph across `app/modules/**/*.py` (`utf-8-sig`) and file line counts.

---

## 1. ACTUAL EXISTING Module Ownership & Size Inventory (`Dev_v01@86d080a`)

| Module (`app/modules/<name>`) | Routes | Key Largest Files (Verified Lines) | Actual Existing Responsibility | Verified Outbound `app.*` Dependencies |
|---|---:|---|---|---|
| `sync` | 17 | `service.py` (5,313L), `business/module_graphs.py` (813L), `business/customers.py` (273L) | v1 Phase-0 sync, all 30 v2 domains, operational read sync, dashboard/module sources, sales changes, record-check | `app.core`, `business_counter`, `devices`, `inventory`, `phase1`, `purchases`, `suppliers` |
| `devices` | 21 | `service.py` (1,760L), `system_sync.py` (685L), `routes.py` (239L) | Device activation, session/status, secret recovery, system sync, replicable branch settings, device commands | `app.core`, `auth`, `platform_admin`, `sync` |
| `platform_admin` | 48 | `management.py` (1,745L), `service.py` (624L), `routes.py` (520L), `role_feature_batch.py` (355L) | Admin mobile challenge/session/step-up, tenant/branch/plan/role/feature management, license key vault, CLI | `app.core`, `devices` |
| `business_counter` | 38 | `service.py` (802L), `routes.py` (290L), `reports.py` (255L), `assets.py` (247L) | Branch counter APIs: sales, cash, orders, returns, customers, employees, expenses, assets, reports, exports, preferences | `app.core`, `inventory`, `phase1`, `purchases`, `suppliers`, `sync` |
| `media_sync` | 5 | `service.py` (662L) | R2 presigned upload/download URLs, media manifests, branch receipt font & product image catalog search | `app.core`, `app.integrations` |
| `auth` | 3 | `service.py` (383L) | Device/user authentication, refresh session lifecycle (`chk_org_auth_max30` bounded), logout | `app.core` |
| `phase1` | 8 | `service.py` (372L) | Phase-1 transactional state, operations, documents, receipts, cash session entries, history | `app.core`, `inventory`, `suppliers`, `sync` |
| `purchases` | 4 | `workflow.py` (248L) | Purchase documents, purchase operations, operation receipts | `app.core`, `inventory`, `phase1`, `suppliers`, `sync` |
| `suppliers` | 8 | `service.py` (198L), `directory.py`, `repository.py`, `access.py` | Supplier operations, receipts, and normalized supplier directory reads/writes | `app.core`, `auth`, `sync` |
| `inventory` | 5 | `stock.py` (217L) | Catalog read, branch products, stock balance, stock adjustments & receipts | `app.core`, `suppliers`, `sync` |
| `diagnostics` | 4 (+`/check`) | `routes.py` (240L) | Owner-gated DB, R2, connection, and environment diagnostics + `/check` dashboard | `app.core`, `app.integrations`, `app_updates`, `auth`, `sync` |
| `app_updates` | 1 | `service.py`, `routes.py` | Scoped Android/Windows release manifest & 600s presigned R2 installer downloads | `app.core`, `app.integrations` |
| `voice_models` | 2 | `service.py`, `routes.py` | R2 voice model upload URLs & latest model metadata | `app.core`, `app.integrations` |
| `capabilities` | 1 | `routes.py` | Business capability summary endpoint | `app.core`, `sync` |
| `health` | 1 | `routes.py` | Lightweight environment-tagged liveness endpoint | `app.core` |

### Shared Core & Integrations (`app/core/` & `app/integrations/`)
- `app/core/config.py` (437L): Environment loading, DEV/TST/PRD isolation rules, local DEV MariaDB/TLS configuration.
- `app/core/database.py` (111L): Lazy SQLAlchemy/PyMySQL engine cache, `current_db_env()`, `_resolve_db_name()`, `transaction()`, `check_database()`.
- `app/core/feature_policy.py` (232L): Tenant/plan/role/branch entitlement resolution.
- `app/core/security.py`, `device_crypto.py`, `device_schema.py`, `business_access.py`, `business_catalog.py`, `errors.py`, `response.py`, `pilot.py`.
- `app/integrations/r2.py`: Lazy `boto3` S3v4 client bound to scoped `R2_BUCKET` (`kallah-dev` in DEV).

---

## 2. ACTUAL EXISTING Circular Dependency Graph (Verified Bottlenecks)

```text
  ┌───────────────────┐          imports back           ┌──────────────────────┐
  │       sync        │ ◀──────────────────────────────▶│   business_counter   │
  │   (service.py     │ ◀──────────────────────────────▶│   devices            │
  │    5,313 lines)   │ ◀──────────────────────────────▶│   inventory          │
  │                   │ ◀──────────────────────────────▶│   phase1             │
  │                   │ ◀──────────────────────────────▶│   purchases          │
  │                   │ ◀──────────────────────────────▶│   suppliers          │
  └───────────────────┘                                 └──────────────────────┘

  ┌───────────────────┐          mutual import          ┌──────────────────────┐
  │      devices      │ ◀──────────────────────────────▶│    platform_admin    │
  └───────────────────┘                                 └──────────────────────┘

  ┌───────────────────┐  imports  ┌──────────┐  imports ┌──────────────────────┐
  │ business_counter  │ ────────▶ │purchases │ ───────▶ │ phase1 / suppliers / │
  └───────────────────┘           └──────────┘          │ inventory            │
                                                        └──────────────────────┘
```

**Why this hurts debugging & tracing:**
- Tracing a single branch-setting or financial mutation crosses back and forth between `sync`, `devices`, `business_counter`, `phase1`, and `inventory` via late/inline imports inside function bodies.
- Refactoring any single domain risks subtle import-order bugs unless shared primitives are extracted cleanly.

---

## 3. PROPOSED TARGET Ownership & Acyclic Dependency Rules (Not Yet Applied)

> **Notice:** Target layout below will only be introduced incrementally in **Wave 1B** after explicit Pre-Wave Change Manifest approval. All existing Flask blueprint imports and public service entrypoints stay intact via compatibility facades.

```text
  LAYER 4 — TRANSPORT / ROUTES (Unchanged /api/v1/* & /api/v1/admin/* URLs)
     │  Thin HTTP handlers: parse request, bind trace context, call service
     ▼
  LAYER 3 — DOMAIN SERVICES (5 Clear Ownership Groups — No Peer Cycles)
     ├── Unified Sync Engine (transport | context/policy | domain writers)
     ├── Identity & Devices  (auth | activation | secret recovery | system sync)
     ├── Business Operations (counter | inventory | purchases | suppliers | phase1)
     ├── Media & Distribution (media_sync | voice_models | app_updates)
     └── Platform Governance (platform_admin | capabilities | health | diagnostics)
     │
     ▼
  LAYER 2 — SHARED DOMAIN CONTRACTS (Breaks Circular Imports)
     ├── Shared Sync Primitives (scope envelope, branch setting recorder, revision utils)
     ├── Shared Device/Admin Primitives (activation identity & policy helpers)
     └── Shared Business Validation Helpers
     │
     ▼
  LAYER 1 — CORE & INTEGRATIONS (Zero Imports from app/modules/*)
     config | database (tx hooks) | tracing (bounded async) | security |
     feature_policy | errors | response | integrations/r2 (trace hooks)
```

### Target Acyclic Rules
1. `app/core/*` and `app/integrations/*` MUST **never** import from `app/modules/*`.
2. `app/modules/sync/*` domain writers MUST NOT circularly import from HTTP route modules (e.g., removing `from app.modules.business_counter.routes import query` inside `sync/routes.py` by moving the shared `query()` validator to a shared helper).
3. `devices` and `platform_admin` share device-management primitives via a lower-level shared helper rather than importing each other's top-level services.
4. `app/modules/sync/service.py` remains as a thin compatibility facade so all 60 existing test files and external callers continue passing without signature breakage.
