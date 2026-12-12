# POS Baseline Refresh (`App_Kallah_POS` — `Dev_v01`)

> **Read-Only Reference:** `https://github.com/mani-baskar/App_Kallah_POS` (`Dev_v01`) was inspected strictly read-only. No commits, pushes, edits, or Flutter builds were applied to the original repository.

---

## 1. Baseline Commit Refresh

| Field | Previous Baseline (Wave 0 Rev 2) | Refreshed Baseline (Pre-Wave-1B) |
|---|---|---|
| Branch | `Dev_v01` | `Dev_v01` |
| Commit SHA | `657d031d185d3608e74cf4e13cfba7fe02b98a8c` | **`0c7fad0d4ffaa4fd209ca59b12d99debf8eb847f`** |
| Commit Timestamp | `2026-12-12 07:30:42 +0530` | `2026-12-12 09:46:21 +0530` |
| Commit Subject | `fix(dev): keep record sync results visible above details` | `feat(dev): add Send Error button to Record sync dialog` |
| Dart Source Files (`lib/**/*.dart`) | 150 | 150 |
| Dart Test Files (`test/**/*.dart`) | 35 | 35 |
| Core Engine / Sync Service Files | 17 | 17 |

---

## 2. Exact Commit Delta (`657d031..0c7fad0` — 5 Commits, 11 Files, +406 / -38 Lines)

1. `672f26e52ac990597f5e8469e4cf19aa9aaa0126` (`07:41:42 +0530`) — `test(dev): record live customer and bill cloud verification`
2. `b7dfe1b6bf17e4a45e297c8d5b5e4d772cf110de` (`07:52:39 +0530`) — `fix(dev): retain unchanged held bill lines at checkout`
3. `c7d2b74afd67f6eedb9bc5347ae03c797aec2f7e` (`07:53:09 +0530`) — `chore(dev): preserve checkout test line endings`
4. `a61e6c26612c22f1d1334cabb083d937f1af9874` (`09:06:35 +0530`) — `fix(dev): show distinct record sync status and diff details`
5. `0c7fad0d4ffaa4fd209ca59b12d99debf8eb847f` (`09:46:21 +0530`) — `feat(dev): add Send Error button to Record sync dialog`

### Modified Files in `657d031..0c7fad0`
- Sync & Control Engines:
  - `lib/core/common/sync/business_transaction/business_transaction_engine.dart` (+115 / -1) — record-check diff handling + `report-issue` error submission integration
  - `lib/core/common/controlling/controlling_engine.dart` (+45 / -1) — controlling facade wiring for record sync check & error report
- Feature Services & Pages:
  - `lib/features/sales/sales_service.dart` (+55 / -12) — held bill line retention on checkout + record sync error reporting
  - `lib/features/sales/sales_history_page.dart` (+11)
  - `lib/features/sales/sales_hold_recurring_page.dart` (+5)
  - `lib/features/customers/customers_service.dart` (+15)
  - `lib/features/customers/customers_page.dart` (+14 / -1)
- Shared UI & Tests & Docs:
  - `lib/ui_kit/ui_kit.dart` (+100 / -6) — Record sync dialog distinct status, diff view, and Send Error button
  - `test/sales_billing_test.dart` (+14) — held bill checkout line-retention test
  - `.ai/PROJECT_CONTEXT.md` (+36 / -7), `Testing Check list.md` (+6)

### Architectural Impact on Upcoming POS Sync/UI Waves
- The POS client now actively calls both `POST /api/v1/sync/v2/record-check` (expecting bounded `diff` and `reason` details) and `POST /api/v1/sync/v2/report-issue` from `business_transaction_engine.dart` / `controlling_engine.dart`.
- All 6 POS sync domains remain mapped to their existing engines (zero changes to SQLCipher encryption, offline-first outbox, or activation-based DEV/TST/PRD routing):
  - **System Sync:** `lib/core/common/sync/system_sync/system_sync_engine.dart`
  - **Business & Financial v2 Sync:** `lib/core/common/sync/business_transaction/business_transaction_engine.dart`
  - **Infrastructure Sync:** `lib/core/common/sync/infrastructure/infrastructure_engine.dart`
  - **Media Sync:** `lib/core/common/image_process/media_sync_service.dart` + `lib/core/common/voice_model/voice_neural_engine.dart`
  - **Settings & Policy:** `lib/core/common/sync/sync_policy.dart` + `lib/core/common/controlling/controlling_engine.dart`
  - **Sync UI Entry:** `lib/features/administration/backup_sync_page.dart`

---

## 3. Owner Read-Only PowerShell Baseline Commands (Pending Execution on Owner Workstation)

> **Verification Status:** **PENDING OWNER EXECUTION** (Flutter SDK is not installed in the ephemeral sandbox; never marked as passed).

```powershell
# Run on a clean, read-only checkout of App_Kallah_POS @ Dev_v01 (0c7fad0)
git rev-parse HEAD
git status --short
flutter --version
flutter analyze
flutter test
```
