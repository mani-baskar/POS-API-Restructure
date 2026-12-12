# Pre-Existing API Baseline Failures, Errors & Skips — Root-Cause Analysis (`ff5d692`)

> **Policy Confirmation:** All 36 failures, 26 errors, and 8 skips documented below occur identically on **untouched** `App_api.kallah.in` `Dev_v01` commit `ff5d692889ac7f8bcb10669de90e11bf3e0b1824` (`Ran 420 tests in 82.277s — 350 passed, 36 failures, 26 errors, 8 skipped`). Zero unrelated business logic or pre-existing tests were silently modified. Every sync/core baseline suite (`test_phase0_sync` 12/12, `test_operational_sync` 36/36, `test_device_system_sync` 22/22, `test_app_updates` 31/31, `test_phase1_workflow` 13/13, `test_phase0_readiness` 9/9, `test_phase1_readiness` 2/2, `test_phase1_qa_preparation` 4/4, `test_dashboard_source_sync` 2/2) passes **100%** both before and after Wave 1A + Pre-Wave-1B Hardening.

---

## 1. Executive Breakdown (Exact Mathematical Accounting)

| Category | Failures | Errors | Skips | Root Cause Summary | Standalone Result |
|---|---:|---:|---:|---|---|
| **A. Cross-Test Global Monkeypatch Leakage** | 17 | 0 | 0 | Earlier test in alphabetical discovery mutates module-level auth/session stub (`device_id=21, user_id=31`) without restoring on teardown | **PASS 100% standalone** (`test_device_replacement`: 14/14 OK; `test_secret_recovery`: 11/11 OK) |
| **B. Stale SQLite Fixture DDL / Positional INSERT Drift** | 0 | 25 | 0 | Old test fixtures execute `ALTER TABLE ... ADD COLUMN` for columns already added to the shared base schema, or positional `INSERT INTO org_devices VALUES(...)` | Fails standalone (fixture DDL drift) |
| **C. Feature-Catalog / Policy Ceiling Expectation Drift** | 11 | 1 | 0 | Tests assert older module count (`15` vs `16`), older eligible feature count (`2` vs `3`), or older 403/409 denial expectations superseded by newer policy logic | Fails standalone (stale expectations) |
| **D. License Key Format & Onboarding Code Drift** | 4 | 0 | 0 | Tests assert legacy 4×4 license key regex instead of current `LC-XXXX-XXXX`, legacy `KAL-002001` onboarding code, or hit `503 ADMIN_UNAVAILABLE` in SQLite fixture | Fails standalone (format/fixture drift) |
| **E. Sales Changes Fixture Timestamp / Policy Drift** | 4 | 0 | 0 | SQLite fixture omits sale event timestamps (`409 SYNC_REBOOTSTRAP_REQUIRED`) and updated policy revision (`409 SYNC_POLICY_CHANGED`) | Fails standalone (fixture drift) |
| **F. Environment-Gated Live MySQL Suites** | 0 | 0 | 8 | Intentionally skipped via `unittest.skipUnless` when no disposable MySQL URL is configured | Expected skip in isolated sandbox |
| **TOTAL** | **36** | **26** | **8** | **Zero caused by Wave 1A or Wave 1B preparation** | Exact 36/36 & 26/26 match pre vs. post patch |

---

## 2. Detailed Catalog of All 36 Pre-Existing Failures

### Category A — Cross-Test Global Monkeypatch Leakage (17 Failures; PASS 100% Standalone)
- **`test_device_replacement.py` (16 failures in full discovery → 14/14 OK standalone):**
  - `F07`: `test_activation_preview_rejects_bad_credentials_without_claim_or_session` (`AssertionError: 21 != 1`)
  - `F08`–`F11`: `test_confirmation_tampering_and_missing_consent_never_rebind` (4 subtests: `fields=[]`, `['confirm_reconfigure']`, `['confirm_reconfigure', 'confirmation_token']`, `['confirm_reconfigure', 'confirmation_token', 'installation_instance_id']`; `AssertionError: 21 != 1`)
  - `F12`: `test_confirmed_reenrolment_late_key_failure_restores_old_binding_and_sessions` (`AssertionError: 21 != 1`)
  - `F13`: `test_employee_four_credentials_preview_and_confirmed_reenrolment` (`AssertionError: 21 != 1`)
  - `F14`–`F17`: `test_foreign_registration_wrong_license_wrong_password_and_platform_never_revoke` (4 subtests: `registered_device_id`, `activation_key`, `password`, `platform`; `AssertionError: 21 != 1`)
  - `F18`: `test_key_failure_rolls_back_source_revocation_claim_and_sessions` (`AssertionError: 21 != 1`)
  - `F19`: `test_normal_first_activation_works_before_replacement_migration` (`AssertionError: 21 != 1`)
  - `F20`: `test_registered_refresh_renews_expired_login_without_changing_activation_or_sqlite_key` (`AssertionError: 31 != 1`)
  - `F21`: `test_registered_refresh_survives_lost_reply_and_rotation_is_exactly_once` (`AssertionError: 21 != 1`)
  - `F22`: `test_signed_replacement_claim_revokes_a_only_after_success_and_retry_is_fixed` (`AssertionError: 21 != 1`)
