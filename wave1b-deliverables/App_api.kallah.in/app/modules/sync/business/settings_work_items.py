"""Sync v2 branch settings, work items, and direct branch-setting change recording."""
from __future__ import annotations

import hashlib
import json

from sqlalchemy import text

from app.core.errors import ApiError
from app.modules.sync.shared.primitives import _lock_clause
from app.modules.sync.v2.context import _v2_ensure_epoch, _v2_has_schema


def _v2_apply_branch_settings(db, scope, aggregate_uid, body_obj, base_revision, now_ms):
    from uuid import uuid4
    from app.modules.devices.system_sync import REPLICABLE_BRANCH_SETTING_KEYS
    if body_obj.get("action") != "upsert":
        return "REJECTED", None, None, None
    setting_code = str(body_obj.get("setting_code") or "").strip()
    value = body_obj.get("value")
    if setting_code not in REPLICABLE_BRANCH_SETTING_KEYS or not isinstance(value, dict):
        return "REJECTED", None, None, None
    identity = db.execute(text("""
        SELECT record_uid, host_key, server_revision
        FROM syn_replica_identity
        WHERE tenant_id=:tid AND branch_id=:bid AND entity_kind='branch_settings' AND entity_uid=:uid
    """), {"tid": scope["tid"], "bid": scope["bid"], "uid": aggregate_uid}).mappings().first()

    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    existing = db.execute(text("""
        SELECT record_uid, config_version, value_json
        FROM ops_branch_settings
        WHERE tenant_id=:tid AND branch_id=:bid
          AND owner_scope='BRANCH' AND setting_code=:code
        LIMIT 1
    """), {**scope, "code": setting_code}).mappings().first()
    known_rev = (
        int(identity["server_revision"])
        if identity is not None
        else (int(existing["config_version"]) if existing is not None else 0)
    )
    if base_revision != known_rev:
        return "CONFLICT", None, None, None
    before_img = dict(existing) if existing is not None else None
    if existing is None:
        host_uid = aggregate_uid[:128]
        cfg_ver = 1
        db.execute(text("""
            INSERT INTO ops_branch_settings
            (tenant_id, branch_id, record_uid, setting_code, owner_scope,
             config_version, value_json, record_version, modified_at_ms, deleted_at_ms)
            VALUES (:tid, :bid, :ruid, :code, 'BRANCH', 1, :vjson, 1, :now, NULL)
        """), {**scope, "ruid": host_uid, "code": setting_code, "vjson": encoded, "now": now_ms})
    else:
        host_uid = str(existing["record_uid"])
        cfg_ver = int(existing["config_version"]) + 1
        db.execute(text("""
            UPDATE ops_branch_settings
            SET value_json=:vjson, config_version=:cver,
                record_version=record_version+1, modified_at_ms=:now, deleted_at_ms=NULL
            WHERE branch_id=:bid AND record_uid=:ruid
        """), {"vjson": encoded, "cver": cfg_ver, "now": now_ms,
               "bid": scope["bid"], "ruid": host_uid})

    new_rev = known_rev + 1
    if identity is None:
        db.execute(text("""
            INSERT INTO syn_replica_identity
            (tenant_id, branch_id, record_uid, entity_kind, entity_uid, host_key,
             server_revision, record_version, modified_at_ms)
            VALUES (:tid, :bid, :ruid, 'branch_settings', :uid, :hkey, :srev, 1, :now)
        """), {**scope, "ruid": str(uuid4()), "uid": aggregate_uid,
               "hkey": host_uid, "srev": new_rev, "now": now_ms})
    else:
        db.execute(text("""
            UPDATE syn_replica_identity
            SET host_key=:hkey, server_revision=:srev,
                record_version=record_version+1, modified_at_ms=:now
            WHERE branch_id=:bid AND entity_kind='branch_settings' AND entity_uid=:uid
        """), {"bid": scope["bid"], "hkey": host_uid, "srev": new_rev,
               "now": now_ms, "uid": aggregate_uid})
    aggregate = {
        "setting_code": setting_code,
        "owner_scope": "BRANCH",
        "config_version": cfg_ver,
        "value": value,
        "deleted": False,
    }
    return "APPLIED", new_rev, aggregate, before_img


