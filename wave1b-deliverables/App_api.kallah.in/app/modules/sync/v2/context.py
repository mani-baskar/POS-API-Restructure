"""Sync v2 schema readiness, context loading, scope verification, epoch management, and capabilities."""
from __future__ import annotations

import json

from flask import has_request_context, request
from sqlalchemy import text

from app.core.database import begin_transaction
from app.core.errors import ApiError
from app.modules.sync.business.financial_graph import (
    _V2_FINANCIAL_DOMAINS,
    _v2_financial_ready,
)
from app.modules.sync.shared.identity import _v2_table_has_columns
from app.modules.sync.shared.primitives import _lock_clause, resolve_engine
from app.modules.sync.v2.constants import (
    V2_CONTRACT_VERSION,
    V2_ENABLED_DOMAINS,
    V2_FILTER_VERSION,
    V2_PAGE_DOMAINS,
    V2_REGIONAL_NAME_PARENTS,
    V2_SCHEMA_MAX,
    V2_SCHEMA_MIN,
)


def _v2_now_ms() -> int:
    from datetime import datetime, timezone
    return int(datetime.now(timezone.utc).timestamp() * 1000)


def _v2_has_schema(db) -> bool:
    """Return true only when the complete core v2 transport contract exists.

    Table-name-only checks let a partially applied/manual migration advertise
    business writes and then fail later inside commands, changes or ACKs.
    Keep this check limited to shared transport tables; domain tables are
    negotiated separately by _v2_enabled_domains_for_policy.
    """
    from sqlalchemy import inspect as sa_inspect
    insp = sa_inspect(db)
    required = {
        "ops_replica_log": {
            "tenant_id", "branch_id", "record_uid", "installation_uid",
            "local_seq", "aggregate_kind", "aggregate_uid", "actor_uid",
            "policy_revision", "base_revision", "result_revision",
            "result_code", "request_hash", "change_seq", "event_body",
            "processed_ms", "record_version", "modified_at_ms",
        },
        "syn_replica_identity": {
            "tenant_id", "branch_id", "record_uid", "entity_kind",
            "entity_uid", "host_key", "server_revision", "record_version",
            "modified_at_ms",
        },
        "syn_replica_checkpoints": {
            "tenant_id", "branch_id", "record_uid", "installation_uid",
            "stream_key", "filter_version", "epoch", "applied_seq",
            "snapshot_uid", "confirmed_ms", "record_version", "modified_at_ms",
        },
    }
    for table, expected in required.items():
        if not insp.has_table(table):
            return False
        actual = {column["name"] for column in insp.get_columns(table)}
        if not expected.issubset(actual):
            return False
    if not insp.has_table("org_tenants"):
        return False
    tenant_columns = {column["name"] for column in insp.get_columns("org_tenants")}
    return {"replica_epoch", "replica_floor_seq", "replica_head_seq"}.issubset(tenant_columns)


def _v2_has_device_commands_table(db) -> bool:
    from sqlalchemy import inspect as sa_inspect
    return sa_inspect(db).has_table("ops_device_commands")


def _v2_load_context(db, session, *, lock_branch=False, engine=None):
    from app.core.business_access import load_business_policy, policy_snapshot
    scope, plan, decisions = load_business_policy(db, session)
    _, _, policy_rev = policy_snapshot(scope, plan, decisions)
    dev = db.execute(text("""
        SELECT installation_instance_id, status, revoked_at, activation_claimed_at
        FROM org_devices
        WHERE tenant_id=:tid AND branch_id=:bid AND device_id=:did
    """), scope).mappings().first()
    if (dev is None or dev["activation_claimed_at"] is None
            or dev["status"] != "active" or dev["revoked_at"] is not None):
        raise ApiError(403, "DEVICE_DISABLED", "Activated device is unavailable")
    installation_uid = (dev["installation_instance_id"] or "").strip()
    if not installation_uid:
        raise ApiError(403, "INSTALLATION_REQUIRED", "Registered installation identity required")
    branch_sql = (
        "SELECT tenant_id, branch_id, replica_epoch, replica_floor_seq, replica_head_seq "
        "FROM org_tenants WHERE tenant_id=:tid AND branch_id=:bid "
        "AND tenant_status='active' AND branch_status='active'"
    )
    if lock_branch and engine is not None:
        branch_sql += _lock_clause(engine)
    branch = db.execute(text(branch_sql), scope).mappings().first()
    if branch is None:
        raise ApiError(403, "BRANCH_REVOKED", "Branch is unavailable")
    return scope, plan, decisions, policy_rev, installation_uid, dict(branch)


