import base64
import hashlib
import secrets

RUNNER_TOKEN_PREFIX = "proj_tok_"


def generate_runner_token() -> str:
    return RUNNER_TOKEN_PREFIX + secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def display_prefix(token: str) -> str:
    """Non-secret prefix shown in the UI to identify which token is active."""
    return token[: len(RUNNER_TOKEN_PREFIX) + 6]


PAT_PREFIX = "agd_pat_"


def generate_personal_token() -> tuple[str, str, str]:
    """(plaintext, hash, display prefix) of a new personal access token (ADR-0007)."""
    token = PAT_PREFIX + secrets.token_urlsafe(32)
    return token, hash_token(token), token[: len(PAT_PREFIX) + 6]


def generate_session_token() -> tuple[str, str]:
    """(plaintext for the session cookie, hash stored in the database) (ADR-0009)."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def generate_pkce_pair() -> tuple[str, str]:
    """(code_verifier, S256 code_challenge) for the GitHub authorization flow (RFC 7636)."""
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge
