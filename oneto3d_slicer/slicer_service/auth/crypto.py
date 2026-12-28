import hashlib
import hmac
import secrets

from ulid import ULID


def hash_api_key(secret: str, pepper: str) -> str:
    return hmac.new(pepper.encode(), secret.encode(), hashlib.sha256).hexdigest()


def new_secret() -> str:
    return "sk_" + secrets.token_urlsafe(32)


def new_key_id() -> str:
    return f"key_{ULID()}"


def key_prefix(secret: str) -> str:
    return secret[:8]
