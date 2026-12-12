"""Shared v2 replica identity, schema introspection, and regional snapshot validation helpers."""
from __future__ import annotations

import json
import re

from sqlalchemy import text

from app.core.errors import ApiError


def _v2_table_has_columns(insp, table: str, required: set[str]) -> bool:
    if insp is None:
        return False
    try:
        if not insp.has_table(table):
            return False
        actual = {column["name"] for column in insp.get_columns(table)}
        return required.issubset(actual)
    except Exception:
        # A failed/partial schema inspection must never advertise writes.
        return False


_REGIONAL_LANGUAGES = frozenset({"ta", "hi", "ml", "te", "kn", "mr", "bn"})


def _v2_projection_required(message="Complete canonical business data is required"):
    # A repairable contract hold must not become an immutable REJECTED receipt.
    raise ApiError(409, "SYNC_V2_CANONICAL_PROJECTION_REQUIRED", message)


def _v2_validate_regional_snapshot(value):
    if value is None:
        return
    if not isinstance(value, str) or len(value.encode('utf-8')) > 8192:
        _v2_projection_required("Invalid regional name snapshot")
    try:
        names = json.loads(value)
    except (ValueError, TypeError):
        _v2_projection_required("Invalid regional name snapshot")
    if (not isinstance(names, dict) or not set(names).issubset(_REGIONAL_LANGUAGES)
            or any(not isinstance(name, str) or not 1 <= len(name) <= 180
                   or re.search(r"[\x00-\x1f\x7f]", name) for name in names.values())):
        _v2_projection_required("Invalid regional name snapshot")


def _v2_get_identity(db, branch_id: int, kind: str, uid: str):
    return db.execute(text("""
        SELECT tenant_id, record_uid, host_key, server_revision
        FROM syn_replica_identity
        WHERE branch_id=:bid AND entity_kind=:kind AND entity_uid=:uid
    """), {"bid": branch_id, "kind": kind, "uid": uid}).mappings().first()


def _v2_inventory_revision(db, scope, kind, uid, identity, host_key,
                           snapshot_uid, snapshot_revision):
    if identity is not None:
        return int(identity["server_revision"])
    if host_key is None:
        return None if uid.startswith("host:") else 0
    claimed = db.execute(text("""
        SELECT 1 FROM syn_replica_identity
        WHERE tenant_id=:tid AND branch_id=:bid AND entity_kind=:kind AND host_key=:key
    """), {**scope, "kind": kind, "key": str(host_key)}).first()
    if claimed is not None:
        return None
    # The snapshot projects older canonical rows before an identity exists.
    # Their server-derived UID must accept the revision sent in that snapshot.
    if uid.startswith("host:"):
        return snapshot_revision if uid == snapshot_uid else None
    return 0


def _v2_upsert_identity(db, scope: dict, kind: str, uid: str, host_key: str, new_rev: int, now_ms: int, existing):
    from uuid import uuid4
    if existing is None:
        db.execute(text("""
            INSERT INTO syn_replica_identity
            (tenant_id, branch_id, record_uid, entity_kind, entity_uid, host_key,
             server_revision, record_version, modified_at_ms)
            VALUES (:tid, :bid, :ruid, :kind, :uid, :hkey, :srev, 1, :now)
        """), {
            **scope, "ruid": str(uuid4()), "kind": kind, "uid": uid,
            "hkey": host_key, "srev": new_rev, "now": now_ms,
        })
    else:
        db.execute(text("""
            UPDATE syn_replica_identity
            SET host_key=:hkey, server_revision=:srev,
                record_version=record_version+1, modified_at_ms=:now
            WHERE tenant_id=:tid AND branch_id=:bid AND entity_kind=:kind AND entity_uid=:uid
        """), {
            "tid": scope["tid"], "bid": scope["bid"], "kind": kind, "uid": uid,
            "hkey": host_key, "srev": new_rev, "now": now_ms,
        })


def _v2_table_cols(db, table_name: str) -> set[str]:
    from sqlalchemy import inspect as sa_inspect
    try:
        return {c["name"] for c in sa_inspect(db).get_columns(table_name)}
    except Exception:
        return set()