def _v2_apply_work_items(db, scope, aggregate_uid, body_obj, base_revision, now_ms):
    from uuid import uuid4
    action = body_obj.get("action")
    if action not in ("upsert", "cancel"):
        return "REJECTED", None, None, None
    identity = db.execute(text("""
        SELECT record_uid, host_key, server_revision
        FROM syn_replica_identity
        WHERE tenant_id=:tid AND branch_id=:bid AND entity_kind='work_items' AND entity_uid=:uid
    """), {"tid": scope["tid"], "bid": scope["bid"], "uid": aggregate_uid}).mappings().first()

    existing = db.execute(text("""
        SELECT record_uid, source_kind, source_uid, action_code, state,
               requested_by, assignee_uid, reason, request_key, record_version
        FROM ops_work_items
        WHERE tenant_id=:tid AND branch_id=:bid AND record_uid=:ruid
        LIMIT 1
    """), {**scope, "ruid": aggregate_uid}).mappings().first()
    known_rev = (
        int(identity["server_revision"])
        if identity is not None
        else (int(existing["record_version"]) if existing is not None else 0)
    )
    if base_revision != known_rev:
        return "CONFLICT", None, None, None
    before_img = dict(existing) if existing is not None else None

    if action == "cancel":
        if existing is None:
            return "REJECTED", None, None, None
        db.execute(text("""
            UPDATE ops_work_items
            SET state='CANCELLED', record_version=record_version+1, modified_at_ms=:now
            WHERE tenant_id=:tid AND branch_id=:bid AND record_uid=:ruid
        """), {**scope, "ruid": aggregate_uid, "now": now_ms})
    else:
        fields = body_obj.get("fields")
        if not isinstance(fields, dict):
            return "REJECTED", None, None, None
        source_kind = str(fields.get("source_kind") or "").strip()[:64]
        source_uid = str(fields.get("source_uid") or "").strip()[:128]
        action_code = str(fields.get("action_code") or "").strip()[:64]
        state = str(fields.get("state") or "PENDING_REVIEW").strip()[:64]
        requested_by = str(fields.get("requested_by") or f"user:{scope['uid']}").strip()[:128]
        assignee_uid = fields.get("assignee_uid")
        if assignee_uid is not None:
            assignee_uid = str(assignee_uid).strip()[:128] or None
        decided_by = fields.get("decided_by")
        if decided_by is not None:
            decided_by = str(decided_by).strip()[:128] or None
        if decided_by is not None and decided_by == requested_by:
            return "REJECTED", None, None, None
        reason = fields.get("reason")
        if reason is not None:
            reason = str(reason).strip()[:250] or None
        request_key = str(fields.get("request_key") or f"wi:{aggregate_uid}")[:128]
        if not source_kind or not source_uid or not action_code:
            return "REJECTED", None, None, None
        if existing is None:
            db.execute(text("""
                INSERT INTO ops_work_items
                (tenant_id, branch_id, record_uid, source_kind, source_uid, action_code,
                 state, requested_by, assignee_uid, decided_by, reason, request_key,
                 record_version, modified_at_ms)
                VALUES (:tid, :bid, :ruid, :skind, :suid, :acode, :state, :reqby,
                        :assign, :decby, :reason, :rkey, 1, :now)
            """), {
                **scope, "ruid": aggregate_uid, "skind": source_kind,
                "suid": source_uid, "acode": action_code, "state": state,
                "reqby": requested_by, "assign": assignee_uid, "decby": decided_by,
                "reason": reason, "rkey": request_key, "now": now_ms,
            })
        else:
            db.execute(text("""
                UPDATE ops_work_items
                SET state=:state, assignee_uid=:assign, decided_by=:decby,
                    reason=:reason, record_version=record_version+1, modified_at_ms=:now
                WHERE tenant_id=:tid AND branch_id=:bid AND record_uid=:ruid
            """), {
                **scope, "ruid": aggregate_uid, "state": state,
                "assign": assignee_uid, "decby": decided_by,
                "reason": reason, "now": now_ms,
            })

    updated = db.execute(text("""
        SELECT record_uid, source_kind, source_uid, action_code, state,
               requested_by, assignee_uid, decided_by, reason, request_key, record_version
        FROM ops_work_items
        WHERE tenant_id=:tid AND branch_id=:bid AND record_uid=:ruid
    """), {**scope, "ruid": aggregate_uid}).mappings().one()
    new_rev = known_rev + 1
    if identity is None:
        db.execute(text("""
            INSERT INTO syn_replica_identity
            (tenant_id, branch_id, record_uid, entity_kind, entity_uid, host_key,
             server_revision, record_version, modified_at_ms)
            VALUES (:tid, :bid, :ruid, 'work_items', :uid, :hkey, :srev, 1, :now)
        """), {**scope, "ruid": str(uuid4()), "uid": aggregate_uid,
               "hkey": aggregate_uid, "srev": new_rev, "now": now_ms})
    else:
        db.execute(text("""
            UPDATE syn_replica_identity
            SET server_revision=:srev, record_version=record_version+1, modified_at_ms=:now
            WHERE branch_id=:bid AND entity_kind='work_items' AND entity_uid=:uid
        """), {"bid": scope["bid"], "srev": new_rev, "now": now_ms, "uid": aggregate_uid})
    aggregate = {
        "record_uid": updated["record_uid"],
        "source_kind": updated["source_kind"],
        "source_uid": updated["source_uid"],
        "action_code": updated["action_code"],
        "state": updated["state"],
        "requested_by": updated["requested_by"],
        "assignee_uid": updated["assignee_uid"],
        "decided_by": updated["decided_by"],
        "reason": updated["reason"],
        "request_key": updated["request_key"],
        "deleted": False,
    }
    return "APPLIED", new_rev, aggregate, before_img


