"""Shared SQL constants, scope/validation primitives, decimal helpers, and dynamic engine/branch hooks."""
from __future__ import annotations

import re
import sys
from uuid import UUID

from sqlalchemy import text

from app.core import pilot
from app.core.database import get_engine
from app.core.errors import ApiError


def resolve_engine():
    """Dynamically resolve app.modules.sync.service.get_engine to preserve monkeypatch compatibility."""
    svc = sys.modules.get("app.modules.sync.service")
    fn = getattr(svc, "get_engine", None) if svc is not None else None
    return fn() if callable(fn) else get_engine()


def resolve_branch(conn, scope, *, lock=False, engine=None):
    """Dynamically resolve app.modules.sync.service._branch to preserve monkeypatch compatibility."""
    svc = sys.modules.get("app.modules.sync.service")
    fn = getattr(svc, "_branch", None) if svc is not None else None
    if callable(fn) and fn is not _branch:
        return fn(conn, scope, lock=lock, engine=engine)
    return _branch(conn, scope, lock=lock, engine=engine)


DEFAULT_LIMIT = 50
MAX_LIMIT = 100
MAX_PROBE_LENGTH = 80

BRANCH_SQL = text("""
SELECT t.tenant_id,t.branch_id,t.tenant_name,t.branch_name,t.sync_revision,
       t.tenant_status,t.branch_status
FROM org_tenants t
WHERE t.tenant_id=:tid AND t.branch_id=:bid
  AND t.tenant_status='active' AND t.branch_status='active'
""")

SCOPE_SQL = text("""
SELECT t.tenant_id,t.branch_id,t.tenant_name,t.branch_name,t.sync_revision,
       p.plan_code
FROM org_tenants t
JOIN org_devices d ON d.device_id=:did AND d.branch_id=t.branch_id AND d.tenant_id=t.tenant_id
JOIN org_licenses l ON l.license_id=d.license_id AND l.branch_id=t.branch_id AND l.tenant_id=t.tenant_id
JOIN org_plans p ON p.plan_id=l.plan_id
WHERE t.tenant_id=:tid AND t.branch_id=:bid
  AND t.tenant_status='active' AND t.branch_status='active'
  AND l.status='active'
""")

CATALOG_SQL = text("""
SELECT bp.product_id,p.product_code,p.product_name,p.product_type,
       p.track_stock,p.barcode,p.category_id,c.category_name,
       p.unit_id,u.unit_symbol,u.quantity_decimals,
       bp.selling_price,bp.is_available,bp.is_visible_online,
       bp.record_version
FROM mst_branch_products bp
JOIN mst_products p ON p.product_id=bp.product_id
JOIN mst_categories c ON c.category_id=p.category_id
JOIN mst_units u ON u.unit_id=p.unit_id
WHERE bp.tenant_id=:tid AND bp.branch_id=:bid
  AND bp.product_id>:after_id
  AND p.status='active' AND c.status='active' AND u.status='active'
ORDER BY bp.product_id
LIMIT :limit
""")

CHANGE_SQL = text("""
SELECT change_seq,entity_type,entity_key,record_version,change_kind,
       origin_operation_id
FROM ops_sync_changes
WHERE tenant_id=:tid AND branch_id=:bid AND change_seq>:cursor
ORDER BY change_seq LIMIT :limit
""")

OPERATION_SQL = text("""
SELECT operation_id,device_id,request_sha256,process_status,result_code,
       result_entity_key,last_change_seq
FROM ops_sync_operations
WHERE tenant_id=:tid AND branch_id=:bid AND operation_id=:opid
""")

INSERT_RECEIPT_SQL = text("""
INSERT INTO ops_sync_operations
(tenant_id,branch_id,device_id,user_id,operation_id,local_sequence,
 request_sha256,entity_type,entity_key,operation_kind,process_status,
 result_code,result_entity_key,last_change_seq)
VALUES
(:tid,:bid,:did,:uid,:opid,:local_seq,:digest,'sync_probe',:entity_key,
 'update','applied','PROBE_ACCEPTED',:entity_key,:seq)
""")