def _v2_ensure_epoch(db, scope, branch):
    from uuid import uuid4
    epoch = branch.get("replica_epoch")
    if isinstance(epoch, str) and epoch.strip():
        return epoch.strip()
    epoch = str(uuid4())
    db.execute(text("""
        UPDATE org_tenants
        SET replica_epoch=:epoch,
            replica_floor_seq=COALESCE(replica_floor_seq, 0),
            replica_head_seq=COALESCE(replica_head_seq, 0)
        WHERE tenant_id=:tid AND branch_id=:bid AND replica_epoch IS NULL
    """), {**scope, "epoch": epoch})
    row = db.execute(text("""
        SELECT replica_epoch FROM org_tenants WHERE tenant_id=:tid AND branch_id=:bid
    """), scope).mappings().first()
    return (row["replica_epoch"] or epoch).strip()


def _v2_enabled_domains_for_policy(decisions, db=None) -> list[str]:
    allowed = []
    has_customer_access = any(
        d.allowed and (
            k in ("customer.view", "customer.manage", "customers")
            or k.startswith("customers.")
            or k.startswith("customer.")
        )
        for k, d in decisions.items()
    )
    insp = None
    if db is not None:
        from sqlalchemy import inspect as sa_inspect
        insp = sa_inspect(db)

    if has_customer_access and _v2_table_has_columns(insp, "mst_customers", {
        "tenant_id", "branch_id", "client_record_id", "customer_code",
        "customer_name", "phone_e164", "status", "record_version",
    }):
        allowed.append("customer")

    has_branch_settings = _v2_table_has_columns(insp, "ops_branch_settings", {
        "tenant_id", "branch_id", "record_uid", "setting_code", "owner_scope",
        "config_version", "value_json", "record_version", "modified_at_ms",
        "deleted_at_ms",
    })
    has_work_items = _v2_table_has_columns(insp, "ops_work_items", {
        "tenant_id", "branch_id", "record_uid", "source_kind", "source_uid",
        "action_code", "state", "requested_by", "assignee_uid", "decided_by",
        "reason", "request_key", "record_version", "modified_at_ms",
        "deleted_at_ms",
    })
    has_admin_access = any(
        d.allowed and (k == "admin.view" or k.startswith("admin."))
        for k, d in decisions.items()
    )
    has_inventory_access = any(
        d.allowed and (k == "inventory.view" or k.startswith("inventory."))
        for k, d in decisions.items()
    )

    # Every active branch device needs branch settings (tax, invoice, receipt,
    # session policy, stock policy) for offline billing & POS operation.
    if has_branch_settings:
        allowed.append("branch_settings")
    if has_work_items and (has_admin_access or has_inventory_access):
        allowed.append("work_items")

    if has_inventory_access:
        if _v2_table_has_columns(insp, "mst_units", {
            "unit_id", "unit_code", "unit_name", "unit_symbol",
            "quantity_decimals", "status",
        }):
            allowed.append("inv_unit")
        if _v2_table_has_columns(insp, "mst_categories", {
            "category_id", "category_code", "category_name",
            "parent_category_id", "sort_order", "status",
        }):
            allowed.append("inv_category")
        if (
            _v2_table_has_columns(insp, "mst_products", {
                "product_id", "product_code", "product_name", "product_type",
                "barcode", "description", "category_id", "unit_id",
                "track_stock", "status",
            })
            and "inv_unit" in allowed
            and "inv_category" in allowed
        ):
            allowed.append("inv_product")
        if (
            _v2_table_has_columns(insp, "mst_branch_products", {
                "tenant_id", "branch_id", "product_id", "selling_price",
                "cost_price_paise", "reorder_level_milli", "is_available",
                "record_version",
            })
            and "inv_product" in allowed
        ):
            allowed.append("inv_branch_item")
        if (
            _v2_table_has_columns(insp, "inv_stock_movements", {
                "movement_id", "document_id", "document_line_id", "tenant_id",
                "branch_id", "product_id", "movement_type", "quantity_change",
            })
            and _v2_table_has_columns(insp, "ops_documents", {
                "document_id", "tenant_id", "branch_id", "doc_type",
                "doc_number", "request_key", "doc_status", "created_by_user_id",
            })
            and _v2_table_has_columns(insp, "ops_document_items", {
                "line_id", "document_id", "tenant_id", "branch_id",
                "line_number", "product_id", "product_name_snapshot",
                "unit_symbol_snapshot", "quantity",
            })
            and _v2_table_has_columns(insp, "inv_stock_balances", {
                "tenant_id", "branch_id", "product_id", "on_hand_qty",
                "balance_version",
            })
            and "inv_branch_item" in allowed
        ):
            allowed.append("inv_stock_movement")
        if _v2_table_has_columns(insp, "mst_unit_conversions", {
            "tenant_id", "branch_id", "record_uid", "item_uid",
            "from_unit_uid", "to_unit_uid", "numerator", "denominator",
            "effective_ms", "record_version", "modified_at_ms",
        }):
            allowed.append("inv_unit_conversion")
        if _v2_table_has_columns(insp, "inv_stock_reservations", {
            "tenant_id", "branch_id", "record_uid", "item_uid",
            "source_line_uid", "bucket", "qty_milli", "state",
            "expires_ms", "record_version", "modified_at_ms",
        }):
            allowed.append("inv_stock_reservation")
        if _v2_table_has_columns(insp, "inv_stock_cost_entries", {
            "tenant_id", "branch_id", "record_uid", "movement_uid",
            "layer_ref", "item_uid", "qty_delta_milli",
            "value_delta_paise", "event_ms", "record_version",
            "modified_at_ms",
        }):
            allowed.append("inv_stock_cost")

    if _v2_financial_ready(insp) and any(
        d.allowed and k.startswith("sales.") for k, d in decisions.items()
    ):
        allowed.append("sales_document")
    for domain, prefix, table in [
        ("cash_register", "cash.", "fin_cash_sessions"),
        ("credit_obligation", "credit.", "crd_obligations"),
    ]:
        if (
            _v2_financial_ready(insp, domain)
            and _v2_table_has_columns(insp, table, {"tenant_id", "branch_id"})
            and any(d.allowed and k.startswith(prefix) for k, d in decisions.items())
        ):
            allowed.append(domain)

    # Extended module domains gated by both policy and real hosting table readiness.
    extended_specs = (
        ("supplier", ("suppliers.", "supplier."), "mst_suppliers", {"tenant_id", "supplier_code"}),
        ("supplier_catalog", ("suppliers.", "supplier."), "sup_catalog_lines", {"tenant_id", "branch_id", "record_uid"}),
        ("crm_group", ("customers.", "customer."), "crm_groups", {"tenant_id", "branch_id", "record_uid"}),
        ("crm_engagement", ("customers.", "customer."), "crm_interactions", {"tenant_id", "branch_id", "record_uid"}),
        ("order_document", ("orders.", "order."), "ops_documents", {"tenant_id", "branch_id", "doc_type"}),
        ("purchase_document", ("purchase.", "purchases."), "ops_documents", {"tenant_id", "branch_id", "doc_type"}),
        ("return_document", ("returns.", "return."), "ops_documents", {"tenant_id", "branch_id", "doc_type"}),
        ("expense_entry", ("expenses.", "expense."), "fin_expenses", {"tenant_id", "branch_id", "expense_code"}),
        ("staff_hr", ("employees.", "employee.", "staff."), "hrm_staff_leave_entries", {"tenant_id", "branch_id", "record_uid"}),
        ("branch_ops", ("branches.", "branch."), "ops_document_steps", {"tenant_id", "branch_id", "record_uid"}),
        ("asset_ops", ("assets.", "asset."), "ops_branch_resources", {"tenant_id", "branch_id", "record_uid"}),
        ("report_def", ("reports.", "report."), "rpt_definitions", {"tenant_id", "branch_id", "record_uid"}),
    )
    for domain, prefixes, table, req_cols in extended_specs:
        if (
            _v2_table_has_columns(insp, table, req_cols)
            and any(d.allowed and any(k.startswith(p) for p in prefixes) for k, d in decisions.items())
        ):
            allowed.append(domain)

    if (has_request_context() and request.headers.get("X-Kallah-Regional-Names") == "1"
            and _v2_table_has_columns(insp, "mst_regional_names", {
        "tenant_id", "branch_id", "record_uid", "entity_type", "entity_uid",
        "entity_host_key", "name_field", "name", "regional_name", "regional_language",
        "source_name_hash", "translation_origin", "actor_uid", "record_version",
        "modified_at_ms", "deleted_at_ms",
    })):
        allowed.extend(domain for domain, parent in V2_REGIONAL_NAME_PARENTS.items() if parent in allowed)
    return sorted(d for d in set(allowed) if d in V2_ENABLED_DOMAINS)


