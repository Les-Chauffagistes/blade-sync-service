import base64
import binascii
import hashlib
import hmac
import json
import time
from contextvars import ContextVar

from fastapi import HTTPException


# Le générateur ne transmet pas le token aux méthodes de impl/ : la dépendance de sécurité (async, donc dans la
# tâche de la requête) pose le compte ici, et impl/devices.py le relit.
current_user_id: ContextVar[str] = ContextVar("current_user_id")


class InvalidToken(Exception):
    pass


def _b64url(data: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    except (binascii.Error, ValueError):
        raise InvalidToken("encodage") from None


def decode_access_token(token: str, secret: str, now: float | None = None) -> dict:
    parts = token.split(".")
    if len(parts) != 3:
        raise InvalidToken("format")
    try:
        header = json.loads(_b64url(parts[0]))
        payload = json.loads(_b64url(parts[1]))
    except ValueError:
        raise InvalidToken("json") from None
    if not isinstance(header, dict) or header.get("alg") != "HS256" or not isinstance(payload, dict):
        raise InvalidToken("algorithme")
    expected = hmac.new(secret.encode(), f"{parts[0]}.{parts[1]}".encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(expected, _b64url(parts[2])):
        raise InvalidToken("signature")
    if payload.get("type") != "access":
        raise InvalidToken("type")
    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or isinstance(exp, bool) or exp <= (time.time() if now is None else now):
        raise InvalidToken("expiré")
    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub:
        raise InvalidToken("sub")
    return payload


def user_id_from_header(authorization: str | None, secret: str) -> str:
    """Identifiant du compte, ou HTTPException 401."""
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    token = authorization[7:] if authorization[:7].lower() == "bearer " else authorization
    try:
        return decode_access_token(token.strip(), secret)["sub"]
    except InvalidToken:
        raise HTTPException(status_code=401, detail="Invalid token") from None
