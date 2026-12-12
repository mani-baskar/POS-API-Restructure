# KALLAH POS (`Dev_v01`) — Non-Destructive Rollback Runbook

> **Repository:** `mani-baskar/App_Kallah_POS`  
> **Branch Scope:** `Dev_v01` ONLY  
> **Locked Wave 0 Baseline SHA:** `657d031d185d3608e74cf4e13cfba7fe02b98a8c` (`2026-12-12 07:30:42 +0530`)  
> **Safety Mandate (Safeguards #2, #3, #14):** Rollback MUST strictly preserve existing SQLCipher encrypted databases, encryption keys, device activation state, signed offline leases (`sys_policy_leases`), and all pending outbox records (`syn_replica_commands`).

---

## 1. Strictly Forbidden Actions During Rollback

NEVER execute any of the following during rollback:
- **NO** `git reset --hard` on pushed/shared commits
- **NO** `git clean -fd` or `git clean -fdx` (can delete untracked local config, backups, or build artifacts)
- **NO** `adb uninstall` or Android "Clear Storage / Clear Data" (destroys SQLCipher DB, activation, and pending outbox)
- **NO** deletion of Windows `%LOCALAPPDATA%` / `%APPDATA%` `.dev` database or secure device store files
- **NO** manual deletion or truncation of `syn_replica_commands`, `syn_replica_checkpoints`, or `syn_replica_identity`
- **NO** edits to `Tst_v01`, `Prd_v01`, `release_channel.dart` channel value, or production R2 manifests

---

## 2. Scenario A — Rollback Local Uncommitted Changes (Non-Destructive Stash)

Use this if local edits on `Dev_v01` have **not** been committed yet:

```powershell
# 1. Verify branch is strictly Dev_v01 and releaseChannel is still 'dev'
$branch = git rev-parse --abbrev-ref HEAD
if ($branch -ne "Dev_v01") { throw "Abort: expected Dev_v01, found $branch" }
Get-Content lib/core/config/release_channel.dart

# 2. Save all local edits (including untracked files) safely into a named stash
git stash push -u -m ("pos-wave-rollback-backup-" + (Get-Date -Format "yyyyMMdd-HHmmss"))

# 3. Verify clean status at baseline commit (zero local device data touched)
git status --short
git rev-parse HEAD
```

---

## 3. Scenario B — Rollback a Committed Wave on `Dev_v01` (Safe `git revert`)

Use this if a wave commit was already committed and/or pushed to `origin/Dev_v01`:

```powershell
# 1. Verify strictly Dev_v01 and clean working tree
$branch = git rev-parse --abbrev-ref HEAD
if ($branch -ne "Dev_v01") { throw "Abort: expected Dev_v01, found $branch" }
git status --short

# 2. Inspect recent commits to locate exact wave SHA(s)
git log --oneline -n 10

# 3. Create a clean forward revert commit (never rewrites history)
# Replace <WAVE_COMMIT_SHA> with the exact commit hash
git revert --no-edit <WAVE_COMMIT_SHA>

# 4. Verify channel pin, analyzer, and core offline/sync tests
Get-Content lib/core/config/release_channel.dart
flutter analyze
flutter test test/release_channel_test.dart test/sqlite_system_sync_test.dart test/secret_db_service_test.dart

# 5. Push forward revert commit to origin/Dev_v01 ONLY
git push origin Dev_v01
```

---

## 4. Scenario C — Safe Device App Re-Install After Code Rollback (Preserving SQLCipher & Outbox)

Because Phase 1 waves do **not** perform destructive SQLite schema changes:

- **Android (DEV device):** Install the reverted DEV APK **in-place** using `adb install -r <reverted-dev.apk>` (the `-r` flag upgrades/replaces the APK while **preserving** app data, SQLCipher DB, activation credentials, and pending `syn_replica_commands` outbox rows). If a versionCode downgrade is ever required on a debug DEV build, use `adb install -r -d <reverted-dev.apk>` — **never** `adb uninstall`.
- **Windows (DEV desktop):** Close the running DEV POS app cleanly (wait for any in-flight SQLite transaction to finish), replace only the application executable/bundle directory with the reverted DEV build, and keep the entire `.dev` user data directory, SQLCipher database file, and secure device store untouched.
- **First Launch Check After Rollback:**
  1. Confirm app opens directly into existing DEV activation without asking to re-activate.
  2. Confirm SQLCipher database opens cleanly and existing bills/customers/products are visible offline.
  3. Confirm any previously pending `syn_replica_commands` rows remain intact and resume syncing cleanly on reconnect.

---

## 5. Post-Rollback Verification Checklist

- [ ] `git rev-parse --abbrev-ref HEAD` is `Dev_v01`
- [ ] `lib/core/config/release_channel.dart` still equals `const releaseChannel = 'dev';`
- [ ] `flutter analyze` and core sync/SQLCipher tests pass
- [ ] Existing SQLCipher DB opens without re-activation or data loss
- [ ] Pending `syn_replica_commands` outbox rows remain intact and sync cleanly without duplicates
- [ ] `Tst_v01` and `Prd_v01` show zero changes
