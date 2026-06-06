"""File-to-frame encoder."""

from collections.abc import Callable
from dataclasses import dataclass
from math import ceil
from pathlib import Path
import sys

from visualfs.frame_generator import (
    DEFAULT_CELL_SIZE,
    DEFAULT_HEIGHT,
    DEFAULT_MODE,
    DEFAULT_WIDTH,
    SUPPORTED_MODES,
    frame_payload_capacity,
    save_frame,
)
from visualfs.metadata import FileMetadata, build_metadata, metadata_to_bytes


ProgressCallback = Callable[[int, int], None]


def _stderr_progress(stage: str) -> ProgressCallback:
    is_tty = sys.stderr.isatty()
    end = "" if is_tty else "\n"
    sep = "\r" if is_tty else ""

    def report(current: int, total: int) -> None:
        sys.stderr.write(f"{sep}{stage}: frame {current}/{total}{end}")
        sys.stderr.flush()
        if current == total and is_tty:
            sys.stderr.write("\n")
            sys.stderr.flush()

    return report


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
    mode: str = DEFAULT_MODE,
    force: bool = False,
    progress: ProgressCallback | bool | None = True,
) -> EncodeResult:
    """Encode a binary file into VisualFS PNG frames."""
    if mode not in SUPPORTED_MODES:
        raise ValueError(f"unknown mode {mode!r}; expected one of {SUPPORTED_MODES}")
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

    capacity = frame_payload_capacity(width, height, cell_size, mode)
    metadata = build_metadata(
        source, width=width, height=height, cell_size=cell_size, mode=mode
    )
    metadata_payload = metadata_to_bytes(metadata)
    if len(metadata_payload) > capacity:
        raise ValueError(
            f"metadata payload has {len(metadata_payload)} bytes but frame capacity is "
            f"{capacity} bytes"
        )

    data_frames = ceil(metadata.filesize / capacity) if metadata.filesize else 0
    total_frames = 1 + data_frames
    report = _resolve_progress(progress, "encode")

    save_frame(
        metadata_payload,
        frame_number=1,
        total_frames=total_frames,
        output_path=_frame_path(destination, 1),
        width=width,
        height=height,
        cell_size=cell_size,
        mode=mode,
    )
    if report is not None:
        report(1, total_frames)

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
                mode=mode,
            )
            if report is not None:
                report(frame_number, total_frames)
            frame_number += 1

    return EncodeResult(
        input_path=source,
        output_dir=destination,
        metadata=metadata,
        total_frames=total_frames,
        payload_capacity=capacity,
    )


def _resolve_progress(
    progress: ProgressCallback | bool | None, stage: str
) -> ProgressCallback | None:
    if progress is None or progress is False:
        return None
    if progress is True:
        return _stderr_progress(stage)
    return progress

