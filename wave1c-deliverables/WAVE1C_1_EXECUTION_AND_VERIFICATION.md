# Wave 1C Sub-Step 1C-1 — Execution Manifest, Static Verification & Owner Flutter Gate

> **MANDATORY STOP-AND-VERIFY GATE:**
> - **Sub-Step `1C-1` ONLY has been executed.** Sub-Step `1C-2` has **NOT** been started.
> - **Work Location:** Strictly isolated inside `POS-API-Restructure/wave1c-deliverables/`.
> - **Untouched Guarantees:** Original repositories (`App_Kallah_POS`, `App_api.kallah.in`), `wave0-deliverables/`, `wave1a-deliverables/`, `wave1b-deliverables/`, `wave1c-deliverables/api_alignment_eeae347/`, hosting, databases, R2 buckets, shared environment configs, SQLCipher, activation, pending outbox, permissions, and all Phase 2 UI / `3c6cc3e` customer/supplier billing & printing files are **100% untouched**.
> - **Honest Verification Status:** Static Dart import/DAG/privacy/symbol-parity, verbatim code-body preservation, forward `git apply`, and reverse rollback checks are **VERIFIED PASS** in this isolated sandbox. Flutter SDK is not installed in this Linux container; therefore **both untouched baseline Flutter checks and patched `1C-1` Flutter checks are explicitly marked `PENDING OWNER EXECUTION`** (never treated as passed).

---

## 1. Approved Baselines & Preserved Artifact Integrity

| Component | Exact Reference / Artifact | Status | SHA-256 |
|---|---|---|---|
| POS `Dev_v01` Base | `App_Kallah_POS` `3c6cc3e2291690dbd56b924bb9ae3af11800e44f` (`feat(dev): print customer and supplier billing details`) | Read-only baseline | — |
| API `Dev_v01` Base | `App_api.kallah.in` `eeae347af887c2847e51582365cb403a6cac258e` (`fix(dev): sync customer and supplier billing profiles`) | Verified read-only baseline | — |
| API Patch 1 (Untouched) | `wave1a-deliverables/wave1a_api_dev.patch` | Preserved untouched | `e4b0715badef8d4d2d5e414b0f9c9dd1c9989bccc05250d0f09d7097eb67df33` |
| API Patch 2 (Untouched) | `wave1b-deliverables/wave1a_hardening_ff5d692.patch` | Preserved untouched | `e639c03d9c6458692d97204925a8ccb2d4ef67273ab8f5ae8638a2a7c0413215` |
| API Patch 3 (Aligned, Untouched) | `wave1c-deliverables/api_alignment_eeae347/wave1b_api_dev_aligned_eeae347.patch` | Verified on `eeae347` (`0` regressions) | `c15f831afb32768d1be54a84dc1ddf5ca50a413a0b2cbbf55f397c931e89c767` |
| API Wave 1B Original (Untouched) | `wave1b-deliverables/wave1b_api_dev.patch` | Preserved untouched (`707f5a6`) | `1ab9ffe4044f97b970fd2516f90ba2d26f59126478c1e36678a9ad0b0c4afd01` |
| **POS `1C-1` Checkpoint Patch (NEW)** | **`wave1c-deliverables/checkpoints/wave1c_1_policy_and_system_sync.patch`** (`92,131` bytes, `7 files changed, +1266 / -1255`) | **Generated & rollback-verified** | **`fa3262f95e1e66c0a8604bd76c3c3ccff99ca3d41d079207dd8461e9fa5a00d0`** |

---

## 2. Sub-Step `1C-1` Exact File Manifest (`5` Created + `2` Modified = `7` POS Files)

All 7 files are also staged verbatim under `wave1c-deliverables/App_Kallah_POS/` for direct GitHub code review (verified `7/7` byte-for-byte identical to applying `checkpoints/wave1c_1_policy_and_system_sync.patch` on `3c6cc3e`).

