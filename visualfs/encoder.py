"""File-to-frame encoder."""

from dataclasses import dataclass
from math import ceil
from pathlib import Path

from visualfs.frame_generator import (
    DEFAULT_CELL_SIZE,
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    frame_payload_capacity,
    save_frame,
)
from visualfs.metadata import FileMetadata, build_metadata, metadata_to_bytes


@dataclass(frozen=True)
class EncodeResult:
    input_path: Path
    output_dir: Path
    metadata: FileMetadata
    total_frames: int
    payload_capacity: int


def _frame_path(output_dir: Path, frame_number: int) -> Path:
    return output_dir / f"frame_{frame_number:06d}.png"


def encode_file(
    input_path: str | Path,
    output_dir: str | Path,
    *,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    cell_size: int = DEFAULT_CELL_SIZE,
    force: bool = False,
) -> EncodeResult:
    """Encode a binary file into VisualFS PNG frames."""
    source = Path(input_path)
    destination = Path(output_dir)
    if not source.is_file():
        raise FileNotFoundError(f"input file does not exist: {source}")

    destination.mkdir(parents=True, exist_ok=True)
    existing_frames = sorted(destination.glob("frame_*.png"))
    if existing_frames:
        if not force:
            raise FileExistsError(
                f"{destination} already contains VisualFS frames; use force=True to replace"
            )
        for frame in existing_frames:
            frame.unlink()

    capacity = frame_payload_capacity(width, height, cell_size)
    metadata = build_metadata(source)
    metadata_payload = metadata_to_bytes(metadata)
    if len(metadata_payload) > capacity:
        raise ValueError(
            f"metadata payload has {len(metadata_payload)} bytes but frame capacity is "
            f"{capacity} bytes"
        )

    data_frames = ceil(metadata.filesize / capacity) if metadata.filesize else 0
    total_frames = 1 + data_frames

    save_frame(
        metadata_payload,
        frame_number=1,
        total_frames=total_frames,
        output_path=_frame_path(destination, 1),
        width=width,
        height=height,
        cell_size=cell_size,
    )

    frame_number = 2
    with source.open("rb") as file:
        for chunk in iter(lambda: file.read(capacity), b""):
            save_frame(
                chunk,
                frame_number=frame_number,
                total_frames=total_frames,
                output_path=_frame_path(destination, frame_number),
                width=width,
                height=height,
                cell_size=cell_size,
            )
            frame_number += 1

    return EncodeResult(
        input_path=source,
        output_dir=destination,
        metadata=metadata,
        total_frames=total_frames,
        payload_capacity=capacity,
    )

