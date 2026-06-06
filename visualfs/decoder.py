"""Frame-to-file decoder."""

from dataclasses import dataclass
from pathlib import Path

from visualfs.checksum import sha256_file
from visualfs.frame_generator import DEFAULT_CELL_SIZE, DEFAULT_HEIGHT, DEFAULT_WIDTH
from visualfs.frame_reader import DecodedFrame, FrameReadError, read_frame
from visualfs.metadata import FileMetadata, metadata_from_bytes


class DecodeError(ValueError):
    """Raised when frames cannot be reconstructed into a valid file."""


class IntegrityError(DecodeError):
    """Raised when the decoded file hash does not match metadata."""


@dataclass(frozen=True)
class DecodeResult:
    frames_dir: Path
    output_path: Path
    metadata: FileMetadata
    sha256: str
    total_frames: int


def _resolve_output_path(output_path: str | Path | None, metadata: FileMetadata) -> Path:
    if output_path is None:
        return Path(metadata.filename)

    destination = Path(output_path)
    if destination.exists() and destination.is_dir():
        return destination / metadata.filename
    return destination


def _load_frames(
    frames_dir: Path,
    *,
    width: int,
    height: int,
    cell_size: int,
) -> dict[int, DecodedFrame]:
    frame_paths = sorted(frames_dir.glob("*.png"))
    if not frame_paths:
        raise DecodeError(f"no PNG frames found in {frames_dir}")

    frames: dict[int, DecodedFrame] = {}
    expected_total: int | None = None
    for frame_path in frame_paths:
        try:
            frame = read_frame(
                frame_path,
                width=width,
                height=height,
                cell_size=cell_size,
            )
        except FrameReadError as exc:
            raise DecodeError(str(exc)) from exc

        header = frame.header
        if expected_total is None:
            expected_total = header.total_frames
        elif header.total_frames != expected_total:
            raise DecodeError(
                f"{frame_path} declares total_frames={header.total_frames}; "
                f"expected {expected_total}"
            )
        if header.frame_number in frames:
            raise DecodeError(f"duplicate frame number {header.frame_number}")
        frames[header.frame_number] = frame

    assert expected_total is not None
    missing = sorted(set(range(1, expected_total + 1)).difference(frames))
    if missing:
        raise DecodeError(f"missing frame numbers: {missing}")
    if len(frames) != expected_total:
        extras = sorted(number for number in frames if number > expected_total)
        raise DecodeError(
            f"expected {expected_total} frames, found {len(frames)}"
            + (f"; extras: {extras}" if extras else "")
        )
    return frames


def decode_frames(
    frames_dir: str | Path,
    output_path: str | Path | None = None,
    *,
    overwrite: bool = True,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    cell_size: int = DEFAULT_CELL_SIZE,
) -> DecodeResult:
    """Decode VisualFS PNG frames into the original file bytes."""
    source_dir = Path(frames_dir)
    if not source_dir.is_dir():
        raise FileNotFoundError(f"frames directory does not exist: {source_dir}")

    frames = _load_frames(
        source_dir,
        width=width,
        height=height,
        cell_size=cell_size,
    )
    metadata = metadata_from_bytes(frames[1].payload)
    destination = _resolve_output_path(output_path, metadata)
    if destination.exists() and not overwrite:
        raise FileExistsError(f"output file already exists: {destination}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with destination.open("wb") as output:
        for frame_number in range(2, len(frames) + 1):
            payload = frames[frame_number].payload
            remaining = metadata.filesize - written
            if remaining <= 0 and payload:
                raise DecodeError("payload contains bytes beyond metadata filesize")
            chunk = payload[:remaining]
            output.write(chunk)
            written += len(chunk)

    if written != metadata.filesize:
        raise DecodeError(
            f"decoded {written} bytes but metadata expects {metadata.filesize}"
        )

    actual_sha256 = sha256_file(destination)
    if actual_sha256 != metadata.sha256:
        raise IntegrityError(
            f"SHA256 mismatch: metadata={metadata.sha256} actual={actual_sha256}"
        )

    return DecodeResult(
        frames_dir=source_dir,
        output_path=destination,
        metadata=metadata,
        sha256=actual_sha256,
        total_frames=len(frames),
    )
