"""Checksum and cryptographic hash helpers."""

from pathlib import Path
import hashlib
import zlib


def crc32_bytes(data: bytes) -> int:
    """Return an unsigned CRC32 for frame payload validation."""
    return zlib.crc32(data) & 0xFFFFFFFF


def sha256_file(path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute the SHA256 digest for a file without loading it all at once."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as file:
        for chunk in iter(lambda: file.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()

