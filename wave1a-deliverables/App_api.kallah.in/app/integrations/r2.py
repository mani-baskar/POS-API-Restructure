"""Lazy server-only Cloudflare R2 client and approved object-key policy."""

from __future__ import annotations

import os
import time
from functools import lru_cache
from uuid import UUID

import boto3
from botocore.config import Config

from app.core.config import is_local_dev, required
from app.core.tracing import emit_trace


def _r2_error_code(exc: Exception) -> str:
    resp = getattr(exc, "response", None)
    if isinstance(resp, dict):
        err = resp.get("Error")
        if isinstance(err, dict) and err.get("Code"):
            return str(err["Code"])
    return type(exc).__name__


class _TracedR2Client:
    """Transparent S3/R2 client proxy separating presign issuance from verification.

    - ``generate_presigned_url`` emits ``r2_presign_issued`` with
      ``transfer_verified=False`` and ``object_verified=False`` (never claims
      the client uploaded or downloaded bytes, and never logs signed URLs).
    - ``head_object`` emits ``r2_object_verified`` ONLY AFTER R2 responds cleanly.
    - ``get_object`` emits ``r2_object_read`` ONLY AFTER R2 responds cleanly.
    - ``put_object`` emits ``r2_object_written`` ONLY AFTER R2 confirms write.
    - ``list_objects_v2`` emits ``r2_list_checked`` ONLY AFTER R2 responds cleanly.
    """

    def __init__(self, client):
        self._client = client

    def __getattr__(self, name: str):
        return getattr(self._client, name)

    def generate_presigned_url(self, ClientMethod: str, Params: dict | None = None, **kwargs):
        started = time.monotonic_ns()
        bucket = (Params or {}).get("Bucket")
        try:
            url = self._client.generate_presigned_url(ClientMethod, Params=Params, **kwargs)
        except Exception as exc:
            emit_trace(
                "r2_operation_failed",
                stage="r2",
                r2_op=f"presign_{ClientMethod}",
                r2_bucket=bucket,
                object_verified=False,
                transfer_verified=False,
                error_code=_r2_error_code(exc),
                duration_ms=round((time.monotonic_ns() - started) / 1_000_000, 2),
            )
            raise
        emit_trace(
            "r2_presign_issued",
            stage="r2",
            r2_op=ClientMethod,
            r2_bucket=bucket,
            object_verified=False,
            transfer_verified=False,
            duration_ms=round((time.monotonic_ns() - started) / 1_000_000, 2),
        )
        return url

    def head_object(self, **kwargs):
        started = time.monotonic_ns()
        bucket = kwargs.get("Bucket")
        try:
            result = self._client.head_object(**kwargs)
        except Exception as exc:
            emit_trace(
                "r2_operation_failed",
                stage="r2",
                r2_op="head_object",
                r2_bucket=bucket,
                object_verified=False,
                transfer_verified=False,
                error_code=_r2_error_code(exc),
                duration_ms=round((time.monotonic_ns() - started) / 1_000_000, 2),
            )
            raise
        emit_trace(
            "r2_object_verified",
            stage="r2",
            r2_op="head_object",
            r2_bucket=bucket,
            object_verified=True,
            transfer_verified=False,
            duration_ms=round((time.monotonic_ns() - started) / 1_000_000, 2),
        )
        return result

    def get_object(self, **kwargs):
        started = time.monotonic_ns()
        bucket = kwargs.get("Bucket")
        try:
            result = self._client.get_object(**kwargs)
        except Exception as exc:
            emit_trace(
                "r2_operation_failed",
                stage="r2",
                r2_op="get_object",
                r2_bucket=bucket,
                object_verified=False,
                transfer_verified=False,
                error_code=_r2_error_code(exc),
                duration_ms=round((time.monotonic_ns() - started) / 1_000_000, 2),
            )
            raise
        emit_trace(
            "r2_object_read",
            stage="r2",
            r2_op="get_object",
            r2_bucket=bucket,
            object_verified=True,
            transfer_verified=False,
            duration_ms=round((time.monotonic_ns() - started) / 1_000_000, 2),
        )
        return result

    def put_object(self, **kwargs):
        started = time.monotonic_ns()
        bucket = kwargs.get("Bucket")
        try:
            result = self._client.put_object(**kwargs)
        except Exception as exc:
            emit_trace(
                "r2_operation_failed",
                stage="r2",
                r2_op="put_object",
                r2_bucket=bucket,
                object_verified=False,
                transfer_verified=False,
                error_code=_r2_error_code(exc),
                duration_ms=round((time.monotonic_ns() - started) / 1_000_000, 2),
            )
            raise
        emit_trace(
            "r2_object_written",
            stage="r2",
            r2_op="put_object",
            r2_bucket=bucket,
            object_verified=True,
            transfer_verified=False,
            duration_ms=round((time.monotonic_ns() - started) / 1_000_000, 2),
        )
        return result

    def list_objects_v2(self, **kwargs):
        started = time.monotonic_ns()
        bucket = kwargs.get("Bucket")
        try:
            result = self._client.list_objects_v2(**kwargs)
        except Exception as exc:
            emit_trace(
                "r2_operation_failed",
                stage="r2",
                r2_op="list_objects_v2",
                r2_bucket=bucket,
                object_verified=False,
                transfer_verified=False,
                error_code=_r2_error_code(exc),
                duration_ms=round((time.monotonic_ns() - started) / 1_000_000, 2),
            )
            raise
        emit_trace(
            "r2_list_checked",
            stage="r2",
            r2_op="list_objects_v2",
            r2_bucket=bucket,
            duration_ms=round((time.monotonic_ns() - started) / 1_000_000, 2),
        )
        return result


