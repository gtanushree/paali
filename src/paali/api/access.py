"""Who may touch which plant.

A sandbox plant (the public try-it page) is reachable only with the token issued when it was
created: an HMAC of its id, so a visitor can open their own sandbox and nobody else's.
A real plant's console needs the console token from the environment; device enrolment for
operators replaces it in the pilot.
"""

import hashlib
import hmac

from fastapi import Header, HTTPException

from paali.settings import get_settings


def sandbox_token(plant_id: str) -> str:
    secret = get_settings().session_secret.get_secret_value().encode()
    return hmac.new(secret, f"sandbox:{plant_id}".encode(), hashlib.sha256).hexdigest()


def check(plant_id: str, sandbox: bool, token: str | None) -> None:
    if not token:
        raise HTTPException(401, "missing access token")
    if sandbox:
        expected = sandbox_token(plant_id)
    else:
        expected = get_settings().console_token.get_secret_value()
        if not expected:
            raise HTTPException(403, "this plant's console is not enabled")
    if not hmac.compare_digest(token, expected):
        raise HTTPException(403, "not allowed for this plant")


def token_header(x_paali_token: str | None = Header(default=None)) -> str | None:
    return x_paali_token