def _v2_verify_scope(payload: dict, scope: dict, installation_uid: str, epoch: str | None = None):
    if (str(payload.get("tenant_uid", "")) != str(scope["tid"])
            or str(payload.get("branch_uid", "")) != str(scope["bid"])
            or str(payload.get("device_uid", "")) != str(scope["did"])
            or str(payload.get("installation_uid", "")) != installation_uid):
        raise ApiError(403, "SCOPE_MISMATCH", "Request scope does not match authenticated installation")
    if epoch is not None and str(payload.get("epoch", "")) != epoch:
        raise ApiError(410, "REPLICA_EPOCH_MISMATCH", "Replica epoch changed; snapshot recovery required")


def _v2_scope_envelope(scope: dict, installation_uid: str, epoch: str) -> dict:
    return {
        "installation_uid": installation_uid,
        "tenant_uid": str(scope["tid"]),
        "branch_uid": str(scope["bid"]),
        "device_uid": str(scope["did"]),
        "epoch": epoch,
    }


def _v2_stream_domains(stream: str, enabled: list[str]) -> set[str]:
    if not isinstance(stream, str) or not stream or len(stream) > 64:
        raise ApiError(400, "INVALID_STREAM", "Invalid replica stream")
    if stream == "general":
        return set(enabled)
    if stream.startswith("page:"):
        page = stream[5:]
        domains = V2_PAGE_DOMAINS.get(page)
        if not domains:
            raise ApiError(400, "UNSUPPORTED_STREAM", "Unsupported page stream")
        return set(enabled) & set(domains)
    raise ApiError(400, "INVALID_STREAM", "Unsupported replica stream")