def record_direct_branch_setting_change(
    db, scope, setting_code: str, value: dict, cfg_ver: int, now_ms: int, *, engine=None
):
    """Mirror direct PUT /devices/branch-settings into Business Sync v2 log when installed."""
    from uuid import uuid4
    from sqlalchemy import inspect as sa_inspect
    if not _v2_has_schema(db):
        return
    branch_sql = (
        "SELECT replica_epoch, replica_floor_seq, replica_head_seq "
        "FROM org_tenants WHERE tenant_id=:tid AND branch_id=:bid"
    )
    if engine is not None:
        branch_sql += _lock_clause(engine)
    branch = db.execute(text(branch_sql), scope).mappings().first()
    if branch is None:
        return
    _v2_ensure_epoch(db, scope, dict(branch))
    agg_uid = f"bset:{scope['bid']}:{setting_code}"[:128]
    identity = db.execute(text("""
        SELECT server_revision FROM syn_replica_identity
        WHERE branch_id=:bid AND entity_kind='branch_settings' AND entity_uid=:uid
    """), {"bid": scope["bid"], "uid": agg_uid}).mappings().first()
    prev_rev = int(identity["server_revision"]) if identity is not None else 0
    new_rev = prev_rev + 1
    if identity is None:
        db.execute(text("""
            INSERT INTO syn_replica_identity
            (tenant_id, branch_id, record_uid, entity_kind, entity_uid, host_key,
             server_revision, record_version, modified_at_ms)
            VALUES (:tid, :bid, :ruid, 'branch_settings', :uid, :hkey, :srev, 1, :now)
        """), {**scope, "ruid": str(uuid4()), "uid": agg_uid,
               "hkey": agg_uid, "srev": new_rev, "now": now_ms})
    else:
        db.execute(text("""
            UPDATE syn_replica_identity
            SET server_revision=:srev, record_version=record_version+1, modified_at_ms=:now
            WHERE branch_id=:bid AND entity_kind='branch_settings' AND entity_uid=:uid
        """), {"bid": scope["bid"], "srev": new_rev, "now": now_ms, "uid": agg_uid})

    head = int(branch.get("replica_head_seq") or 0)
    change_seq = head + 1
    db.execute(text("""
        UPDATE org_tenants SET replica_head_seq=:next
        WHERE tenant_id=:tid AND branch_id=:bid
    """), {**scope, "next": change_seq})
    aggregate = {
        "setting_code": setting_code,
        "owner_scope": "BRANCH",
        "config_version": cfg_ver,
        "value": value,
        "deleted": False,
    }
    event_body = json.dumps(aggregate, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    op_uid = f"direct-bset-{uuid4().hex}"
    req_hash = hashlib.sha256(event_body.encode("utf-8")).hexdigest()
    inst = f"direct:{scope['did']}"
    max_seq = db.execute(text("""
        SELECT COALESCE(MAX(local_seq), 0) FROM ops_replica_log
        WHERE branch_id=:bid AND installation_uid=:inst
    """), {"bid": scope["bid"], "inst": inst}).scalar_one()
    db.execute(text("""
        INSERT INTO ops_replica_log
        (tenant_id, branch_id, record_uid, installation_uid, local_seq,
         aggregate_kind, aggregate_uid, actor_uid, policy_revision,
         base_revision, result_revision, result_code, request_hash,
         change_seq, event_body, processed_ms, record_version, modified_at_ms)
        VALUES (:tid, :bid, :op, :inst, :lseq, 'branch_settings', :auid, :actor, 'direct',
                :base, :res_rev, 'APPLIED', :rhash, :cseq, :ebody, :now, 1, :now)
    """), {
        **scope, "op": op_uid, "inst": inst, "lseq": int(max_seq) + 1,
        "auid": agg_uid, "actor": str(scope["uid"]), "base": prev_rev,
        "res_rev": new_rev, "rhash": req_hash, "cseq": change_seq,
        "ebody": event_body, "now": now_ms,
    })
    if sa_inspect(db).has_table("ops_revision_audit"):
        db.execute(text("""
            INSERT INTO ops_revision_audit
            (tenant_id, branch_id, record_uid, aggregate_kind, aggregate_uid, rev_no,
             actor_uid, device_ref, operation_uid, event_ms, before_patch, after_patch,
             record_version, modified_at_ms)
            VALUES (:tid, :bid, :ruid, 'branch_settings', :auid, :rev,
                    :actor, :dev, :op, :now, NULL, :after, 1, :now)
        """), {
            **scope, "ruid": str(uuid4()), "auid": agg_uid, "rev": new_rev,
            "actor": str(scope["uid"]), "dev": str(scope["did"]),
            "op": op_uid, "now": now_ms, "after": event_body,
        })

