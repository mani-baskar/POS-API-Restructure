"""Sync v2 batched command ingestion endpoint with per-operation idempotency and tracing."""
from __future__ import annotations

import hashlib
import json

from sqlalchemy import text

from app.core.database import begin_transaction
from app.core.errors import ApiError
from app.core.tracing import emit_trace, operation_trace_scope, update_operation_trace
from app.modules.sync.business.customers import apply_customer as _v2_apply_customer
from app.modules.sync.business.financial_graph import _V2_FINANCIAL_DOMAINS
from app.modules.sync.business.inventory import (
    _v2_apply_inv_branch_item,
    _v2_apply_inv_category,
    _v2_apply_inv_product,
    _v2_apply_inv_stock_cost,
    _v2_apply_inv_stock_movement,
    _v2_apply_inv_stock_reservation,
    _v2_apply_inv_unit,
    _v2_apply_inv_unit_conversion,
    _v2_authorize_inventory_command,
)
from app.modules.sync.business.regional_names import (
    _v2_apply_regional_name,
    _v2_regional_authorized,
)
from app.modules.sync.business.settings_work_items import (
    _v2_apply_branch_settings,
    _v2_apply_work_items,
)
from app.modules.sync.business.suppliers_crm import (
    _v2_apply_module_domain,
    _v2_authorize_module_command,
)
from app.modules.sync.shared.primitives import _positive, resolve_engine
from app.modules.sync.v2.constants import (
    V2_ENABLED_DOMAINS,
    V2_HEX64_RE,
    V2_IDENTIFIER_RE,
    V2_INVENTORY_DOMAINS,
    V2_MAX_COMMANDS,
    V2_MODULE_DOMAINS,
    V2_REGIONAL_NAME_DOMAINS,
    V2_REGIONAL_NAME_PARENTS,
)
from app.modules.sync.v2.context import (
    _v2_enabled_domains_for_policy,
    _v2_ensure_epoch,
    _v2_has_schema,
    _v2_load_context,
    _v2_now_ms,
    _v2_scope_envelope,
    _v2_verify_scope,
)


