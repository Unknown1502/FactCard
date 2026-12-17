from __future__ import annotations


class ApiError(Exception):
    """Domain error rendered as {"error": {"code", "message", "details"}} (see docs/API.md)."""

    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details or {}
