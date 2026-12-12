"""Phase-0 (v1) fail-closed sync transport for capabilities, bootstrap, push, and pull."""
from __future__ import annotations

import hashlib
import json
import re

from flask import current_app
from sqlalchemy import text

from app.core import pilot
from app.core.database import begin_transaction
from app.core.errors import ApiError
from app.core.tracing import emit_trace, operation_trace_scope, update_operation_trace
from app.modules.sync.shared.primitives import (
    CATALOG_SQL,
    CHANGE_SQL,
    DEFAULT_LIMIT,
    INSERT_CHANGE_SQL,
    INSERT_RECEIPT_SQL,
    MAX_LIMIT,
    MAX_PROBE_LENGTH,
    MAX_SNAPSHOT_PRODUCTS,
    OPERATION_SQL,
    SCOPE_SQL,
    SEQUENCE_SQL,
    _active,
    _actor,
    _enabled,
    _positive,
    _row,
    _uuid,
    resolve_branch,
    resolve_engine,
)


def capabilities(session: dict) -> dict:
    """Authenticated owner-only configuration visibility, no DB secrets."""
    _actor(session, require_enabled=False)
    active = _active(session)
    return {
        "api_feature": "phase0_sync_probe",
        "contract_version": 1,
        "feature_enabled": active,
        "required_environment": "production_pilot" if current_app.config.get("APP_ENV") == "production" and active else "staging",
        "sync_operations": ["sync_probe"] if active else [],
        "catalog_scope": "branch",
        "catalog_snapshot": "bounded_branch_content_v1",
        "business_writes": False,
        "ready_for_production": False,
    }


