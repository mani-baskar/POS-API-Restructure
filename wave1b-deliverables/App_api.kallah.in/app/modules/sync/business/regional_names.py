"""Sync v2 polymorphic regional name adapters and snapshot helpers."""
from __future__ import annotations

import hashlib
import json
import re

from sqlalchemy import text

from app.core.errors import ApiError
from app.modules.sync.business.financial_graph import _v2_graph_host
from app.modules.sync.business.inventory import _v2_authorize_inventory_command
from app.modules.sync.business.suppliers_crm import _v2_authorize_module_command
from app.modules.sync.shared.identity import (
    _REGIONAL_LANGUAGES,
    _v2_get_identity,
    _v2_projection_required,
    _v2_upsert_identity,
    _v2_validate_regional_snapshot,
)
from app.modules.sync.v2.constants import V2_IDENTIFIER_RE


_REGIONAL_ENTITIES = {
    "PRODUCT": ("inv_product", "mst_products", "product_id", "product_name", "inventory.products.create_product"),
    "CATEGORY": ("inv_category", "mst_categories", "category_id", "category_name", "inventory.categories_units.list_categories"),
    "CUSTOMER": ("customer", "mst_customers", "customer_id", "customer_name", "customers.customer_directory.add_customer"),
    "SUPPLIER": ("supplier", "mst_suppliers", "supplier_id", "supplier_name", "suppliers.supplier_directory.create_supplier"),
}


def _v2_regional_authorized(decisions, session, domain, body, function):
    fields = body.get("fields")
    if not isinstance(fields, dict):
        return False
    entity = fields.get("entity_type")
    registered = _REGIONAL_ENTITIES.get(entity)
    if not registered or domain != "regional_name_" + entity.lower() or function != registered[4]:
        return False
    if entity in ("PRODUCT", "CATEGORY"):
        return _v2_authorize_inventory_command(decisions, session, registered[0], function)
    if entity == "SUPPLIER":
        return _v2_authorize_module_command(decisions, session, "supplier", function)
    decision = decisions.get(function)
    if decision is not None:
        return bool(decision.allowed)
    if any(k.startswith("customers.") and k.count(".") >= 2 for k in decisions):
        return False
    return bool(getattr(decisions.get("customer.manage"), "allowed", False))


def _v2_regional_source(db, scope, entity, uid):
    kind, table, idcol, namecol, _ = _REGIONAL_ENTITIES[entity]
    if entity == "SUPPLIER":
        from app.modules.suppliers.service import legacy_client
        identity = _v2_get_identity(db, scope["bid"], kind, uid)
        if identity and int(identity["tenant_id"]) != int(scope["tid"]):
            _v2_projection_required("Supplier regional name scope mismatch")
        host = str(identity["host_key"]) if identity else ""
        # Existing supplier masters are tenant owned; names remain branch owned.
        rows = db.execute(text("SELECT supplier_id,supplier_name,client_record_id FROM mst_suppliers "
                               "WHERE tenant_id=:tid ORDER BY supplier_id LIMIT 10001"), scope).mappings().all()
        if len(rows) > 10000:
            _v2_projection_required("Supplier identity index required")
        matches = [row for row in rows if str(row["supplier_id"]) == host or
                   (not host and (row["client_record_id"] or legacy_client(scope, row["supplier_id"])) == uid)]
        if len(matches) != 1:
            _v2_projection_required("Regional supplier parent is unavailable")
        return str(matches[0][idcol]), str(matches[0][namecol])
    if entity == "CATEGORY":
        identity = _v2_get_identity(db, scope["bid"], kind, uid)
        if identity and int(identity["tenant_id"]) != int(scope["tid"]):
            _v2_projection_required("Regional name identity scope mismatch")
        host = str(identity["host_key"]) if identity else ""
        if not host and uid.startswith("host:cat:") and uid[9:].isdigit():
            host = uid[9:]
        if not host.isdigit():
            _v2_projection_required("Regional category parent is not available yet")
        # Categories are existing shared canonical masters. The translation itself
        # is always tenant/branch owned; no category master is modified here.
        row = db.execute(text("SELECT category_id,category_name FROM mst_categories WHERE category_id=:id"),
                         {"id": int(host)}).mappings().first()
        if row is None:
            _v2_projection_required("Regional category parent is unavailable")
        return str(row[idcol]), str(row[namecol])
    row = _v2_graph_host(db, scope, kind, uid, table, idcol)
    return str(row[idcol]), str(row[namecol])


