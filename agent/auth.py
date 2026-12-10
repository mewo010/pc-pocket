"""Bearer token checks for the HTTP API and the screen websocket."""

from __future__ import annotations

import secrets

from fastapi import HTTPException, Request

from .config import Config


def token_matches(expected: str, given: str) -> bool:
    """Constant-time compare of the configured token and the given one."""
    if not expected or not given:
        return False
    return secrets.compare_digest(expected.encode("utf-8"), given.encode("utf-8"))


def token_from_request(request: Request) -> str:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    # Some requests cannot send headers: <img> icons and the websocket.
    return request.query_params.get("token", "").strip()


def require_token(config: Config):
    """Make a FastAPI dependency bound to this config."""

    def dependency(request: Request) -> None:
        if not token_matches(config.token, token_from_request(request)):
            raise HTTPException(
                status_code=401,
                detail="Token rejected",
                headers={"WWW-Authenticate": "Bearer"},
            )

    return dependency


def ws_authorized(config: Config, token: str | None) -> bool:
    return token_matches(config.token, (token or "").strip())
