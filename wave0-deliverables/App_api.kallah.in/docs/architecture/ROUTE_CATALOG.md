# KALLAH API (`Dev_v01`) — Complete Baseline Route Catalog

> **Scope:** `App_api.kallah.in` — Branch `Dev_v01` ONLY  
> **Baseline Commit SHA:** `86d080a829dd0024b361fcb5b51fe814a0749b91` (`2026-12-11 21:31:04 +0530`)  
> **Extraction Method:** Verified AST inspection of `app/__init__.py` and all 15 `app/modules/*/routes.py` files  
> **Contract Rule (Safeguard #5):** Every URL path, HTTP method, payload schema, error code, and Admin compatibility contract listed below MUST remain 100% unchanged across all restructuring waves.

---

## 1. Root & Gateway-Visible Endpoints (`app/__init__.py`)

| Owner | HTTP Method(s) | Full Path | Handler | Auth / Guard |
|---|---|---|---|---|
| `app.__init__` | `GET` | `/` | `index` | `public (service banner)` |
| `diagnostics` (root rule) | `GET` | `/check` | `check_dashboard` | `owner/diagnostic gate` |

## 2. Registered Blueprint Endpoints (`166` Routes Across 15 Modules)

### Module Route Count Summary (Actual Existing vs. Proposed Target Grouping)

| Actual Blueprint Module | URL Prefix | Verified Route Count | Proposed Target Group (Not Yet Applied) |
|---|---|---:|---|
| `app_updates` | `/api/v1` | 1 | Media & Distribution |
| `auth` | `/api/v1` | 3 | Identity & Devices |
| `business_counter` | `/api/v1` | 38 | Business Operations |
| `capabilities` | `/api/v1` | 1 | Platform Governance |
| `devices` | `/api/v1` | 21 | Identity & Devices |
| `diagnostics` | `/api/v1` | 4 | Platform Governance |
| `health` | `/api/v1` | 1 | Platform Governance |
| `inventory` | `/api/v1` | 5 | Business Operations |
| `media_sync` | `/api/v1` | 5 | Media & Distribution |
| `phase1` | `/api/v1` | 8 | Business Operations (Legacy Phase-1 Compatibility) |
| `platform_admin` | `/api/v1/admin` | 48 | Platform Governance (Admin App Compatibility) |
| `purchases` | `/api/v1` | 4 | Business Operations |
| `suppliers` | `/api/v1` | 8 | Business Operations |
| `sync` | `/api/v1` | 17 | Unified Sync Engine |
| `voice_models` | `/api/v1` | 2 | Media & Distribution |
| **Total Blueprint Routes** | — | **166** | **+ 2 root endpoints (`/` and `/check`) = 168 total** |

### Actual Existing Module: `app/modules/app_updates/routes.py` (`1` routes)

| HTTP Method(s) | Full Path | Handler | Auth / Guard |
|---|---|---|---|
| `GET` | `/api/v1/app-updates/latest` | `latest` | `public / handler-checked` |

### Actual Existing Module: `app/modules/auth/routes.py` (`3` routes)

| HTTP Method(s) | Full Path | Handler | Auth / Guard |
|---|---|---|---|
| `POST` | `/api/v1/auth/login` | `login` | `public / handler-checked` |
| `POST` | `/api/v1/auth/refresh` | `refresh` | `public / handler-checked` |
| `POST` | `/api/v1/auth/logout` | `logout` | `require_authentication` |

### Actual Existing Module: `app/modules/business_counter/routes.py` (`38` routes)

| HTTP Method(s) | Full Path | Handler | Auth / Guard |
|---|---|---|---|
| `POST` | `/api/v1/business/operations` | `operation` | `require_authentication` |
| `GET` | `/api/v1/business/receipts/<operation_id>` | `receipt` | `require_authentication` |
| `GET` | `/api/v1/cash/sessions` | `cash_sessions` | `require_authentication` |
| `GET` | `/api/v1/cash/sessions/<int:session_id>/entries` | `cash_entries` | `require_authentication` |
| `GET` | `/api/v1/sales` | `sales` | `require_authentication` |
| `GET` | `/api/v1/sales/<int:document_id>` | `sale` | `require_authentication` |
| `GET` | `/api/v1/sales/customers` | `customers` | `require_authentication` |
| `GET` | `/api/v1/customers` | `customer_directory` | `require_authentication` |
| `GET` | `/api/v1/business/directories/<module>` | `business_module_directory` | `require_authentication` |
| `GET` | `/api/v1/employees` | `employees` | `require_authentication` |
| `GET` | `/api/v1/assets` | `assets` | `require_authentication` |
| `GET` | `/api/v1/employees/<int:user_id>/profile` | `employee_profile` | `require_authentication` |
| `GET` | `/api/v1/employees/<int:user_id>/attendance` | `employee_attendance` | `require_authentication` |
| `GET` | `/api/v1/employees/clock` | `employee_clock` | `require_authentication` |
| `GET` | `/api/v1/orders` | `orders` | `require_authentication` |
| `GET` | `/api/v1/orders/<int:order_id>` | `order_detail` | `require_authentication` |
| `GET` | `/api/v1/expenses` | `expenses` | `require_authentication` |
| `GET` | `/api/v1/reports/<kind>` | `source_report` | `require_authentication` |
| `GET` | `/api/v1/reports/stock` | `stock_report` | `require_authentication` |
| `POST` | `/api/v1/reports/<kind>/export` | `report_export` | `require_authentication` |
| `GET` | `/api/v1/administration/activity` | `business_activity` | `require_authentication` |
| `GET` | `/api/v1/dashboard/sources/<kind>` | `dashboard_source` | `require_authentication` |
| `GET` | `/api/v1/dashboard/analytics/<kind>` | `dashboard_analytics` | `require_authentication` |
| `GET` | `/api/v1/expenses/<int:expense_id>` | `expense_detail` | `require_authentication` |
| `GET` | `/api/v1/assets/<int:asset_id>` | `asset_detail` | `require_authentication` |
| `GET` | `/api/v1/assets/maintenance-queue` | `maintenance_queue` | `require_authentication` |
| `GET` | `/api/v1/assets/<int:asset_id>/purchase-details` | `asset_purchase_details` | `require_authentication` |
| `GET` | `/api/v1/assets/<int:asset_id>/maintenance` | `asset_maintenance` | `require_authentication` |
| `GET` | `/api/v1/assets/<int:asset_id>/expenses` | `asset_expenses` | `require_authentication` |
| `GET` | `/api/v1/branches/profile` | `branch_profile` | `require_authentication` |
| `GET` | `/api/v1/branches/preferences/<section>` | `branch_preferences` | `require_authentication` |
| `GET` | `/api/v1/branches/devices` | `branch_devices` | `require_authentication` |
| `GET` | `/api/v1/branches/staff` | `branch_staff` | `require_authentication` |
| `GET` | `/api/v1/returns` | `return_register` | `require_authentication` |
| `GET` | `/api/v1/returns/<int:return_id>` | `return_details` | `require_authentication` |
| `GET` | `/api/v1/customers/<int:customer_id>` | `customer_detail` | `require_authentication` |
| `GET` | `/api/v1/customers/<int:customer_id>/history` | `customer_history` | `require_authentication` |
| `GET` | `/api/v1/inventory/movements/<int:product_id>` | `stock_movements` | `require_authentication` |

### Actual Existing Module: `app/modules/capabilities/routes.py` (`1` routes)

| HTTP Method(s) | Full Path | Handler | Auth / Guard |
|---|---|---|---|
| `GET` | `/api/v1/business/capabilities` | `capabilities` | `require_authentication` |

### Actual Existing Module: `app/modules/devices/routes.py` (`21` routes)

| HTTP Method(s) | Full Path | Handler | Auth / Guard |
|---|---|---|---|
| `POST` | `/api/v1/devices/activate` | `activate` | `public / handler-checked` |
| `POST` | `/api/v1/devices/activation-check` | `activation_check` | `public / handler-checked` |
| `GET` | `/api/v1/devices/status` | `status` | `require_authentication` |
| `GET` | `/api/v1/devices/system-sync` | `system_sync` | `require_authentication` |
| `POST` | `/api/v1/devices/secret-access/request` | `request_secret_access` | `require_authentication` |
| `POST` | `/api/v1/devices/secret-access/verify` | `verify_secret_access` | `require_authentication` |
| `POST` | `/api/v1/devices/secret-access/recovery/request` | `request_secret_recovery` | `public / handler-checked` |
| `POST` | `/api/v1/devices/secret-access/recovery/verify` | `verify_secret_recovery` | `public / handler-checked` |
| `POST` | `/api/v1/device-data/requests` | `create_device_data_request` | `require_authentication` |
| `GET` | `/api/v1/device-data/requests/<request_uid>` | `get_device_data_request` | `require_authentication` |
| `GET` | `/api/v1/devices/commands` | `claim_device_commands` | `require_authentication` |
| `POST` | `/api/v1/devices/commands/<command_uid>/result` | `submit_device_command_result` | `require_authentication` |
| `POST` | `/api/v1/devices/owner/enroll` | `owner_enroll_device` | `require_authentication` |
| `POST` | `/api/v1/devices/owner/<int:target_device_id>/assign` | `owner_assign_device` | `require_authentication` |
| `POST` | `/api/v1/devices/owner/<int:target_device_id>/revoke` | `owner_revoke_device` | `require_authentication` |
| `POST` | `/api/v1/devices/owner/license-rotate` | `owner_rotate_license` | `require_authentication` |
| `GET` | `/api/v1/devices/owner/permissions` | `owner_list_permissions` | `require_authentication` |
| `POST` | `/api/v1/devices/owner/permissions` | `owner_update_permissions` | `require_authentication` |
| `GET` | `/api/v1/devices/branch-settings` | `get_branch_settings` | `require_authentication` |
| `PUT` | `/api/v1/devices/branch-settings` | `put_branch_settings` | `require_authentication` |
| `POST` | `/api/v1/devices/owner/work-items` | `owner_create_work_item` | `require_authentication` |

### Actual Existing Module: `app/modules/diagnostics/routes.py` (`4` routes)

| HTTP Method(s) | Full Path | Handler | Auth / Guard |
|---|---|---|---|
| `GET` | `/api/v1/diagnostics/connections` | `connections` | `require_authentication` |
| `GET` | `/api/v1/diagnostics/database` | `database` | `require_authentication` |
| `GET` | `/api/v1/diagnostics/r2` | `r2` | `require_authentication` |
| `GET` | `/api/v1/diagnostics/environment` | `environment_diagnostics` | `public / handler-checked` |

### Actual Existing Module: `app/modules/health/routes.py` (`1` routes)

| HTTP Method(s) | Full Path | Handler | Auth / Guard |
|---|---|---|---|
| `GET` | `/api/v1/health` | `health` | `public / handler-checked` |

### Actual Existing Module: `app/modules/inventory/routes.py` (`5` routes)

| HTTP Method(s) | Full Path | Handler | Auth / Guard |
|---|---|---|---|
| `GET` | `/api/v1/inventory/catalog` | `normal_catalog` | `require_authentication` |
| `GET` | `/api/v1/inventory/products` | `branch_products` | `require_authentication` |
| `GET` | `/api/v1/inventory/stock/<int:product_id>` | `stock_balance` | `require_authentication` |
| `POST` | `/api/v1/inventory/adjustments` | `stock_adjustment` | `require_authentication` |
| `GET` | `/api/v1/inventory/adjustments/receipts/<operation_id>` | `stock_adjustment_receipt` | `require_authentication` |

### Actual Existing Module: `app/modules/media_sync/routes.py` (`5` routes)

| HTTP Method(s) | Full Path | Handler | Auth / Guard |
|---|---|---|---|
| `POST` | `/api/v1/media/upload-url` | `media_upload_url` | `require_authentication` |
| `POST` | `/api/v1/media/manifest` | `media_manifest_upsert` | `require_authentication` |
| `GET` | `/api/v1/media/manifest` | `media_manifest_get` | `require_authentication` |
| `POST` | `/api/v1/media/download-url` | `media_download_url` | `require_authentication` |
| `GET` | `/api/v1/media/catalog/search` | `media_catalog_search` | `require_authentication` |

### Actual Existing Module: `app/modules/phase1/routes.py` (`8` routes)

| HTTP Method(s) | Full Path | Handler | Auth / Guard |
|---|---|---|---|
| `GET` | `/api/v1/phase1/state` | `state` | `require_authentication` |
| `POST` | `/api/v1/phase1/operations` | `operation` | `require_authentication` |
| `GET` | `/api/v1/phase1/documents/<int:document_id>` | `document` | `require_authentication` |
| `GET` | `/api/v1/phase1/receipts/<operation_id>` | `receipt` | `require_authentication` |
| `GET` | `/api/v1/phase1/cash-sessions/<int:session_id>/entries` | `cash_entries` | `require_authentication` |
| `GET` | `/api/v1/phase1/history` | `history` | `require_authentication` |
| `GET` | `/api/v1/phase1/branch-products/<int:product_id>` | `branch_product` | `require_authentication` |
| `GET` | `/api/v1/phase1/stock-movements/<int:product_id>` | `stock_movements` | `require_authentication` |

### Actual Existing Module: `app/modules/platform_admin/routes.py` (`48` routes)

| HTTP Method(s) | Full Path | Handler | Auth / Guard |
|---|---|---|---|
| `POST` | `/api/v1/admin/mobile/challenge` | `mobile_challenge` | `public / handler-checked` |
| `POST` | `/api/v1/admin/mobile/session` | `mobile_session` | `public / handler-checked` |
| `POST` | `/api/v1/admin/mobile/step-up/challenge` | `mobile_step_up_challenge` | `authenticated` |
| `POST` | `/api/v1/admin/mobile/step-up` | `mobile_step_up` | `authenticated` |
| `GET` | `/api/v1/admin/me` | `me` | `authenticated` |
| `POST` | `/api/v1/admin/logout` | `logout` | `authenticated` |
| `POST` | `/api/v1/admin/mobile/logout` | `logout` | `authenticated` |
| `POST` | `/api/v1/admin/browser-login/logout` | `logout` | `authenticated` |
| `POST` | `/api/v1/admin/browser-login/start` | `start` | `public / handler-checked` |
| `POST` | `/api/v1/admin/browser-login/verify` | `verify` | `public / handler-checked` |
| `GET` | `/api/v1/admin/browser-login/status` | `login_status` | `public / handler-checked` |
| `GET` | `/api/v1/admin/browser-login/pending` | `pending_logins` | `authenticated` |
| `POST` | `/api/v1/admin/browser-login/<lid>/challenge` | `login_challenge` | `authenticated` |
| `POST` | `/api/v1/admin/browser-login/<lid>/confirm` | `confirm` | `authenticated` |
| `POST` | `/api/v1/admin/browser-login/<lid>/reject` | `reject` | `authenticated` |
| `GET` | `/api/v1/admin/pos-secret-access/pending` | `pending_pos_secret_access` | `authenticated` |
| `POST` | `/api/v1/admin/pos-secret-access/<rid>/challenge` | `pos_secret_access_challenge` | `authenticated` |
| `POST` | `/api/v1/admin/pos-secret-access/<rid>/confirm` | `pos_secret_access_confirm` | `authenticated` |
| `POST` | `/api/v1/admin/pos-secret-access/<rid>/reject` | `pos_secret_access_reject` | `authenticated` |
| `GET` | `/api/v1/admin/sessions` | `sessions` | `authenticated` |
| `POST` | `/api/v1/admin/sessions/<sid>/challenge` | `revoke_challenge` | `authenticated` |
| `POST` | `/api/v1/admin/sessions/<sid>/revoke` | `revoke` | `authenticated` |
| `GET` | `/api/v1/admin/dashboard` | `dashboard` | `authenticated` |
| `GET` | `/api/v1/admin/system/providers` | `providers` | `authenticated` |
| `GET` | `/api/v1/admin/audit` | `audit` | `authenticated` |
| `POST` | `/api/v1/admin/licenses/<int:license_id>/reveal-challenge` | `license_reveal_challenge` | `authenticated` |
| `POST` | `/api/v1/admin/licenses/<int:license_id>/reveal` | `license_reveal` | `authenticated` |
| `POST` | `/api/v1/admin/approvals` | `stage` | `authenticated` |
| `GET` | `/api/v1/admin/approvals` | `approvals` | `authenticated` |
| `GET` | `/api/v1/admin/approvals/pending` | `approvals` | `authenticated` |
| `GET` | `/api/v1/admin/approvals/<aid>` | `approval` | `authenticated` |
| `POST` | `/api/v1/admin/approvals/<aid>/challenge` | `approval_challenge` | `authenticated` |
| `POST` | `/api/v1/admin/approvals/<aid>/decide` | `decide` | `authenticated` |
| `POST` | `/api/v1/admin/approvals/<aid>/commit` | `commit` | `authenticated` |
| `GET` | `/api/v1/admin/tenants/next-code` | `tenant_next_code` | `authenticated` |
| `GET` | `/api/v1/admin/tenants/<tid>/branches` | `tenant_branches` | `authenticated` |
| `GET` | `/api/v1/admin/plans/overview` | `plan_overview` | `authenticated` |
| `GET, PATCH` | `/api/v1/admin/plans/<pid>/entitlements` | `plan_entitlements` | `authenticated` |
| `GET, POST` | `/api/v1/admin/<name>` | `collection` | `authenticated` |
| `GET, PATCH` | `/api/v1/admin/<name>/<target>` | `record` | `authenticated` |
| `POST` | `/api/v1/admin/devices/register` | `register_device` | `authenticated` |
| `POST` | `/api/v1/admin/licenses/<target>/renew` | `renew` | `authenticated` |
| `POST` | `/api/v1/admin/licenses/<target>/rotate-key` | `rotate` | `authenticated` |
| `POST` | `/api/v1/admin/devices/<target>/rotate-installation-key` | `rotate` | `authenticated` |
| `GET` | `/api/v1/admin/permissions/effective` | `effective_permissions` | `authenticated` |
| `GET` | `/api/v1/admin/branches/<int:branch_id>/owner-device-policy` | `get_branch_owner_device_policy` | `authenticated` |
| `POST` | `/api/v1/admin/branches/<int:branch_id>/owner-device-policy/challenge` | `branch_owner_device_policy_challenge` | `authenticated` |
| `POST` | `/api/v1/admin/branches/<int:branch_id>/owner-device-policy` | `update_branch_owner_device_policy` | `authenticated` |

### Actual Existing Module: `app/modules/purchases/routes.py` (`4` routes)

| HTTP Method(s) | Full Path | Handler | Auth / Guard |
|---|---|---|---|
| `GET` | `/api/v1/purchases` | `purchases` | `require_authentication` |
| `GET` | `/api/v1/purchases/<int:document_id>` | `purchase` | `require_authentication` |
| `POST` | `/api/v1/purchases/operations` | `purchase_operation` | `require_authentication` |
| `GET` | `/api/v1/purchases/receipts/<operation_id>` | `purchase_receipt` | `require_authentication` |

### Actual Existing Module: `app/modules/suppliers/routes.py` (`8` routes)

| HTTP Method(s) | Full Path | Handler | Auth / Guard |
|---|---|---|---|
| `GET` | `/api/v1/suppliers` | `suppliers` | `require_authentication` |
| `POST` | `/api/v1/suppliers/operations` | `supplier_operation` | `require_authentication` |
| `GET` | `/api/v1/suppliers/<int:supplier_id>` | `supplier_detail` | `require_authentication` |
| `GET` | `/api/v1/suppliers/receipts/<operation_id>` | `receipt` | `require_authentication` |
| `GET` | `/api/v1/supplier-directory` | `normal_supplier_directory` | `require_authentication` |
| `GET` | `/api/v1/supplier-directory/<int:supplier_id>` | `normal_supplier_detail` | `require_authentication` |
| `POST` | `/api/v1/supplier-directory/operations` | `normal_supplier_operation` | `require_authentication` |
| `GET` | `/api/v1/supplier-directory/receipts/<operation_id>` | `normal_supplier_receipt` | `require_authentication` |

### Actual Existing Module: `app/modules/sync/routes.py` (`17` routes)

| HTTP Method(s) | Full Path | Handler | Auth / Guard |
|---|---|---|---|
| `GET` | `/api/v1/sync/operational/policy` | `operational_effective_policy` | `require_authentication` |
| `GET` | `/api/v1/sync/operational/policy-v2` | `operational_effective_policy_v2` | `require_authentication` |
| `GET` | `/api/v1/sync/operational/lease` | `operational_read_lease` | `require_authentication` |
| `GET` | `/api/v1/sync/operational/dashboard/<kind>` | `operational_dashboard_sources` | `require_authentication` |
| `GET` | `/api/v1/sync/operational/sales/changes` | `operational_sales_changes` | `require_authentication` |
| `GET` | `/api/v1/sync/operational/customers/<mode>` | `operational_customers` | `require_authentication` |
| `GET` | `/api/v1/sync/operational/entities/<domain>` | `operational_entity_sources` | `require_authentication` |
| `GET` | `/api/v1/sync/capabilities` | `capabilities` | `require_authentication` |
| `GET` | `/api/v1/sync/bootstrap` | `bootstrap` | `require_authentication` |
| `POST` | `/api/v1/sync/push` | `push` | `require_authentication` |
| `GET` | `/api/v1/sync/pull` | `pull` | `require_authentication` |
| `GET` | `/api/v1/sync/v2/capabilities` | `v2_capabilities` | `require_authentication` |
| `POST` | `/api/v1/sync/v2/commands` | `v2_commands` | `require_authentication` |
| `POST` | `/api/v1/sync/v2/record-check` | `v2_record_check` | `require_authentication` |
| `GET` | `/api/v1/sync/v2/changes` | `v2_changes` | `require_authentication` |
| `POST` | `/api/v1/sync/v2/checkpoints` | `v2_checkpoints` | `require_authentication` |
| `GET` | `/api/v1/sync/v2/snapshot` | `v2_snapshot` | `require_authentication` |

### Actual Existing Module: `app/modules/voice_models/routes.py` (`2` routes)

| HTTP Method(s) | Full Path | Handler | Auth / Guard |
|---|---|---|---|
| `POST` | `/api/v1/voice-models/upload-url` | `upload_url` | `require_authentication` |
| `GET` | `/api/v1/voice-models/latest` | `latest_model` | `require_authentication` |

