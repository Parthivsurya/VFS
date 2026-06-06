"""Metadata block generation and parsing."""

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from visualfs.checksum import sha256_file

METADATA_VERSION = 1


@dataclass(frozen=True)
class FileMetadata:
    filename: str
    original_extension: str
    filesize: int
    sha256: str
    width: int | None = None
    height: int | None = None
    cell_size: int | None = None
    version: int | None = None
    mode: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "filename": self.filename,
            "original_extension": self.original_extension,
            "filesize": self.filesize,
            "sha256": self.sha256,
        }
        if self.width is not None:
            data["width"] = self.width
        if self.height is not None:
            data["height"] = self.height
        if self.cell_size is not None:
            data["cell_size"] = self.cell_size
        if self.version is not None:
            data["version"] = self.version
        if self.mode is not None:
            data["mode"] = self.mode
        return data


def build_metadata(
    path: str | Path,
    *,
    width: int | None = None,
    height: int | None = None,
    cell_size: int | None = None,
    version: int | None = METADATA_VERSION,
    mode: str | None = None,
) -> FileMetadata:
    file_path = Path(path)
    stat = file_path.stat()
    return FileMetadata(
        filename=file_path.name,
        original_extension=file_path.suffix,
        filesize=stat.st_size,
        sha256=sha256_file(file_path),
        width=width,
        height=height,
        cell_size=cell_size,
        version=version,
        mode=mode,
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

    width = raw.get("width")
    height = raw.get("height")
    cell_size = raw.get("cell_size")
    version = raw.get("version")
    mode = raw.get("mode")
    for name, value in (("width", width), ("height", height), ("cell_size", cell_size)):
        if value is not None and (not isinstance(value, int) or value <= 0):
            raise ValueError(f"metadata {name} must be a positive integer")
    if version is not None and (not isinstance(version, int) or version <= 0):
        raise ValueError("metadata version must be a positive integer")
    if mode is not None and not isinstance(mode, str):
        raise ValueError("metadata mode must be a string")

    return FileMetadata(
        filename=raw["filename"],
        original_extension=raw["original_extension"],
        filesize=raw["filesize"],
        sha256=raw["sha256"].lower(),
        width=width,
        height=height,
        cell_size=cell_size,
        version=version,
        mode=mode,
    )