def bootstrap(session, after_product_id=0, limit=DEFAULT_LIMIT, expected_revision=None,
              *, require_enabled=True, expected_catalog_snapshot=None):
    """Bounded content-consistent branch projection, including global masters.

    Every page hashes the same ordered scoped projection. Global edits,
    removals and category/unit changes invalidate continuation even when the
    branch revision does not change. This staging-only bounded approach is
    deliberately not a claim of production-scale snapshot performance.
    """
    scope = _actor(session, require_enabled=require_enabled)
    after = _positive(after_product_id, "after_product_id", allow_zero=True)
    page_size = _positive(limit, "limit", maximum=MAX_LIMIT)
    revision = None if expected_revision is None else _positive(
        expected_revision, "expected_revision", allow_zero=True)
    snapshot = expected_catalog_snapshot
    if snapshot is not None and (not isinstance(snapshot, str) or
                                not re.fullmatch(r"[0-9a-f]{64}", snapshot)):
        raise ApiError(400, "INVALID_INPUT", "Invalid catalog snapshot")
    if after and (snapshot is None or revision is None):
        raise ApiError(400, "CATALOG_SNAPSHOT_REQUIRED", "Restart catalog from its first page")
    engine = resolve_engine()
    with engine.connect() as db:
        if engine.dialect.name in ("mysql", "mariadb"):
            db = db.execution_options(isolation_level="REPEATABLE READ")
        with db.begin():
            pilot.recheck(session, "inventory.view", db)
            branch = _row(db, SCOPE_SQL, scope)
            if branch is None:
                raise ApiError(403, "BRANCH_REVOKED", "Branch is unavailable")
            branch_rev = int(branch["sync_revision"])
            if revision is not None and revision != branch_rev:
                raise ApiError(409, "REBOOTSTRAP_REQUIRED", "Branch changed during bootstrap")
            raw = db.execute(CATALOG_SQL, {
                **scope, "after_id": 0, "limit": MAX_SNAPSHOT_PRODUCTS + 1,
            }).mappings().all()
    if len(raw) > MAX_SNAPSHOT_PRODUCTS:
        raise ApiError(503, "CATALOG_SNAPSHOT_LIMIT", "Catalog requires the scalable snapshot service")
    products = []
    for row in raw:
        products.append({
            "product_id": int(row["product_id"]),
            "product_code": row["product_code"], "product_name": row["product_name"],
            "product_type": row["product_type"], "track_stock": bool(row["track_stock"]),
            "barcode": row["barcode"], "category_id": int(row["category_id"]),
            "category_name": row["category_name"], "unit_id": int(row["unit_id"]),
            "unit_symbol": row["unit_symbol"], "quantity_decimals": int(row["quantity_decimals"]),
            "selling_price": str(row["selling_price"]) if row["selling_price"] is not None else None,
            "is_available": bool(row["is_available"]), "is_visible_online": bool(row["is_visible_online"]),
            "record_version": int(row["record_version"]),
        })
    identity = {
        "tenant_id": scope["tid"], "branch_id": scope["bid"],
        "tenant_name": branch["tenant_name"], "branch_name": branch["branch_name"],
        "plan": branch["plan_code"], "server_cursor": branch_rev,
    }
    digest = hashlib.sha256(json.dumps(
        {**identity, "products": products}, sort_keys=True,
        separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()
    if snapshot is not None and snapshot != digest:
        raise ApiError(409, "REBOOTSTRAP_REQUIRED", "Catalog changed during bootstrap")
    remaining = [product for product in products if product["product_id"] > after]
    page = remaining[:page_size]
    more = len(remaining) > page_size
    return {
        **identity, "schema_version": 1, "entity_type": "branch_products",
        "catalog_snapshot": digest, "products": page,
        "has_more": more, "next_after_product_id": page[-1]["product_id"] if more else None,
        "consistency": "bounded_branch_content_v1",
    }


def _validate_op(operation):
    if not isinstance(operation, dict):
        raise ApiError(400, "INVALID_OPERATION", "Operation must be an object")
    opid = _uuid(operation.get("operation_id"))
    seq = _positive(operation.get("local_sequence"), "local_sequence")
    if operation.get("entity_type") != "sync_probe" or operation.get("operation_kind") != "update":
        raise ApiError(403, "ENTITY_NOT_ENABLED", "Business operations are not yet enabled")
    payload = operation.get("payload")
    if not isinstance(payload, dict) or set(payload) != {"nonce"}:
        raise ApiError(400, "INVALID_OPERATION", "Only a nonfinancial sync probe is allowed")
    nonce = payload["nonce"]
    if not isinstance(nonce, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", nonce):
        raise ApiError(400, "INVALID_OPERATION", "Invalid probe nonce")
    canonical = json.dumps({
        "entity_type": "sync_probe", "operation_kind": "update",
        "local_sequence": seq, "payload": {"nonce": nonce},
    }, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    return {
        "opid": opid, "local_seq": seq,
        "digest": hashlib.sha256(canonical).digest(),
        "entity_key": f"probe:{nonce}",
    }


def _receipt(row, *, replay):
    return {
        "operation_id": row["operation_id"],
        "status": row["process_status"],
        "result_code": row["result_code"],
        "entity_key": row["result_entity_key"],
        "change_seq": int(row["last_change_seq"]),
        "replayed": replay,
    }


def push(session, operations):
    scope = _actor(session, write=True)
    if not isinstance(operations, list) or not 1 <= len(operations) <= 20:
        raise ApiError(400, "INVALID_INPUT", "Use 1 to 20 operations")
    # Full validation before a transaction ensures malformed batches never
    # commit earlier operations in that same request.
    parsed = [_validate_op(op) for op in operations]
    ids = [v["opid"] for v in parsed]
    if len(ids) != len(set(ids)):
        raise ApiError(400, "INVALID_INPUT", "Duplicate operation in request")
    engine = resolve_engine()
    receipts = []
    for operation in parsed:
        params = {**scope, **operation}
        with operation_trace_scope(
            sync_engine="legacy_v1",
            domain="sync_probe",
            operation_uid=operation["opid"],
            local_seq=operation["local_seq"],
            aggregate_kind="sync_probe",
            aggregate_uid=operation["entity_key"],
            request_hash=operation["digest"].hex(),
        ):
            op_replayed = False
            op_seq = None
            # Per-operation transaction: retrying a partially acknowledged batch
            # is safe because each operation is independently idempotent.
            with begin_transaction(engine) as db:
                branch = resolve_branch(db, scope, lock=True, engine=engine)
                pilot.recheck(session, "inventory.view", db)
                previous = _row(db, OPERATION_SQL, params)
                if previous is not None:
                    if previous["device_id"] != scope["did"] or previous["request_sha256"] != operation["digest"]:
                        update_operation_trace(attempt_outcome="IDEMPOTENCY_CONFLICT")
                        raise ApiError(409, "IDEMPOTENCY_CONFLICT", "Operation ID reused with different content")
                    op_replayed = True
                    update_operation_trace(attempt_outcome="REPLAYED")
                    receipts.append(_receipt(previous, replay=True))
                else:
                    reused_sequence = _row(db, SEQUENCE_SQL, params)
                    if reused_sequence is not None:
                        update_operation_trace(attempt_outcome="IDEMPOTENCY_CONFLICT")
                        raise ApiError(409, "IDEMPOTENCY_CONFLICT",
                                       "Local sequence reused for another operation")
                    next_seq = int(branch["sync_revision"]) + 1
                    updated = db.execute(text("""
                        UPDATE org_tenants SET sync_revision=:next
                        WHERE tenant_id=:tid AND branch_id=:bid AND sync_revision=:prev
                    """), {**scope, "next": next_seq,
                           "prev": int(branch["sync_revision"])})
                    if updated.rowcount != 1:
                        update_operation_trace(attempt_outcome="SYNC_RETRY")
                        raise ApiError(409, "SYNC_RETRY", "Branch revision changed")
                    args = {**params, "seq": next_seq}
                    db.execute(INSERT_CHANGE_SQL, args)
                    db.execute(INSERT_RECEIPT_SQL, args)
                    op_seq = next_seq
                    update_operation_trace(attempt_outcome="APPLIED", change_seq=next_seq)
                    receipts.append({
                        "operation_id": operation["opid"],
                        "status": "applied", "result_code": "PROBE_ACCEPTED",
                        "entity_key": operation["entity_key"],
                        "change_seq": next_seq, "replayed": False,
                    })
            if op_replayed:
                emit_trace("sync_operation_replayed", stage="sync_v1", attempt_outcome="REPLAYED")
            else:
                emit_trace(
                    "sync_operation_completed",
                    stage="sync_v1",
                    attempt_outcome="APPLIED",
                    change_seq=op_seq,
                    commit_confirmed=True,
                )
    return {"receipts": receipts, "scope": {"tenant_id": scope["tid"], "branch_id": scope["bid"]}}


def pull(session, cursor=0, limit=DEFAULT_LIMIT):
    scope = _actor(session)
    current = _positive(cursor, "cursor", allow_zero=True)
    page_size = _positive(limit, "limit", maximum=MAX_LIMIT)
    with resolve_engine().connect() as db:
        pilot.recheck(session, "inventory.view", db)
        branch = resolve_branch(db, scope)
        latest = int(branch["sync_revision"])
        if current > latest:
            raise ApiError(409, "REBOOTSTRAP_REQUIRED", "Cursor exceeds server revision")
        rows = db.execute(CHANGE_SQL, {
            **scope, "cursor": current, "limit": page_size + 1,
        }).mappings().all()
    has_more = len(rows) > page_size
    page = rows[:page_size]
    if ((latest > current and not page) or
            any(int(row["change_seq"]) != current + index + 1 for index, row in enumerate(page))):
        raise ApiError(409, "REBOOTSTRAP_REQUIRED", "Change history has a gap")
    if any(r["entity_type"] not in ("sync_probe", "stock_balance", "supplier", "phase1_document", "cash_session", "branch_product") for r in page):
        raise ApiError(409, "CLIENT_UPGRADE_REQUIRED", "Unsupported sync entity")
    if any(r["entity_type"] == "stock_balance" for r in page):
        # Stock transport uses the same reviewed staging policy as posting.
        from app.modules.inventory.stock import policy_actor
        policy_actor(session)
        with resolve_engine().connect() as db:
            registered = _row(db, SCOPE_SQL, scope)
        if registered is None or registered["plan_code"] != "diamond":
            raise ApiError(403, "STOCK_NOT_ALLOWED", "Device license does not permit stock sync")
    if any(r["entity_type"] == "branch_product" for r in page):
        from app.modules.suppliers.access import require_feature
        with resolve_engine().connect() as db:
            require_feature(db,session,"inventory.view",qa=True)
    if any(r["entity_type"] == "supplier" for r in page):
        from app.modules.suppliers.access import require_feature
        with resolve_engine().connect() as db:
            require_feature(db, session, "supplier.view")
    if any(r["entity_type"] in ("phase1_document","cash_session") for r in page):
        from app.modules.suppliers.access import require_feature
        with resolve_engine().connect() as db:
            for feature in ("sales.view","purchase.view","cash.view"):
                require_feature(db,session,feature,qa=True)
    changes = [{
        "change_seq": int(r["change_seq"]),
        "entity_type": r["entity_type"],
        "entity_key": r["entity_key"],
        "record_version": int(r["record_version"]) if r["record_version"] else None,
        "change_kind": r["change_kind"],
        "origin_operation_id": r["origin_operation_id"],
    } for r in page]
    emit_trace(
        "peer_pull_served",
        stage="sync_v1_pull",
        sync_engine="legacy_v1",
        row_count=len(changes),
        change_seq=changes[-1]["change_seq"] if changes else current,
        peer_sqlite_committed=False,
    )
    return {
        "changes": changes,
        "next_cursor": changes[-1]["change_seq"] if changes else current,
        "server_cursor": latest,
        "has_more": has_more,
    }

