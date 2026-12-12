"""Sync v2 peer change feed (with branch-row lock) and device checkpoint updates."""
from __future__ import annotations

import json

from sqlalchemy import text

from app.core.database import begin_transaction
from app.core.errors import ApiError
from app.core.tracing import emit_trace, operation_trace_scope, update_operation_trace
from app.modules.sync.business.financial_graph import _V2_FINANCIAL_DOMAINS
from app.modules.sync.shared.primitives import _positive, resolve_engine
from app.modules.sync.v2.constants import V2_FILTER_VERSION, V2_MAX_CHANGES
from app.modules.sync.v2.context import (
    _v2_enabled_domains_for_policy,
    _v2_ensure_epoch,
    _v2_has_schema,
    _v2_load_context,
    _v2_now_ms,
    _v2_scope_envelope,
    _v2_stream_domains,
    _v2_verify_scope,
)


def v2_changes(session: dict, args) -> dict:
    stream = args.get("stream", "general")
    filter_ver = _positive(args.get("filter_version", V2_FILTER_VERSION), "filter_version")
    after = _positive(args.get("after", 0), "after", allow_zero=True)
    limit = _positive(args.get("limit", V2_MAX_CHANGES), "limit", maximum=V2_MAX_CHANGES)
    if filter_ver != V2_FILTER_VERSION:
        raise ApiError(400, "UNSUPPORTED_FILTER_VERSION", "Unsupported filter_version")
    engine = resolve_engine()
    with begin_transaction(engine) as db:
        if not _v2_has_schema(db):
            raise ApiError(503, "SYNC_V2_SCHEMA_REQUIRED", "v2 replication schema is not installed")
        scope, _, decisions, _, installation_uid, branch = _v2_load_context(
            db, session, lock_branch=True, engine=engine
        )
        epoch = _v2_ensure_epoch(db, scope, branch)
        _v2_verify_scope(dict(args), scope, installation_uid, epoch)
        floor_seq = int(branch.get("replica_floor_seq") or 0)
        head_seq = int(branch.get("replica_head_seq") or 0)
        if after < floor_seq or after > head_seq:
            raise ApiError(410, "REPLICA_SNAPSHOT_REQUIRED", "Cursor outside retained change window")
        enabled = _v2_enabled_domains_for_policy(decisions, db)
        domains = sorted(_v2_stream_domains(stream, enabled))
        if not domains:
            return {
                **_v2_scope_envelope(scope, installation_uid, epoch),
                "stream": stream,
                "filter_version": filter_ver,
                "after": after,
                "scanned_through": head_seq,
                "more": False,
                "changes": [],
            }
        placeholders = ",".join(f":d{i}" for i in range(len(domains)))
        dom_params = {f"d{i}": d for i, d in enumerate(domains)}
        rows = db.execute(text(f"""
            SELECT record_uid, change_seq, aggregate_kind, aggregate_uid, base_revision,
                   result_revision, event_body
            FROM ops_replica_log
            WHERE tenant_id=:tid AND branch_id=:bid AND result_code='APPLIED'
              AND change_seq>:after AND aggregate_kind IN ({placeholders})
            ORDER BY change_seq ASC
            LIMIT :lim
        """), {"tid": scope["tid"], "bid": scope["bid"], "after": after, "lim": limit + 1, **dom_params}).mappings().all()
    more = len(rows) > limit
    page = rows[:limit]
    scanned_through = int(page[-1]["change_seq"]) if (more and page) else head_seq
    changes = [{
        "sequence": int(r["change_seq"]),
        "aggregate_kind": r["aggregate_kind"],
        "aggregate_uid": r["aggregate_uid"],
        "base_revision": int(r["base_revision"]),
        "revision": int(r["result_revision"]),
        "branch_uid": str(scope["bid"]),
        "tenant_uid": str(scope["tid"]),
        "aggregate": json.loads(r["event_body"]) if r["event_body"] else {},
    } for r in page]
    emit_trace(
        "peer_pull_served",
        stage="sync_v2_changes",
        sync_engine="business_v2",
        domain=stream,
        installation_uid=installation_uid,
        change_seq=scanned_through,
        row_count=len(changes),
        peer_sqlite_committed=False,
    )
    for row in page:
        emit_trace(
            "peer_pull_change_served",
            stage="sync_v2_changes",
            sync_engine="financial_v2" if row["aggregate_kind"] in _V2_FINANCIAL_DOMAINS else "business_v2",
            domain=row["aggregate_kind"],
            installation_uid=installation_uid,
            origin_operation_uid=row["record_uid"],
            aggregate_kind=row["aggregate_kind"],
            aggregate_uid=row["aggregate_uid"],
            change_seq=int(row["change_seq"]),
            result_revision=int(row["result_revision"]),
            peer_sqlite_committed=False,
        )
    return {
        **_v2_scope_envelope(scope, installation_uid, epoch),
        "stream": stream,
        "filter_version": filter_ver,
        "after": after,
        "scanned_through": scanned_through,
        "more": more,
        "changes": changes,
    }