- **`test_secret_recovery.py` (1 failure in full discovery → 11/11 OK standalone):**
  - `F34`: `test_normal_secret_endpoint_still_rejects_expired_token` (`AssertionError: 200 != 401`)
- **Root Cause:** An earlier test in full discovery stubs `auth.authenticate_access_token` (returning synthetic `{device_id: 21, user_id: 31}`) at module level without teardown restoration.

### Category C — Feature-Catalog / Policy Ceiling Expectation Drift (11 Failures)
- **`test_admin_branch_feature_overrides.py` (3 failures):**
  - `F01`: `test_branch_enable_cannot_override_explicit_global_plan_disable` (`200 != 409`)
  - `F02`: `test_signed_owner_role_and_user_denies_override_default_access` (`True is not false`)
  - `F03`: `test_signed_whole_module_switch_preserves_all_feature_rows` (`'ROLE_GRANTED' != 'MODULE_DISABLED'`)
- **`test_admin_management_regressions.py` (1 failure):**
  - `F04`: `test_module_catalog_metadata_requires_signed_approval` (catalog module label/count tuple changed to `('Billing & Sales', 2)`)
- **`test_admin_role_feature_batch.py` (2 failures):**
  - `F05`: `test_all_on_off_is_one_signed_approval_and_branch_scoped` (`eligible_features: 3 != 2`)
  - `F06`: `test_disabled_module_plan_scope_and_invalid_payload_rejected` (`200 != 409`)
- **`test_feature_policy.py` (2 failures):**
  - `F23`: `test_entire_module_off_and_restore_without_changing_grants` (`len(MODULES): 16 != 15`)
  - `F24`: `test_every_plan_needs_explicit_grant_and_cannot_exceed_ceiling` (`True is not false`)
- **`test_purchase_reads.py` (1 failure):**
  - `F28`: `test_live_branch_switch_and_tier_block_owner_and_detail_routes` (`200 != 403`)
- **`test_purchase_workflow.py` (1 failure):**
  - `F29`: `test_staff_can_explicitly_draft_but_unapproved_posting_is_denied` (`200 != 403`)
- **`test_supplier_directory_reads.py` (1 failure):**
  - `F35`: `test_shared_branch_tier_session_policy_protects_list_and_details` (`200 != 403`)

### Category D — License Key Format & Onboarding Code Drift (4 Failures)
- **`test_license_key_and_branch_invite.py` (1 failure):**
  - `F25`: `test_rotation_stores_ciphertext_and_requires_fresh_signed_reveal` — expects legacy `XXXX-XXXX-XXXX-XXXX`, current generator returns `LC-XXXX-XXXX`.
- **`test_platform_admin.py` (2 failures):**
  - `F26`: `test_08_rotation_digest_commit_once_and_claimed_device_binding_preserved` — expects legacy `XXXX-XXXX-XXXX-XXXX`, current generator returns `LC-XXXX-XXXX`.
  - `F27`: `test_08b_unclaimed_device_key_rotation_and_incomplete_binding_denied` — SQLite admin fixture returns `503 ADMIN_UNAVAILABLE` during unclaimed rotation approval.
- **`test_tenant_onboarding_and_credentials.py` (1 failure):**
  - `F36`: `test_create_generates_next_code_and_active_hashed_owner` — asserts `tenant_code == 'KAL-002001'`, actual response returns `''`.

### Category E — Sales Changes Fixture Timestamp / Policy Drift (4 Failures)
- **`test_sales_changes.py` (4 failures):**
  - `F30`: `test_pending_upi_delete_is_versioned_and_never_physically_erases_bill` (`409 SYNC_REBOOTSTRAP_REQUIRED: Sale event timestamp unavailable`)
  - `F31`: `test_pending_upi_draft_edit_updates_same_bill_amount_without_confirming_payment` (`409 SYNC_REBOOTSTRAP_REQUIRED: Sale event timestamp unavailable`)
  - `F32`: `test_same_id_versioned_note_correction_and_small_delta` (`409 SYNC_REBOOTSTRAP_REQUIRED: Sale event timestamp unavailable`)
  - `F33`: `test_scope_capabilities_and_strict_parameters` (`409 SYNC_POLICY_CHANGED: Renew current Sales authorization`)

---

## 3. Detailed Catalog of All 26 Pre-Existing Errors

