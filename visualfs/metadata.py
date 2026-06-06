"""Metadata block generation and parsing."""

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from visualfs.checksum import sha256_file


@dataclass(frozen=True)
class FileMetadata:
    filename: str
    original_extension: str
    filesize: int
    sha256: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "filename": self.filename,
            "original_extension": self.original_extension,
            "filesize": self.filesize,
            "sha256": self.sha256,
        }


def build_metadata(path: str | Path) -> FileMetadata:
    file_path = Path(path)
    stat = file_path.stat()
    return FileMetadata(
        filename=file_path.name,
        original_extension=file_path.suffix,
        filesize=stat.st_size,
        sha256=sha256_file(file_path),
    )


def metadata_to_bytes(metadata: FileMetadata) -> bytes:
    return json.dumps(metadata.to_dict(), separators=(",", ":"), sort_keys=True).encode(
        "utf-8"
    )


def metadata_from_bytes(data: bytes) -> FileMetadata:
    try:
        raw = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("metadata frame does not contain valid UTF-8 JSON") from exc

    required = {"filename", "original_extension", "filesize", "sha256"}
    missing = required.difference(raw)
    if missing:
        raise ValueError(f"metadata is missing required fields: {sorted(missing)}")
    if not isinstance(raw["filename"], str):
        raise ValueError("metadata filename must be a string")
    if not isinstance(raw["original_extension"], str):
        raise ValueError("metadata original_extension must be a string")
    if not isinstance(raw["filesize"], int) or raw["filesize"] < 0:
        raise ValueError("metadata filesize must be a non-negative integer")
    if not isinstance(raw["sha256"], str) or len(raw["sha256"]) != 64:
        raise ValueError("metadata sha256 must be a 64-character hex string")
    int(raw["sha256"], 16)

    return FileMetadata(
        filename=raw["filename"],
        original_extension=raw["original_extension"],
        filesize=raw["filesize"],
        sha256=raw["sha256"].lower(),
    )

