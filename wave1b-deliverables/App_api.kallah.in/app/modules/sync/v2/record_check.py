"""Sync v2 record-level parity verification and device sync issue reporting."""
from __future__ import annotations

import json

from sqlalchemy import text

from app.core.database import begin_transaction
from app.core.errors import ApiError
from app.core.tracing import emit_trace
from app.modules.sync.business.financial_graph import (
    _V2_GRAPH_NATIVE,
    _v2_financial_graph,
    _v2_financial_projection,
    _v2_graph_host,
    _v2_graph_mapped_values,
    _v2_graph_uid,
)
from app.modules.sync.shared.identity import _v2_get_identity
from app.modules.sync.shared.primitives import resolve_engine
from app.modules.sync.v2.context import (
    _v2_enabled_domains_for_policy,
    _v2_has_schema,
    _v2_load_context,
    _v2_now_ms,
    _v2_scope_envelope,
    _v2_verify_scope,
)


def _v2_sale_row_diff(db, scope, uid, rows, canonical_rows):
    """Compare mapped values with physical rows and return bounded diff details."""
    from decimal import Decimal, InvalidOperation

    root = _v2_graph_host(db, scope, "row:pos_sales", uid, "ops_documents", "document_id")
    if root["doc_type"] != "sale":
        return {"match": False, "missing": [], "extra": [], "diffs": ["pos_sales.doc_type"], "counts": []}
    expected = {(e["table"], e["uid_val"]) for e in canonical_rows}
    actual_keys = {(e["table"], e["uid_val"]) for e in rows}
    missing = sorted(t for (t, u) in (expected - actual_keys))[:8]
    extra = sorted(t for (t, u) in (actual_keys - expected))[:8]
    if ("pos_sales", uid) not in expected or sum(e["table"] == "pos_sales" for e in rows) != 1:
        return {"match": False, "missing": missing, "extra": extra, "diffs": ["pos_sales.root"], "counts": []}

    def same(actual, value):
        if actual is None or value is None:
            return actual is value
        if isinstance(actual, Decimal) or isinstance(value, Decimal):
            try:
                return Decimal(str(actual)) == Decimal(str(value))
            except InvalidOperation:
                return False
        if hasattr(actual, "isoformat"):
            actual = actual.isoformat(sep=" ")
        if hasattr(value, "isoformat"):
            value = value.isoformat(sep=" ")
        if isinstance(actual, str) and isinstance(value, str):
            return actual.replace(".000000", "") == value.replace(".000000", "")
        return str(actual) == str(value)

    diffs = []
    for entry in rows:
        if (entry["table"], entry["uid_val"]) not in expected:
            continue
        table, row = entry["table"], entry["row"]
        host_table, idcol, values = _v2_graph_mapped_values(db, scope, table, row)
        actual = _v2_graph_host(db, scope, "row:" + table, entry["uid_val"], host_table, idcol)
        for key, value in values.items():
            # Native sync bookkeeping columns already excluded by _v2_apply_graph
            # when checking whether business data changed.
            if table in _V2_GRAPH_NATIVE and key in ("modified_at_ms", "record_version"):
                continue
            if not same(actual.get(key), value):
                diffs.append(f"{table}.{key}")
                if len(diffs) >= 8:
                    break
        if len(diffs) >= 8:
            break
    counts = []
    for table, source in (
        ("ops_document_items", "pos_sale_lines"),
        ("fin_payments", "fin_payments"),
        ("inv_stock_movements", "inv_stock_movements"),
    ):
        count = db.execute(text(
            f"SELECT COUNT(*) FROM {table} WHERE tenant_id=:tid AND branch_id=:bid AND document_id=:doc"
        ), {**scope, "doc": root["document_id"]}).scalar_one()
        local_count = sum(e["table"] == source for e in rows)
        if count != local_count:
            counts.append(f"{source} ({local_count}/{count})")
    matched = not missing and not extra and not diffs and not counts
    return {"match": matched, "missing": missing, "extra": extra, "diffs": diffs, "counts": counts}