def v2_checkpoints(session: dict, body: dict) -> dict:
    from uuid import uuid4
    stream = body.get("stream")
    filter_ver = _positive(body.get("filter_version"), "filter_version")
    applied_seq = _positive(body.get("applied_seq"), "applied_seq", allow_zero=True)
    if filter_ver != V2_FILTER_VERSION:
        raise ApiError(400, "UNSUPPORTED_FILTER_VERSION", "Unsupported filter_version")
    engine = resolve_engine()
    with operation_trace_scope(sync_engine="business_v2", domain=stream, applied_seq=applied_seq):
        with begin_transaction(engine) as db:
            if not _v2_has_schema(db):
                raise ApiError(503, "SYNC_V2_SCHEMA_REQUIRED", "v2 replication schema is not installed")
            scope, _, decisions, _, installation_uid, branch = _v2_load_context(
                db, session, lock_branch=True, engine=engine
            )
            update_operation_trace(installation_uid=installation_uid)
            epoch = _v2_ensure_epoch(db, scope, branch)
            _v2_verify_scope(body, scope, installation_uid, epoch)
            _v2_stream_domains(stream, _v2_enabled_domains_for_policy(decisions, db))
            head_seq = int(branch.get("replica_head_seq") or 0)
            if applied_seq > head_seq:
                raise ApiError(400, "INVALID_CHECKPOINT", "applied_seq exceeds branch head sequence")
            now_ms = _v2_now_ms()
            existing = db.execute(text("""
                SELECT record_uid FROM syn_replica_checkpoints
                WHERE tenant_id=:tid AND branch_id=:bid AND installation_uid=:inst
                  AND stream_key=:stream AND filter_version=:fver
            """), {
                "tid": scope["tid"], "bid": scope["bid"], "inst": installation_uid,
                "stream": stream, "fver": filter_ver,
            }).mappings().first()
            if existing is None:
                db.execute(text("""
                    INSERT INTO syn_replica_checkpoints
                    (tenant_id,branch_id,record_uid,installation_uid,stream_key,
                     filter_version,epoch,applied_seq,confirmed_ms,record_version,modified_at_ms)
                    VALUES (:tid,:bid,:ruid,:inst,:stream,:fver,:epoch,:seq,:now,1,:now)
                """), {
                    **scope, "ruid": str(uuid4()), "inst": installation_uid,
                    "stream": stream, "fver": filter_ver, "epoch": epoch,
                    "seq": applied_seq, "now": now_ms,
                })
            else:
                db.execute(text("""
                    UPDATE syn_replica_checkpoints
                    SET epoch=:epoch, applied_seq=:seq, confirmed_ms=:now,
                        record_version=record_version+1, modified_at_ms=:now
                    WHERE tenant_id=:tid AND branch_id=:bid AND record_uid=:ruid
                """), {
                    "tid": scope["tid"], "epoch": epoch, "seq": applied_seq, "now": now_ms,
                    "bid": scope["bid"], "ruid": existing["record_uid"],
                })
        emit_trace(
            "peer_checkpoint_confirmed",
            stage="sync_v2_checkpoints",
            sync_engine="business_v2",
            domain=stream,
            installation_uid=installation_uid,
            applied_seq=applied_seq,
            commit_confirmed=True,
        )
    return {
        **_v2_scope_envelope(scope, installation_uid, epoch),
        "stream": stream,
        "filter_version": filter_ver,
        "applied_seq": applied_seq,
    }