def v2_capabilities(session: dict) -> dict:
    from app.core.business_access import load_business_policy
    from app.core.device_crypto import lease_public_key_hex
    engine = resolve_engine()
    with engine.begin() as db:
        has_v2 = _v2_has_schema(db)
        has_cmd = _v2_has_device_commands_table(db)
        try:
            lease_public_key_hex()
            has_signing_key = True
        except RuntimeError:
            has_signing_key = False
        if not has_v2:
            scope, _, _ = load_business_policy(db, session)
            dev = db.execute(text("""
                SELECT installation_instance_id FROM org_devices
                WHERE tenant_id=:tid AND branch_id=:bid AND device_id=:did
            """), scope).mappings().first()
            inst = (dev["installation_instance_id"] or "").strip() if dev else ""
            return {
                "contract_version": V2_CONTRACT_VERSION,
                "schema_min": V2_SCHEMA_MIN,
                "schema_max": V2_SCHEMA_MAX,
                "tenant_id": scope["tid"],
                "branch_id": scope["bid"],
                "device_id": scope["did"],
                "installation_uid": inst,
                "epoch": None,
                "filter_version": V2_FILTER_VERSION,
                "domains": [],
                "business_writes": False,
                "device_commands": bool(has_cmd and has_signing_key and inst),
            }
        scope, _, decisions, _, installation_uid, branch = _v2_load_context(
            db, session, lock_branch=True, engine=engine
        )
        epoch = _v2_ensure_epoch(db, scope, branch)
        domains = _v2_enabled_domains_for_policy(decisions, db)
        return {
            "contract_version": V2_CONTRACT_VERSION,
            "schema_min": V2_SCHEMA_MIN,
            "schema_max": V2_SCHEMA_MAX,
            "tenant_id": scope["tid"],
            "branch_id": scope["bid"],
            "device_id": scope["did"],
            "installation_uid": installation_uid,
            "epoch": epoch,
            "filter_version": V2_FILTER_VERSION,
            "domains": domains,
            **({"canonical_graph_version": 1} if set(domains) & _V2_FINANCIAL_DOMAINS else {}),
            "business_writes": bool(domains and has_signing_key),
            "device_commands": bool(has_cmd and has_signing_key),
        }

