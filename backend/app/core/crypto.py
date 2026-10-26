"""Symmetric encryption for secrets kept by the server (ADR-0009, research R3 and R6).

Fernet authenticates as well as encrypts, so a tampered or (with `ttl`) expired value raises
`InvalidToken` instead of decrypting to garbage. Changing the key only invalidates what it protects:
stored GitHub authorizations and in-flight logins, never sessions.
"""

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

__all__ = ["InvalidToken", "decrypt", "encrypt"]


def _fernet() -> Fernet:
    return Fernet(get_settings().token_encryption_key.encode())


def encrypt(text: str) -> str:
    return _fernet().encrypt(text.encode()).decode()


def decrypt(token: str, ttl: int | None = None) -> str:
    """The plaintext of `token`; raises InvalidToken when tampered with or older than `ttl` seconds."""
    return _fernet().decrypt(token.encode(), ttl=ttl).decode()