def _v2_check_sale_rows(db, scope, uid, rows, canonical_rows):
    """Compare mapped values with physical rows, not the stored receipt."""
    return _v2_sale_row_diff(db, scope, uid, rows, canonical_rows)["match"]


def v2_record_check(session: dict, body: dict) -> dict:
    domain, uid, local = body.get("aggregate_kind"), body.get("aggregate_uid"), body.get("local")
    if domain not in ("sales_document", "customer"):
        raise ApiError(400, "RECORD_CHECK_UNSUPPORTED", "Record type is not supported")
    _v2_graph_uid(uid)
    engine = resolve_engine()
    with begin_transaction(engine) as db:
        if not _v2_has_schema(db):
            raise ApiError(503, "SYNC_V2_SCHEMA_REQUIRED", "v2 replication schema is not installed")
        scope, _, decisions, _, installation, branch = _v2_load_context(
            db, session, lock_branch=True, engine=engine
        )
        emit_trace(
            "record_check_executed",
            stage="sync_v2_record_check",
            sync_engine="financial_v2" if domain == "sales_document" else "business_v2",
            domain=domain,
            installation_uid=installation,
            aggregate_kind=domain,
            aggregate_uid=uid,
        )
        epoch = branch["replica_epoch"]
        if not epoch:
            raise ApiError(409, "REPLICA_SCOPE_MISMATCH", "Sync capabilities must be checked first")
        _v2_verify_scope(body, scope, installation, epoch)
        if domain not in _v2_enabled_domains_for_policy(decisions, db):
            raise ApiError(403, "RECORD_CHECK_FORBIDDEN", "Record access is unavailable")
        reply = {**_v2_scope_envelope(scope, installation, epoch),
                 "aggregate_kind": domain, "aggregate_uid": uid}
        identity = _v2_get_identity(db, scope["bid"], domain, uid)
        if identity and int(identity["tenant_id"]) != int(scope["tid"]):
            raise ApiError(403, "RECORD_CHECK_FORBIDDEN", "Record access is unavailable")
        if domain == "customer":
            if not isinstance(local, dict):
                raise ApiError(400, "INVALID_RECORD", "Customer fields are required")
            row = db.execute(text("""
                SELECT customer_code, customer_name, contact_name, phone_e164,
                       email, address_line, gstin, status, record_version
                FROM mst_customers WHERE tenant_id=:tid AND branch_id=:bid
                AND (customer_id=:id OR client_record_id=:record)
                ORDER BY CASE WHEN customer_id=:id THEN 0 ELSE 1 END LIMIT 1
            """), {**scope, "id": str(identity["host_key"]) if identity else "0",
                   "record": uid}).mappings().first()
            if row is None:
                return {**reply, "status": "missing", "revision": None if identity else 0}
            aggregate = dict(row)
            revision = int(identity["server_revision"] if identity else aggregate["record_version"])
            del aggregate["record_version"]
            aggregate.update(customer_uid=uid, deleted=row["status"] == "deleted")
            # Newly created POS profiles do not store the generated host code.
            expected = dict(aggregate)
            if "customer_code" not in local:
                del expected["customer_code"]
            if expected == local:
                return {**reply, "status": "match", "revision": revision, "aggregate": aggregate}
            changed_fields = sorted(
                k for k in (set(expected) | set(local))
                if expected.get(k) != local.get(k)
            )[:8]
            return {**reply, "status": "different", "revision": revision,
                    "aggregate": aggregate, "diff": {"diffs": changed_fields}}

        if not identity:
            return {**reply, "status": "missing", "revision": 0}
        source = db.execute(text("""
            SELECT after_patch FROM ops_revision_audit
            WHERE tenant_id=:tid AND branch_id=:bid
              AND aggregate_kind='sales_source' AND aggregate_uid=:record
            ORDER BY rev_no DESC LIMIT 1
        """), {**scope, "record": uid}).scalar()
        if source is None:
            return {**reply, "status": "unverified", "reason": "missing_source_audit"}
        try:
            saved = json.loads(source)
            canonical = _v2_financial_projection(db, scope, saved)
            canonical_rows = _v2_financial_graph(canonical, domain)
            local_rows = _v2_financial_graph({"canonical_graph": {"version": 1, "rows": local}}, domain)
            comparison = _v2_sale_row_diff(db, scope, uid, local_rows, canonical_rows)
            if comparison["match"]:
                return {**reply, "status": "match"}
            if _v2_check_sale_rows(db, scope, uid, canonical_rows, canonical_rows):
                return {
                    **reply,
                    "status": "different",
                    "aggregate": canonical,
                    "revision": int(identity["server_revision"]),
                    "diff": {
                        "missing": comparison["missing"],
                        "extra": comparison["extra"],
                        "diffs": comparison["diffs"],
                        "counts": comparison["counts"],
                    },
                }
        except (ApiError, ValueError, KeyError, TypeError, RecursionError):
            return {**reply, "status": "unverified", "reason": "comparison_error"}
        return {**reply, "status": "unverified", "reason": "canonical_check_failed"}