| # | Action | Target POS Path | Lines | Exported / Owned Symbols | Staged File SHA-256 |
|---:|---|---|---:|---|---|
| 1 | **MODIFIED** | `lib/core/common/sync/sync_policy.dart` | 3 | Thin barrel compatibility facade exporting `policy/kallah_crypto.dart`, `policy/table_policy.dart`, `policy/write_lease_authority.dart` (preserves all `7/7` public types for `18` `lib/` + `4` `test/` callers) | `cbb22e024249d1e3999ffb0e5554b2a532d8ea6275e3d961574069b6c4dee0d7` |
| 2 | **CREATED** | `lib/core/common/sync/policy/table_policy.dart` | 539 | `TableClass`, `TablePolicy`, `SyncPolicy` (`sync_policy.dart` L9–L545 verbatim) | `1b24641dd7029a96d50ed425318b59f568004699ccf528e1d053bd6f2772447a` |
| 3 | **CREATED** | `lib/core/common/sync/policy/kallah_crypto.dart` | 245 | `KallahCrypto` (`sync_policy.dart` L547–L789 verbatim; pure `dart:typed_data`) | `74eeced1efecf414b144cd010b93e5e7cd98bbf7463995f7c4857f6650222b26` |
| 4 | **CREATED** | `lib/core/common/sync/policy/write_lease_authority.dart` | 241 | `SignedEnvelopeVerifier`, `VerifiedWriteLease`, `WriteLeaseAuthority` (`sync_policy.dart` L791–L1024 verbatim) | `76f3c5ce3e5183eb6d1f35cac316ada2b6fcc2176d8c73464b61b522f9cd7c7f` |
| 5 | **MODIFIED** | `lib/core/common/sync/system_sync/system_sync_engine.dart` | 889 | `SystemSyncEngine` (`L71–L934` verbatim) + imports `system_sync_models.dart` + compatibility facade `export 'system_sync_models.dart'; export 'system_sync_widgets.dart';` (moved `flutter/material.dart` & `notification_models.dart` imports out so zero unused imports remain; preserves all `4/4` public types for `7` `lib/` + `2` `test/` callers) | `5ed337855459a793d2dd86c621d45cd80e5a72575eeb5456b015118a1a85ee8a` |
| 6 | **CREATED** | `lib/core/common/sync/system_sync/system_sync_models.dart` | 48 | `SystemNotice` (`system_sync_engine.dart` L24–L69 verbatim; breaks engine/widget cycle) | `f189bd50188c452f5bc149bf337956cd55492503e7cfb004a937886aa204ae35` |
| 7 | **CREATED** | `lib/core/common/sync/system_sync/system_sync_widgets.dart` | 187 | `SystemSyncLoadingLine`, `_SystemSyncLoadingLineState`, `SystemNoticeBar` (`system_sync_engine.dart` L936–L1117 verbatim; imports `system_sync_models.dart` only) | `55c74e5a6f12e80b176d95af20bc8209739e6cb23d6b3d28a2a1285ff254b1e3` |

### Verified `1C-1` Dependency DAG (Zero Circular Imports)
```text
sync_policy.dart (barrel facade)
 ├── export -> policy/table_policy.dart           -> device_data_access/device_data_access_policy.dart
 ├── export -> policy/kallah_crypto.dart          -> (dart:typed_data only)
 └── export -> policy/write_lease_authority.dart  -> policy/kallah_crypto.dart

system_sync/system_sync_engine.dart (engine + compatibility facade)
 ├── import + export -> system_sync/system_sync_models.dart  -> notification/notification_models.dart
 ├── export          -> system_sync/system_sync_widgets.dart -> system_sync/system_sync_models.dart
 └── import          -> sync_policy.dart (and existing activation/config/database imports)
```
- **Zero edge** from `system_sync_widgets.dart` back to `system_sync_engine.dart`.
- **Zero edge** from `system_sync_models.dart` back to `system_sync_engine.dart` or `system_sync_widgets.dart`.
- **Zero edge** from any `policy/*` submodule back to `sync_policy.dart`.

---

## 3. Verification Matrix (Strictly Separating Verified vs. Pending Owner Execution)

| Check | Scope | Result | Status |
|---|---|---|---|
| Forward `git apply --check` & `git apply` | Isolated `App_Kallah_POS@3c6cc3e` | Clean apply (`7 files changed, +1266 / -1255`) | **VERIFIED PASS** |
| Staged file byte parity | `wave1c-deliverables/App_Kallah_POS/**` vs. patched clone | `7/7 EXACT_MATCH` | **VERIFIED PASS** |
| Scope containment (`git status --porcelain`) | Entire POS repo | Exactly 2 modified + 5 created; **0** unrelated files touched (`3c6cc3e` billing/printing, SQLCipher, activation, outbox, env, `pubspec.yaml`, all `35` tests untouched) | **VERIFIED PASS** |
| Relative import & export resolution | All Dart files under `lib/core/common/sync/**` | 100% resolved to existing files on disk | **VERIFIED PASS** |
| Circular import (DAG) DFS scan | All Dart files under `lib/core/common/sync/**` | `0` circular imports | **VERIFIED PASS** |
| Cross-class private symbol leak scan | All 7 touched files | `0` cross-class `_` leaks | **VERIFIED PASS** |
| Facade public symbol export parity | `sync_policy.dart` & `system_sync_engine.dart` | `7/7` (`sync_policy.dart`) & `4/4` (`system_sync_engine.dart`) `EXACT_MATCH` | **VERIFIED PASS** |
| Verbatim code-body preservation | Extracted bodies vs. original `3c6cc3e` bodies | `100%_BYTE_IDENTICAL` for both `sync_policy` and `system_sync` | **VERIFIED PASS** |
| Unused-import hygiene | `system_sync_engine.dart` & all 5 extracted files | `flutter/material.dart` & `notification_models.dart` cleanly moved out of `system_sync_engine.dart`; every remaining import verified actively referenced | **VERIFIED PASS** |
| Reverse rollback (`git apply --reverse --check` + `git apply --reverse`) | Isolated `App_Kallah_POS@3c6cc3e` | `CLEAN_ZERO_DIFF`; all 5 new files & `policy/` dir cleanly removed | **VERIFIED PASS** |
| **Untouched POS Baseline Flutter Verification** | Clean `App_Kallah_POS@3c6cc3e` (`flutter analyze` + `flutter test`) | Flutter SDK unavailable in container | **PENDING OWNER EXECUTION** |
| **Patched `1C-1` Flutter Analyze & Targeted Tests** | Isolated `3c6cc3e` + `wave1c_1_policy_and_system_sync.patch` | Flutter SDK unavailable in container | **PENDING OWNER EXECUTION** |