def wrap_r2_client(client):
    """Wrap any S3-compatible client with non-blocking R2 trace separation."""
    if isinstance(client, _TracedR2Client):
        return client
    return _TracedR2Client(client)


@lru_cache(maxsize=1)
def get_r2_client():
    return wrap_r2_client(
        boto3.client(
            "s3",
            endpoint_url=required("R2_ENDPOINT_URL"),
            aws_access_key_id=required("R2_ACCESS_KEY_ID"),
            aws_secret_access_key=required("R2_SECRET_ACCESS_KEY"),
            region_name=os.getenv("R2_REGION", "auto"),
            config=Config(
                signature_version="s3v4",
                connect_timeout=5,
                read_timeout=10,
                retries={"max_attempts": 2, "mode": "standard"},
            ),
        )
    )


def bucket_name() -> str:
    return required("R2_BUCKET")


def check_r2() -> bool:
    """Read-only S3 ListObjects probe, not a proof that uploads work."""
    get_r2_client().list_objects_v2(Bucket=bucket_name(), MaxKeys=1)
    return True


def mutable_object_key(key: str) -> str:
    """Keep LOCAL DEV writes in the shared DEV bucket away from hosted IDs.

    Shared catalog/release reads intentionally keep their existing keys.
    Only server-generated mutable keys should pass through this helper.
    """
    return f"local-dev/{key}" if is_local_dev() else key


def _positive_id(value) -> str:
    if isinstance(value, bool):
        raise ValueError("Identifier must be a positive integer")
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Identifier must be a positive integer") from exc
    if number <= 0:
        raise ValueError("Identifier must be a positive integer")
    return str(number)


def _uuid(value) -> str:
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError("Identifier must be a UUID") from exc


def product_key(product_id, image_uuid) -> str:
    return mutable_object_key(f"catalog/products/{_positive_id(product_id)}/{_uuid(image_uuid)}.webp")


def category_key(category_id, image_uuid) -> str:
    return mutable_object_key(f"catalog/categories/{_positive_id(category_id)}/{_uuid(image_uuid)}.webp")


def branding_key(tenant_id, branch_id, kind: str, image_uuid) -> str:
    if kind not in ("logo", "banners"):
        raise ValueError("Branding kind must be logo or banners")
    return mutable_object_key(
        f"tenants/{_positive_id(tenant_id)}/branches/{_positive_id(branch_id)}"
        f"/branding/{kind}/{_uuid(image_uuid)}.webp"
    )


def temporary_key(upload_id, image_uuid) -> str:
    return mutable_object_key(f"tmp/uploads/{_uuid(upload_id)}/{_uuid(image_uuid)}.webp")