SEQUENCE_SQL = text("""
SELECT operation_id FROM ops_sync_operations
WHERE device_id=:did AND local_sequence=:local_seq
""")

INSERT_CHANGE_SQL = text("""
INSERT INTO ops_sync_changes
(tenant_id,branch_id,change_seq,entity_type,entity_key,
 record_version,change_kind,origin_operation_id)
VALUES (:tid,:bid,:seq,'sync_probe',:entity_key,1,'upsert',:opid)
""")

def _active(session=None):
    return pilot.enabled("KALLAH_SYNC_PHASE0_ENABLED", session, "inventory.view")


def _enabled(session):
    if not _active(session):
        raise ApiError(503, "SYNC_DISABLED", "Phase-0 sync is not enabled for this device")


def _actor(session: dict, *, write: bool = False, require_enabled: bool = True) -> dict:
    if require_enabled:
        _enabled(session)
    if not isinstance(session, dict):
        raise ApiError(401, "AUTH_REQUIRED", "Authentication required")
    for key in ("tenant_id", "branch_id", "device_id", "user_id"):
        v = session.get(key)
        if type(v) is not int or v <= 0:
            raise ApiError(401, "INVALID_SESSION", "Invalid device scope")
    # Until a signed effective permission snapshot is approved, expose this
    # Phase-0-only diagnostic transport to the owner, never staff.
    if session.get("role_code") != "owner":
        raise ApiError(403, "NOT_ALLOWED", "Owner authorization required")
    return {
        "tid": session["tenant_id"], "bid": session["branch_id"],
        "did": session["device_id"], "uid": session["user_id"],
    }

def _positive(value, field, *, allow_zero=False, default=None, maximum=None):
    if value is None:
        if default is not None:
            return default
        raise ApiError(400, "INVALID_INPUT", f"{field} is required")
    try:
        # Reject bools, floats, negative values, scientific notation.
        s = str(value)
        if not re.fullmatch(r"0|[1-9][0-9]{0,17}", s):
            raise ValueError()
        n = int(s)
    except (TypeError, ValueError):
        raise ApiError(400, "INVALID_INPUT", f"Invalid {field}")
    if (n < 0 if allow_zero else n <= 0) or (maximum is not None and n > maximum):
        raise ApiError(400, "INVALID_INPUT", f"Invalid {field}")
    return n

def _uuid(value):
    try:
        normalized = str(UUID(str(value)))
        if len(str(value)) != 36:
            raise ValueError()
        return normalized
    except (ValueError, TypeError, AttributeError):
        raise ApiError(400, "INVALID_OPERATION", "Invalid operation ID")

def _row(conn, query, args):
    return conn.execute(query, args).mappings().first()

def _lock_clause(engine):
    # SQLite is only used for deterministic unit tests. It has no MySQL row
    # locks, so those tests are NOT concurrency/prod-DB proof.
    return "" if engine.dialect.name == "sqlite" else " FOR UPDATE"

def _branch(conn, scope, *, lock=False, engine=None):
    query = BRANCH_SQL if not lock else text(str(BRANCH_SQL) + _lock_clause(engine))
    row = _row(conn, query, scope)
    if row is None:
        raise ApiError(403, "BRANCH_REVOKED", "Branch is unavailable")
    return row


MAX_SNAPSHOT_PRODUCTS = 10000


def _v2_paise_to_decimal_str(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    a = abs(paise)
    return f"{sign}{a // 100}.{a % 100:02d}"


def _v2_decimal_to_paise(val) -> int:
    from decimal import Decimal
    if val is None:
        return 0
    return int((Decimal(str(val)) * 100).quantize(Decimal("1")))


def _v2_milli_to_decimal_str(milli: int) -> str:
    sign = "-" if milli < 0 else ""
    a = abs(milli)
    return f"{sign}{a // 1000}.{a % 1000:03d}"


def _v2_decimal_to_milli(val) -> int:
    from decimal import Decimal
    if val is None:
        return 0
    return int((Decimal(str(val)) * 1000).quantize(Decimal("1")))