---

## 4. Mandatory Forward Governance Safeguards Carried Into `1C-2`..`1C-5`

- **Cross-Device Trace Scope Preservation:** All subsequent tracing (`1C-3`, `1C-4`, `1C-5`) preserves explicit `(env, tenant_uid, branch_uid, replica_epoch)` scope on every cross-device correlation record alongside `change_seq` and `(aggregate_kind, aggregate_uid, revision)`.
- **Honest Media & Telemetry Reporting:** Unconfirmed R2 media manifest entries (`r2_manifest_committed` vs. unverified remote object integrity) and unavailable or degraded telemetry (`UNVERIFIED`, `NOT_APPLICABLE`, `DEGRADED`) are never classified as verified success.
- **No Unapproved Scope:** Zero tracing hooks, zero `business_transaction_engine.dart` edits, zero UI layout restructuring, zero database/R2/hosting changes exist in `1C-1`.

---

## 5. Owner Read-Only Windows PowerShell Verification & Rollback Commands (Pending Execution)

> Run on an **isolated local working copy** of `App_Kallah_POS` at `Dev_v01` (`3c6cc3e2291690dbd56b924bb9ae3af11800e44f`). Never run against your original repository or active production/dev SQLCipher data directory.

### Step A — Verify Untouched POS Baseline (`3c6cc3e`) First (Read-Only)
```powershell
# 1. Confirm exact baseline commit and clean working tree in an isolated local clone
git rev-parse HEAD
# Expected: 3c6cc3e2291690dbd56b924bb9ae3af11800e44f
git status --short
flutter --version

# 2. Verify untouched baseline before applying 1C-1
flutter analyze
flutter test `
  test/sqlite_system_sync_test.dart `
  test/media_sync_engine_test.dart `
  test/administration_module_test.dart `
  test/device_data_request_engine_test.dart `
  test/widget_test.dart `
  test/sales_billing_test.dart `
  test/purchase_module_test.dart `
  test/print_engine_test.dart
```

### Step B — Apply & Verify Sub-Step `1C-1` Patch on the Isolated Clone
```powershell
$PatchPath = "<PATH_TO_POS_API_RESTRUCTURE>\wave1c-deliverables\checkpoints\wave1c_1_policy_and_system_sync.patch"

# 1. Verify patch SHA-256 matches fa3262f95e1e66c0a8604bd76c3c3ccff99ca3d41d079207dd8461e9fa5a00d0
(Get-FileHash -Algorithm SHA256 $PatchPath).Hash.ToLower()

# 2. Dry-run and apply 1C-1 patch
git apply --check $PatchPath
git apply $PatchPath
git status --short

# 3. Run mandatory 1C-1 Flutter analyze & targeted tests (plus 3c6cc3e billing/print preservation checks)
flutter analyze
flutter test `
  test/sqlite_system_sync_test.dart `
  test/media_sync_engine_test.dart `
  test/administration_module_test.dart `
  test/device_data_request_engine_test.dart `
  test/widget_test.dart `
  test/sales_billing_test.dart `
  test/purchase_module_test.dart `
  test/print_engine_test.dart
```

### Step C — Non-Destructive Rollback Verification (Preserves SQLCipher DB, Activation & Pending Outbox)
```powershell
# Reverts ONLY the 7 source files touched by 1C-1; never touches SQLCipher files, activation store, or outbox rows
git apply --reverse --check $PatchPath
git apply --reverse $PatchPath
git status --short
# Expected: empty output (exact clean 3c6cc3e baseline restored)
```

---

**STOPPED AT SUB-STEP `1C-1` GATE.** Awaiting owner `flutter analyze` + targeted `flutter test` confirmation and independent GitHub review (>95%) before starting Sub-Step `1C-2`.
