"""Standard safe HTTP errors; never return tracebacks or database internals."""

from __future__ import annotations

from flask import current_app, g
from werkzeug.exceptions import HTTPException

from app.core.response import failure
from app.core.tracing import emit_trace


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, *, details: dict | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details


def register_error_handlers(app):
    @app.errorhandler(ApiError)
    def known_error(error):
        emit_trace(
            "api_error",
            stage="error_handler",
            status_code=error.status,
            error_code=error.code,
        )
        return failure(error.code, error.message, error.status, details=error.details)

    @app.errorhandler(HTTPException)
    def http_error(error):
        status = error.code or 500
        emit_trace(
            "api_error",
            stage="http_exception",
            status_code=status,
            error_code="HTTP_ERROR",
        )
        return failure(
            "HTTP_ERROR",
            "Invalid API request" if status < 500 else "Service unavailable",
            status,
        )

    @app.errorhandler(Exception)
    def unknown_error(error):
        # Do not log raw exception text: provider errors may include secrets.
        current_app.logger.error(
            "Unhandled API error type=%s request_id=%s trace_id=%s",
            type(error).__name__,
            g.get("request_id"),
            g.get("trace_id"),
        )
        emit_trace(
            "api_error",
            stage="unhandled_exception",
            status_code=500,
            error_code=type(error).__name__,
        )
        return failure("INTERNAL_ERROR", "Internal server error", 500)