def v2_commands(session: dict, body: dict) -> dict:
    from uuid import uuid4
    from sqlalchemy import inspect as sa_inspect
    commands = body.get("commands")
    if not isinstance(commands, list) or not 1 <= len(commands) <= V2_MAX_COMMANDS:
        raise ApiError(400, "INVALID_INPUT", "Expected 1 to 20 commands")
    seen_ops = set()
    parsed = []
    for item in commands:
        if not isinstance(item, dict):
            raise ApiError(400, "INVALID_COMMAND", "Command must be an object")
        op_uid = item.get("operation_uid")
        agg_kind = item.get("aggregate_kind")
        agg_uid = item.get("aggregate_uid")
        actor_uid = item.get("actor_uid")
        fn_key = item.get("function_key")
        pol_rev = item.get("policy_revision")
        cmd_body = item.get("command_body")
        req_hash = item.get("request_hash")
        local_seq = _positive(item.get("installation_sequence"), "installation_sequence")
        base_rev = _positive(item.get("base_revision"), "base_revision", allow_zero=True)
        if (not isinstance(op_uid, str) or not V2_IDENTIFIER_RE.fullmatch(op_uid)
                or op_uid in seen_ops
                or not isinstance(agg_kind, str) or not V2_IDENTIFIER_RE.fullmatch(agg_kind)
                or not isinstance(agg_uid, str) or not V2_IDENTIFIER_RE.fullmatch(agg_uid)
                or not isinstance(actor_uid, str) or not V2_IDENTIFIER_RE.fullmatch(actor_uid)
                or not isinstance(fn_key, str) or not V2_IDENTIFIER_RE.fullmatch(fn_key)
                or not isinstance(pol_rev, str) or not V2_IDENTIFIER_RE.fullmatch(pol_rev)
                or not isinstance(cmd_body, str) or not cmd_body
                or not isinstance(req_hash, str) or not V2_HEX64_RE.fullmatch(req_hash)):
            raise ApiError(400, "INVALID_COMMAND", "Malformed business command envelope")
        actual_hash = hashlib.sha256(cmd_body.encode("utf-8")).hexdigest()
        if actual_hash != req_hash:
            raise ApiError(400, "HASH_MISMATCH", "Command request_hash does not match command_body")
        try:
            body_obj = json.loads(cmd_body)
        except ValueError:
            raise ApiError(400, "INVALID_COMMAND", "command_body must be valid JSON") from None
        if not isinstance(body_obj, dict):
            raise ApiError(400, "INVALID_COMMAND", "command_body must be a JSON object")
        seen_ops.add(op_uid)
        parsed.append({
            "operation_uid": op_uid,
            "local_seq": local_seq,
            "aggregate_kind": agg_kind,
            "aggregate_uid": agg_uid,
            "base_revision": base_rev,
            "actor_uid": actor_uid,
            "function_key": fn_key,
            "policy_revision": pol_rev,
            "command_body": cmd_body,
            "body_obj": body_obj,
            "request_hash": req_hash,
        })

    engine = resolve_engine()
    receipts = []
    envelope = None
    for cmd in parsed:
        cmd_engine = (
            "financial_v2"
            if cmd["aggregate_kind"] in _V2_FINANCIAL_DOMAINS
            else ("settings_sync" if cmd["aggregate_kind"] in ("branch_settings", *V2_REGIONAL_NAME_DOMAINS) else "business_v2")
        )
        with operation_trace_scope(
            sync_engine=cmd_engine,
            domain=cmd["aggregate_kind"],
            operation_uid=cmd["operation_uid"],
            local_seq=cmd["local_seq"],
            aggregate_kind=cmd["aggregate_kind"],
            aggregate_uid=cmd["aggregate_uid"],
            request_hash=cmd["request_hash"],
        ):
            cmd_replayed = False
            cmd_status = None
            cmd_change_seq = None
            cmd_new_rev = None
            try:
                with begin_transaction(engine) as db:
                    if not _v2_has_schema(db):
                        raise ApiError(503, "SYNC_V2_SCHEMA_REQUIRED", "v2 replication schema is not installed")
                    scope, _, decisions, _, installation_uid, branch = _v2_load_context(
                        db, session, lock_branch=True, engine=engine
                    )
                    update_operation_trace(installation_uid=installation_uid)
                    epoch = _v2_ensure_epoch(db, scope, branch)
                    _v2_verify_scope(body, scope, installation_uid, epoch)
                    envelope = _v2_scope_envelope(scope, installation_uid, epoch)
                    if cmd["actor_uid"] != str(scope["uid"]):
                        raise ApiError(403, "ACTOR_MISMATCH", "Command actor does not match authenticated user")

                    existing = db.execute(text("""
                        SELECT installation_uid, request_hash, result_code
                        FROM ops_replica_log
                        WHERE tenant_id=:tid AND branch_id=:bid AND record_uid=:op
                    """), {"tid": scope["tid"], "bid": scope["bid"], "op": cmd["operation_uid"]}).mappings().first()
                    if existing is not None:
                        if (existing["installation_uid"] != installation_uid
                                or existing["request_hash"] != cmd["request_hash"]):
                            raise ApiError(409, "IDEMPOTENCY_CONFLICT", "Operation UID reused with different content")
                        cmd_replayed = True
                        cmd_status = existing["result_code"]
                        update_operation_trace(attempt_outcome="REPLAYED")
                        receipts.append({
                            "operation_uid": cmd["operation_uid"],
                            "request_hash": cmd["request_hash"],
                            "status": existing["result_code"],
                        })
                        continue

                    dup_seq = db.execute(text("""
                        SELECT record_uid FROM ops_replica_log
                        WHERE tenant_id=:tid AND branch_id=:bid AND installation_uid=:inst AND local_seq=:seq
                    """), {"tid": scope["tid"], "bid": scope["bid"], "inst": installation_uid, "seq": cmd["local_seq"]}).first()
                    if dup_seq is not None:
                        raise ApiError(409, "IDEMPOTENCY_CONFLICT", "Installation sequence reused")

                    now_ms = _v2_now_ms()
                    enabled_domains = _v2_enabled_domains_for_policy(decisions, db)
                    agg_kind = cmd["aggregate_kind"]
                    if agg_kind in V2_REGIONAL_NAME_DOMAINS and V2_REGIONAL_NAME_PARENTS[agg_kind] in enabled_domains and agg_kind not in enabled_domains:
                        raise ApiError(503, "SYNC_V2_REGIONAL_NAME_SCHEMA_REQUIRED", "Install the DEV regional-name migration before syncing names")
                    if agg_kind not in enabled_domains:
                        if agg_kind in (V2_MODULE_DOMAINS | V2_INVENTORY_DOMAINS | {"customer", "branch_settings", "work_items"}) and agg_kind not in V2_ENABLED_DOMAINS:
                            raise ApiError(409, "SYNC_V2_DOMAIN_UNSUPPORTED", f"Domain {agg_kind} is not enabled on this server yet")
                        status, new_rev, aggregate, before_img = "REJECTED", None, None, None
                    elif agg_kind in V2_REGIONAL_NAME_DOMAINS:
                        if not _v2_regional_authorized(decisions, session, agg_kind, cmd["body_obj"], cmd["function_key"]):
                            status, new_rev, aggregate, before_img = "REJECTED", None, None, None
                        else:
                            status, new_rev, aggregate, before_img = _v2_apply_regional_name(
                                db, scope, cmd["aggregate_uid"], cmd["body_obj"], cmd["base_revision"], now_ms)
                    elif agg_kind in V2_INVENTORY_DOMAINS:
                        if not _v2_authorize_inventory_command(decisions, session, agg_kind, cmd["function_key"]):
                            status, new_rev, aggregate, before_img = "REJECTED", None, None, None
                        elif agg_kind == "inv_unit":
                            status, new_rev, aggregate, before_img = _v2_apply_inv_unit(
                                db, scope, cmd["aggregate_uid"], cmd["body_obj"], cmd["base_revision"], now_ms
                            )
                        elif agg_kind == "inv_category":
                            status, new_rev, aggregate, before_img = _v2_apply_inv_category(
                                db, scope, cmd["aggregate_uid"], cmd["body_obj"], cmd["base_revision"], now_ms
                            )
                        elif agg_kind == "inv_product":
                            status, new_rev, aggregate, before_img = _v2_apply_inv_product(
                                db, scope, cmd["aggregate_uid"], cmd["body_obj"], cmd["base_revision"], now_ms
                            )
                        elif agg_kind == "inv_branch_item":
                            status, new_rev, aggregate, before_img = _v2_apply_inv_branch_item(
                                db, scope, cmd["aggregate_uid"], cmd["body_obj"], cmd["base_revision"], now_ms
                            )
                        elif agg_kind == "inv_stock_movement":
                            status, new_rev, aggregate, before_img = _v2_apply_inv_stock_movement(
                                db, scope, cmd["aggregate_uid"], cmd["body_obj"], cmd["base_revision"], now_ms,
                                engine=engine,
                            )
                        elif agg_kind == "inv_unit_conversion":
                            status, new_rev, aggregate, before_img = _v2_apply_inv_unit_conversion(
                                db, scope, cmd["aggregate_uid"], cmd["body_obj"], cmd["base_revision"], now_ms
                            )
                        elif agg_kind == "inv_stock_reservation":
                            status, new_rev, aggregate, before_img = _v2_apply_inv_stock_reservation(
                                db, scope, cmd["aggregate_uid"], cmd["body_obj"], cmd["base_revision"], now_ms
                            )
                        elif agg_kind == "inv_stock_cost":
                            status, new_rev, aggregate, before_img = _v2_apply_inv_stock_cost(
                                db, scope, cmd["aggregate_uid"], cmd["body_obj"], cmd["base_revision"], now_ms
                            )
                        else:
                            status, new_rev, aggregate, before_img = "REJECTED", None, None, None
                    elif agg_kind in V2_MODULE_DOMAINS:
                        if not _v2_authorize_module_command(decisions, session, agg_kind, cmd["function_key"]):
                            status, new_rev, aggregate, before_img = "REJECTED", None, None, None
                        else:
                            status, new_rev, aggregate, before_img = _v2_apply_module_domain(
                                db, scope, agg_kind, cmd["aggregate_uid"], cmd["body_obj"],
                                cmd["base_revision"], now_ms, function_key=cmd["function_key"], decisions=decisions, operation_uid=cmd["operation_uid"]
                            )
                    else:
                        decision = decisions.get(cmd["function_key"])
                        if decision is None and agg_kind in ("branch_settings", "work_items"):
                            if cmd["function_key"].startswith("inventory."):
                                if _v2_authorize_inventory_command(decisions, session, "inv_stock_movement", cmd["function_key"]):
                                    decision = type("_Ok", (), {"allowed": True})()
                            else:
                                decision = decisions.get("admin.manage") or decisions.get("admin.view")
                        if decision is None or not decision.allowed:
                            status, new_rev, aggregate, before_img = "REJECTED", None, None, None
                        elif agg_kind == "customer":
                            status, new_rev, aggregate, before_img = _v2_apply_customer(
                                db, scope, cmd["aggregate_uid"], cmd["body_obj"], cmd["base_revision"], now_ms
                            )
                        elif agg_kind == "branch_settings":
                            if str(session.get("role_code") or "").strip().lower() not in ("owner", "manager"):
                                status, new_rev, aggregate, before_img = "REJECTED", None, None, None
                            else:
                                status, new_rev, aggregate, before_img = _v2_apply_branch_settings(
                                    db, scope, cmd["aggregate_uid"], cmd["body_obj"], cmd["base_revision"], now_ms
                                )
                        elif agg_kind == "work_items":
                            role_l = str(session.get("role_code") or "").strip().lower()
                            wi_state = str(((cmd["body_obj"].get("fields") or {}) if isinstance(cmd["body_obj"].get("fields"), dict) else {}).get("state") or "PENDING_REVIEW").strip().upper()
                            if role_l not in ("owner", "manager") and (cmd["body_obj"].get("action") == "cancel" or wi_state in ("APPROVED", "REJECTED")):
                                status, new_rev, aggregate, before_img = "REJECTED", None, None, None
                            else:
                                status, new_rev, aggregate, before_img = _v2_apply_work_items(
                                    db, scope, cmd["aggregate_uid"], cmd["body_obj"], cmd["base_revision"], now_ms
                                )
                        else:
                            status, new_rev, aggregate, before_img = "REJECTED", None, None, None

                    change_seq = None
                    event_body = None
                    if status == "APPLIED":
                        head = int(branch.get("replica_head_seq") or 0)
                        change_seq = head + 1
                        db.execute(text("""
                            UPDATE org_tenants SET replica_head_seq=:next
                            WHERE tenant_id=:tid AND branch_id=:bid
                        """), {**scope, "next": change_seq})
                        event_body = json.dumps(
                            aggregate, sort_keys=True, separators=(",", ":"), ensure_ascii=False
                        )
                        if sa_inspect(db).has_table("ops_revision_audit"):
                            db.execute(text("""
                                INSERT INTO ops_revision_audit
                                (tenant_id,branch_id,record_uid,aggregate_kind,aggregate_uid,rev_no,
                                 actor_uid,device_ref,operation_uid,event_ms,before_patch,after_patch,
                                 record_version,modified_at_ms)
                                VALUES (:tid,:bid,:ruid,:kind,:auid,:rev,:actor,:dev,:op,:now,
                                        :before,:after,1,:now)
                            """), {
                                **scope, "ruid": str(uuid4()), "kind": cmd["aggregate_kind"],
                                "auid": cmd["aggregate_uid"], "rev": new_rev,
                                "actor": cmd["actor_uid"], "dev": str(scope["did"]),
                                "op": cmd["operation_uid"], "now": now_ms,
                                "before": None if before_img is None else json.dumps(before_img, default=str),
                                "after": event_body,
                            })

                    db.execute(text("""
                        INSERT INTO ops_replica_log
                        (tenant_id,branch_id,record_uid,installation_uid,local_seq,
                         aggregate_kind,aggregate_uid,actor_uid,policy_revision,
                         base_revision,result_revision,result_code,request_hash,
                         change_seq,event_body,processed_ms,record_version,modified_at_ms)
                        VALUES (:tid,:bid,:op,:inst,:lseq,:kind,:auid,:actor,:pol,
                                :base,:res_rev,:status,:rhash,:cseq,:ebody,:now,1,:now)
                    """), {
                        **scope, "op": cmd["operation_uid"], "inst": installation_uid,
                        "lseq": cmd["local_seq"], "kind": cmd["aggregate_kind"],
                        "auid": cmd["aggregate_uid"], "actor": cmd["actor_uid"],
                        "pol": cmd["policy_revision"], "base": cmd["base_revision"],
                        "res_rev": new_rev, "status": status, "rhash": cmd["request_hash"],
                        "cseq": change_seq, "ebody": event_body, "now": now_ms,
                    })
                    cmd_status = status
                    cmd_change_seq = change_seq
                    cmd_new_rev = new_rev
                    update_operation_trace(
                        attempt_outcome=status,
                        change_seq=change_seq,
                        result_revision=new_rev,
                    )
                    receipts.append({
                        "operation_uid": cmd["operation_uid"],
                        "request_hash": cmd["request_hash"],
                        "status": status,
                    })
                emit_trace(
                    "sync_operation_completed",
                    stage="sync_v2_commands",
                    attempt_outcome=cmd_status,
                    change_seq=cmd_change_seq,
                    result_revision=cmd_new_rev,
                    commit_confirmed=True,
                )
            finally:
                if cmd_replayed:
                    emit_trace(
                        "sync_operation_replayed",
                        stage="sync_v2_commands",
                        attempt_outcome="REPLAYED",
                    )
    return {**(envelope or {}), "receipts": receipts}