def _v2_regional_aggregate(row):
    fields = ("entity_type", "entity_uid", "name_field", "name", "regional_name",
              "regional_language", "source_name_hash", "translation_origin", "actor_uid",
              "record_version", "modified_at_ms", "deleted_at_ms")
    return {**{key: row[key] for key in fields}, "deleted": row["deleted_at_ms"] is not None}


def _v2_apply_regional_name(db, scope, aggregate_uid, body, base_revision, now_ms):
    fields = body.get("fields")
    if body.get("action") not in ("upsert", "archive") or not isinstance(fields, dict):
        return "REJECTED", None, None, None
    expected = {"entity_type", "entity_uid", "name_field", "name", "regional_name",
                "regional_language", "source_name_hash", "translation_origin"}
    if set(fields) != expected or any(not isinstance(v, str) for v in fields.values()):
        return "REJECTED", None, None, None
    entity = fields["entity_type"]
    if (entity not in _REGIONAL_ENTITIES or fields["name_field"] != "name"
            or fields["regional_language"] not in _REGIONAL_LANGUAGES
            or fields["translation_origin"] not in ("MANUAL", "AUTO")
            or not V2_IDENTIFIER_RE.fullmatch(fields["entity_uid"])
            or any(not 1 <= len(fields[k]) <= 180 or fields[k] != fields[k].strip()
                   or re.search(r"[\x00-\x1f\x7f]", fields[k]) for k in ("name", "regional_name"))
            or fields["source_name_hash"] != hashlib.sha256(fields["name"].encode("utf-8")).hexdigest()):
        return "REJECTED", None, None, None
    host, actual_name = _v2_regional_source(db, scope, entity, fields["entity_uid"])
    if body["action"] == "upsert" and actual_name.strip() != fields["name"]:
        return "CONFLICT", None, None, None
    existing = db.execute(text("""
        SELECT * FROM mst_regional_names
        WHERE tenant_id=:tid AND branch_id=:bid AND record_uid=:ruid
    """), {**scope, "ruid": aggregate_uid}).mappings().first()
    identity = _v2_get_identity(db, scope["bid"], "regional_name_" + entity.lower(), aggregate_uid)
    if identity and int(identity["tenant_id"]) != int(scope["tid"]):
        _v2_projection_required("Regional name scope mismatch")
    known = int(identity["server_revision"]) if identity else int(existing["record_version"]) if existing else 0
    if base_revision != known:
        return "CONFLICT", None, None, None
    if existing and any(existing[k] != fields[k] for k in ("entity_type", "entity_uid", "name_field", "regional_language")):
        return "REJECTED", None, None, None
    duplicate = db.execute(text("""
        SELECT record_uid FROM mst_regional_names WHERE tenant_id=:tid AND branch_id=:bid
          AND entity_type=:entity_type AND entity_host_key=:host AND name_field=:name_field
          AND regional_language=:regional_language AND record_uid<>:ruid
    """), {**scope, **fields, "host": host, "ruid": aggregate_uid}).first()
    if duplicate or (body["action"] == "archive" and existing is None):
        return "CONFLICT", None, None, None
    values = {**fields, "tenant_id": scope["tid"], "branch_id": scope["bid"],
              "record_uid": aggregate_uid, "entity_host_key": host, "actor_uid": str(scope["uid"]),
              "record_version": known + 1, "modified_at_ms": now_ms,
              "deleted_at_ms": now_ms if body["action"] == "archive" else None}
    if existing is None:
        columns = list(values)
        db.execute(text("INSERT INTO mst_regional_names (" + ",".join(columns) + ") VALUES (" +
                        ",".join(":" + k for k in columns) + ")"), values)
    else:
        update = ",".join(k + "=:" + k for k in values if k not in ("tenant_id", "branch_id", "record_uid"))
        db.execute(text("UPDATE mst_regional_names SET " + update +
                        " WHERE tenant_id=:tenant_id AND branch_id=:branch_id AND record_uid=:record_uid"), values)
    _v2_upsert_identity(db, scope, "regional_name_" + entity.lower(), aggregate_uid,
                       aggregate_uid, known + 1, now_ms, identity)
    return "APPLIED", known + 1, _v2_regional_aggregate(values), dict(existing) if existing else None

