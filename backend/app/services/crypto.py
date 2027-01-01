"""Fernet credential encryption and 0600 ephemeral secret file helpers."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode


def get_fernet(settings: Settings) -> Fernet:
    """Validate and construct a Fernet cipher from Settings without ever logging secrets."""
    raw_key = settings.fernet_key
    if raw_key is None:
        raise AppError(
            status_code=500,
            error_code=ErrorCode.CREDENTIAL_ENCRYPTION_NOT_CONFIGURED,
            detail="Credential encryption key (FERNET_KEY) is not configured.",
        )

    stripped = raw_key.strip()
    if not stripped or stripped.upper().startswith("CHANGE_ME"):
        raise AppError(
            status_code=500,
            error_code=ErrorCode.CREDENTIAL_ENCRYPTION_NOT_CONFIGURED,
            detail="Credential encryption key (FERNET_KEY) is not configured.",
        )

    try:
        key_bytes = stripped.encode("ascii")
        return Fernet(key_bytes)
    except (UnicodeEncodeError, ValueError, TypeError):
        raise AppError(
            status_code=500,
            error_code=ErrorCode.CREDENTIAL_ENCRYPTION_NOT_CONFIGURED,
            detail="Credential encryption key (FERNET_KEY) is malformed.",
        ) from None


def encrypt_secret(plaintext: str, settings: Settings) -> str:
    """Encrypt a plaintext credential secret into a Fernet ciphertext string."""
    fernet = get_fernet(settings)
    token = fernet.encrypt(plaintext.encode("utf-8"))
    return token.decode("ascii")


def decrypt_secret(ciphertext: str, settings: Settings) -> str:
    """Decrypt a stored Fernet ciphertext string back into plaintext."""
    fernet = get_fernet(settings)
    try:
        plaintext_bytes = fernet.decrypt(ciphertext.encode("ascii"))
        return plaintext_bytes.decode("utf-8")
    except (InvalidToken, UnicodeEncodeError, UnicodeDecodeError, ValueError):
        raise AppError(
            status_code=500,
            error_code=ErrorCode.CREDENTIAL_DECRYPTION_FAILED,
            detail="Failed to decrypt stored credential secret.",
        ) from None


@contextmanager
def ephemeral_secret_file(
    secret: str | bytes,
    *,
    prefix: str = "ansiblete-secret-",
    suffix: str = "",
    directory: str | Path | None = None,
    trailing_newline: bool = False,
) -> Iterator[Path]:
    """Write a secret to a mode-0600 temporary file and unconditionally unlink it on exit."""
    payload = secret.encode("utf-8") if isinstance(secret, str) else bytes(secret)
    if trailing_newline and not payload.endswith(b"\n"):
        payload += b"\n"

    dir_arg = str(directory) if directory is not None else None
    fd, raw_path = tempfile.mkstemp(prefix=prefix, suffix=suffix, dir=dir_arg)
    secret_path = Path(raw_path)
    try:
        os.fchmod(fd, 0o600)
        view = memoryview(payload)
        written = 0
        total = len(payload)
        while written < total:
            n = os.write(fd, view[written:])
            if n <= 0:
                raise OSError("Short write while creating ephemeral secret file.")
            written += n
        os.close(fd)
        fd = -1
        yield secret_path
    finally:
        if fd >= 0:
            os.close(fd)
        with suppress(FileNotFoundError):
            os.unlink(secret_path)
