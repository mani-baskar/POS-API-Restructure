# KALLAH API (`Dev_v01`) — Non-Destructive Rollback Runbook

> **Repository:** `dnatechy/App_api.kallah.in`  
> **Branch Scope:** `Dev_v01` ONLY  
> **Locked Wave 0 Baseline SHA:** `86d080a829dd0024b361fcb5b51fe814a0749b91`  
> **Safety Mandate (Safeguards #3, #4, #14):** Rollback MUST NEVER execute destructive Git resets on shared history (`git reset --hard`), destructive directory cleanups (`git clean -fd`), database drops/truncations, encryption/signing key rotations, or any edits to `Hosting_v01`, `Test_v01`, `prd_v01`, `Publish`, or shared `.env`.

---

## 1. Golden Rules Before Any Rollback

1. **Preserve All Data & State:** Never drop or truncate tables in `dnatechy_kallah`, never delete `ops_replica_log` idempotency rows, never revoke active DEV device sessions, and never delete `kallah-dev` R2 objects.
2. **Preserve Fast-Forward Compatibility:** `Hosting_v01`'s `Scripts/hosting/deploy.sh --dev` enforces **fast-forward-only** updates (`git merge --ff-only`). Therefore, reverting any pushed `Dev_v01` wave MUST use **`git revert`** (which creates a new forward commit restoring prior code) rather than `git reset --hard` + force-push.
3. **Strict Branch & Env Isolation:** Confirm `git rev-parse --abbrev-ref HEAD` equals `Dev_v01` before running any command. Never touch `Hosting_v01`, `Test_v01`, `prd_v01`, `Publish`, or shared `.env`.

---

## 2. Scenario A — Rollback Local Uncommitted Changes (Safe Non-Destructive Stash)

Use this if a wave has been applied locally on Windows but **not yet committed** and you want to return cleanly to the previous commit without deleting your work:

```powershell
# Verify branch is strictly Dev_v01
$branch = git rev-parse --abbrev-ref HEAD
if ($branch -ne "Dev_v01") { throw "Abort: expected Dev_v01, found $branch" }

# Save local edits safely into a named stash (includes untracked files; nothing is permanently deleted)
git stash push -u -m ("wave-rollback-backup-" + (Get-Date -Format "yyyyMMdd-HHmmss"))

# Confirm clean status at baseline commit
git status --short
git rev-parse HEAD
```

---

## 3. Scenario B — Rollback a Committed Wave on `Dev_v01` (Fast-Forward Safe `git revert`)

Use this if a wave commit (e.g., Wave 1A or Wave 1B) was committed and/or pushed to `origin/Dev_v01` and needs to be rolled back safely without breaking cPanel fast-forward deployment:

```powershell
# 1. Confirm strictly Dev_v01 and clean working tree
$branch = git rev-parse --abbrev-ref HEAD
if ($branch -ne "Dev_v01") { throw "Abort: expected Dev_v01, found $branch" }
git status --short

# 2. Inspect recent commits to identify exact SHA(s) to revert (newest first)
git log --oneline -n 10

# 3. Revert the target wave commit(s) cleanly without rewriting history
# Replace <WAVE_COMMIT_SHA> with the exact commit hash (or range OLDER..NEWER)
git revert --no-edit <WAVE_COMMIT_SHA>

# 4. Re-verify bytecode compilation and isolated test suite before pushing
python -m compileall -q app .ai/tests .ai/scripts
$env:PYTHONPATH = ".;.ai/scripts"
python -m unittest discover -s .ai/tests -p "test_*.py" -v

# 5. Push forward revert commit to origin/Dev_v01 ONLY
git push origin Dev_v01
```

---

## 4. Scenario C — Rollback Hosted DEV API Sector (cPanel, `Dev_v01` Child Only)

Because `git revert` produces a clean **fast-forward** commit on `origin/Dev_v01`, the existing cPanel DEV deployment flow rolls back the `dev` child worker cleanly **without modifying `Hosting_v01`, `tst`, `prd`, `Publish`, or shared `.env`**:

```bash
# Run on cPanel ONLY after pushing the fast-forward git revert commit to origin/Dev_v01:
cd ~/api.kallah.in
git -C ~/api.kallah.in branch --show-current        # Must print: Hosting_v01
git -C ~/api.kallah.in/dev branch --show-current    # Must print: Dev_v01

# Fast-forward update ONLY the dev child checkout (does NOT touch tst, prd, Hosting_v01, or .env)
bash Scripts/hosting/deploy.sh --dev
```

---

## 5. Post-Rollback Verification Checklist

- [ ] `git rev-parse --abbrev-ref HEAD` is `Dev_v01`
- [ ] `python -m compileall -q app .ai/tests .ai/scripts` passes
- [ ] Isolated API unit/sync/admin suites pass
- [ ] `GET https://api.kallah.in/dev/api/v1/health` returns `200` with `"environment": "dev"`
- [ ] Existing DEV device activation, `dnatechy_kallah` tables, `ops_replica_log` idempotency history, and `kallah-dev` R2 objects remain 100% intact
- [ ] `Hosting_v01`, `Test_v01`, `prd_v01`, `Publish`, and shared `.env` show zero diff
