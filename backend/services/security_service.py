import base64
import hashlib
from datetime import UTC, datetime, timedelta

import jwt
from cryptography.fernet import Fernet, InvalidToken
from pwdlib import PasswordHash

from backend.config import settings
from backend.errors import AppError

password_hash = PasswordHash.recommended()
JWT_ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return password_hash.verify(password, hashed_password)


def create_access_token(user_id: str) -> str:
    """Sign an access token for the user ID with the configured lifetime in minutes."""
    expires_at = datetime.now(UTC) + timedelta(minutes=settings.access_token_expire_minutes)
    return jwt.encode(
        {"sub": user_id, "exp": expires_at, "type": "access"},
        settings.secret_key,
        algorithm=JWT_ALGORITHM,
    )


def decode_access_token(token: str) -> str:
    """Verify the token and return its user ID.

    An invalid signature, expired token, missing user ID or wrong token type raises a 401 error.
    """
    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[JWT_ALGORITHM],
        )
    except jwt.PyJWTError as exc:
        raise AppError("invalid_token", "Invalid or expired access token", 401) from exc

    user_id = payload.get("sub")
    if not user_id or payload.get("type") != "access":
        raise AppError("invalid_token", "Invalid access token", 401)
    return user_id


def _fernet() -> Fernet:
    """Use the Plaid key if configured, otherwise derive a key from the app secret.

    An invalid configured key raises a 500 error.
    """
    if settings.plaid_encryption_key:
        key = settings.plaid_encryption_key.encode()
    else:
        digest = hashlib.sha256(settings.secret_key.encode()).digest()
        key = base64.urlsafe_b64encode(digest)
    try:
        return Fernet(key)
    except ValueError as exc:
        raise AppError(
            "invalid_encryption_key",
            "PLAID_ENCRYPTION_KEY must be a valid Fernet key",
            500,
        ) from exc


def encrypt_secret(value: str) -> str:
    """Encrypt a credential for storage. Keep the same key available to read it later."""
    return _fernet().encrypt(value.encode()).decode()


def decrypt_secret(value: str) -> str:
    """Recover a stored credential or raise a 500 error if its ciphertext fails verification."""
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken as exc:
        raise AppError(
            "decryption_failed",
            "Stored Plaid credentials could not be decrypted",
            500,
        ) from exc