### Category B — Stale SQLite Fixture DDL / Positional INSERT Drift (25 Errors)
- **`test_branch_devices.py` (2 errors: `E02`, `E03`):**
  - `test_explicit_feature_parent_tier_and_pinned_scope`, `test_scope_cursor_metadata_allowlist_and_current_registration`
  - Error: `OperationalError` on `ALTER TABLE org_devices ADD COLUMN platform TEXT` (duplicate column in SQLite fixture).
- **`test_device_qa_policy.py` (7 errors: `E04`–`E10`):**
  - `test_each_identity_and_mode_mutation_denies_even_when_repinned`, `test_grant_does_not_replace_real_plan_license_owner_or_session`, `test_missing_catalog_owner_diamond_loop_and_receipt_retries_preserve_global_tables`, `test_private_pin_expiry_and_explicit_override_audit`, `test_read_only_subset_and_unknown_features_never_gain_posting`, `test_revoked_policy_after_branch_lock_blocks_new_write_and_existing_receipt`, `test_window_cannot_outlive_license_and_returned_permission_is_capped`
  - Error: `OperationalError` on `ALTER TABLE org_tenants ADD COLUMN branch_code TEXT` (duplicate column in SQLite fixture).
- **`test_order_workflow.py` (5 errors: `E11`–`E15`):**
  - `test_create_accept_cash_invoice_once_with_original_order_link_and_stock_once`, `test_draft_versions_prepare_ready_cancel_preserve_lines_without_reservation`, `test_late_receipt_failure_rolls_back_invoice_stock_cash_and_order_then_replays_once`, `test_no_partial_advance_scope_injection_or_changed_quote_conversion`, `test_plan_role_parent_branch_and_receipt_revocation_are_current`
  - Error: `OperationalError` on `ALTER TABLE ops_documents ADD COLUMN source_document_id BIGINT` (duplicate column in SQLite fixture).
- **`test_pilot_authorization.py` (8 errors: `E16`–`E23`):**
  - `test_current_license_instance_plan_entitlement_and_membership_revocation`, `test_kill_switch_and_testing_flag_never_open_production`, `test_missing_changed_unpinned_and_expired_policy_deny_without_cache`, `test_non_allowlisted_identity_and_staff_never_gain_access`, `test_policy_permissions_and_audit_are_private_and_correlated`, `test_production_pilot_works_with_global_flags_off_and_keeps_real_authorization`, `test_read_only_policy_cannot_post_supplier_or_financial_actions`, `test_unknown_duplicate_and_unapproved_feature_rejected`
  - Error: `OperationalError` on `ALTER TABLE org_tenants ADD COLUMN branch_code TEXT` (duplicate column in SQLite fixture).
- **`test_stock_adjustments.py` (3 errors: `E24`–`E26`):**
  - `test_device_operation_and_sequence_collisions_never_post_again`, `test_scope_role_policy_and_production_gates`, `test_second_device_pulls_posted_stock_and_applies_staging_plan_gate`
  - Error: `OperationalError` on positional `INSERT INTO org_devices VALUES(22,7,11,1)` / `VALUES(22,7,11,3)` after `org_devices` table gained additional columns.

### Category C (Error) — Policy Override Response Shape Expectation (1 Error)
- **`test_admin_branch_feature_overrides.py` (`E01`):**
  - `test_tier_owner_scope_duplicate_and_plan_denial` — raises `KeyError: 'error'` when accessing `response['error']` on a `200` response caused by the same policy precedence drift as `F01`–`F03`.

---

## 4. Environment-Gated Skipped Tests (8 Skips)

All 8 skips are live-MySQL test suites gated on disposable MySQL environment variables:
1. `test_device_qa_mysql.DeviceQaMysqlTests` (1 skip) — `'No disposable approved-schema MySQL URL'`
2. `test_phase0_mysql.Phase0MysqlConcurrencyTests` (1 skip) — `'No disposable Phase-0 MySQL test URL provided'`
3. `test_phase1_mysql.Phase1MysqlTests` (1 skip) — `'No disposable Phase1 MySQL URL'`
4. `test_phase1_schema_mysql.Phase1ApprovedSchemaMysqlTests` (1 skip) — `'No disposable approved-schema MySQL URL'`
5. `test_phase1_schema_mysql.ProductionPilotApprovedSchemaMysqlTests` (1 skip) — `'No disposable approved-schema MySQL URL'`
6. `test_purchase_mysql.PurchaseMysqlTests` (1 skip) — `'No newly owned disposable Purchase MySQL schema'`
7. `test_stock_mysql.StockMysqlTests` (1 skip) — `'No disposable Phase-0 MySQL test URL provided'`
8. `test_supplier_mysql.SupplierMysqlTests` (1 skip) — `'No disposable Phase-0 MySQL test URL provided'`

---

## 5. Governance Disposition

- **Do NOT touch these tests or unrelated business logic during Wave 1B.** Any remediation of Categories A–E must be proposed and approved as a separate test-hygiene or functional patch after explicit owner review of whether each expectation drift reflects intentional product evolution or an unintended regression in upstream `Dev_v01`.