def v2_report_issue(session: dict, body: dict) -> dict:
    """Persist a bounded device sync issue report into ops_revision_audit."""
    from uuid import uuid4
    from sqlalchemy import inspect as sa_inspect

    domain = str(body.get("aggregate_kind") or "unknown")[:48]
    uid = str(body.get("aggregate_uid") or "")[:96]
    if not uid:
        raise ApiError(400, "INVALID_REPORT", "aggregate_uid is required")
    status = str(body.get("status") or "error")[:32]
    reason = str(body.get("reason") or "")[:80] or None
    message = str(body.get("message") or "")[:1000]
    label = str(body.get("label") or "")[:64] or None
    diff = body.get("diff")
    if not isinstance(diff, dict):
        diff = None
    now_ms = _v2_now_ms()
    record_uid = "sissue-" + uuid4().hex
    operation_uid = uuid4().hex
    engine = resolve_engine()
    with engine.begin() as db:
        scope, _, _, _, installation, _ = _v2_load_context(
            db, session, lock_branch=False, engine=engine
        )
        if not sa_inspect(db).has_table("ops_revision_audit"):
            raise ApiError(503, "AUDIT_TABLE_REQUIRED", "ops_revision_audit is not installed")
        agg_uid = f"{domain}:{uid}"[:120]
        last_rev = db.execute(
            text(
                "SELECT COALESCE(MAX(rev_no), 0) FROM ops_revision_audit "
                "WHERE tenant_id=:tid AND branch_id=:bid "
                "AND aggregate_kind='sync_issue_report' AND aggregate_uid=:agg"
            ),
            {**scope, "agg": agg_uid},
        ).scalar_one()
        payload = {
            "tenant_uid": str(scope["tid"]),
            "branch_uid": str(scope["bid"]),
            "device_uid": str(scope["did"]),
            "actor_uid": str(scope["uid"]),
            "installation_uid": str(installation),
            "aggregate_kind": domain,
            "aggregate_uid": uid,
            "label": label,
            "status": status,
            "reason": reason,
            "diff": diff,
            "message": message,
            "reported_at_ms": now_ms,
        }
        db.execute(
            text(
                "INSERT INTO ops_revision_audit "
                "(tenant_id,branch_id,record_uid,aggregate_kind,aggregate_uid,rev_no,"
                "actor_uid,device_ref,operation_uid,event_ms,before_patch,after_patch,"
                "record_version,modified_at_ms) "
                "VALUES(:tid,:bid,:rec,'sync_issue_report',:agg,:rev,"
                ":actor,:device,:op,:now,NULL,:body,1,:now)"
            ),
            {
                **scope,
                "rec": record_uid,
                "agg": agg_uid,
                "rev": int(last_rev) + 1,
                "actor": str(scope["uid"]),
                "device": str(scope["did"]),
                "op": operation_uid,
                "now": now_ms,
                "body": json.dumps(payload, separators=(",", ":")),
            },
        )
    return {
        "reported": True,
        "report_id": record_uid,
        "stored_in": "ops_revision_audit",
        "aggregate_kind": domain,
        "aggregate_uid": uid,
    }

