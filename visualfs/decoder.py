"""Frame-to-file decoder."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from visualfs.checksum import sha256_file
from visualfs.frame_generator import DEFAULT_CELL_SIZE, DEFAULT_MODE
from visualfs.frame_reader import (
    FrameReadError,
    detect_frame_parameters,
    read_frame,
)
from visualfs.metadata import FileMetadata, metadata_from_bytes


ProgressCallback = Callable[[int, int], None]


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


def _resolve_params(
    first_path: Path,
    width: int | None,
    height: int | None,
    cell_size: int | None,
    mode: str | None,
) -> tuple[int, int, int, str]:
    if (
        width is not None
        and height is not None
        and cell_size is not None
        and mode is not None
    ):
        return width, height, cell_size, mode

    preferred_cs = cell_size if cell_size is not None else DEFAULT_CELL_SIZE
    preferred_mode = mode if mode is not None else DEFAULT_MODE
    detected_w, detected_h, detected_cs, detected_mode = detect_frame_parameters(
        first_path,
        preferred_cell_size=preferred_cs,
        preferred_mode=preferred_mode,
    )
    return (
        width if width is not None else detected_w,
        height if height is not None else detected_h,
        cell_size if cell_size is not None else detected_cs,
        mode if mode is not None else detected_mode,
    )


def decode_frames(
    frames_dir: str | Path,
    output_path: str | Path | None = None,
    *,
    overwrite: bool = True,
    width: int | None = None,
    height: int | None = None,
    cell_size: int | None = None,
    mode: str | None = None,
    progress: ProgressCallback | bool | None = True,
) -> DecodeResult:
    """Decode VisualFS PNG frames into the original file bytes."""
    from visualfs.encoder import _resolve_progress  # local import to avoid cycle

    source_dir = Path(frames_dir)
    if not source_dir.is_dir():
        raise FileNotFoundError(f"frames directory does not exist: {source_dir}")

    frame_paths = sorted(source_dir.glob("*.png"))
    if not frame_paths:
        raise DecodeError(f"no PNG frames found in {source_dir}")

    try:
        width, height, cell_size, mode = _resolve_params(
            frame_paths[0], width, height, cell_size, mode
        )
    except FrameReadError as exc:
        raise DecodeError(str(exc)) from exc

    try:
        first_frame = read_frame(
            frame_paths[0],
            width=width,
            height=height,
            cell_size=cell_size,
            mode=mode,
        )
    except FrameReadError as exc:
        raise DecodeError(str(exc)) from exc

    if first_frame.header.frame_number != 1:
        raise DecodeError(
            f"{frame_paths[0]} declares frame_number={first_frame.header.frame_number}; "
            "expected 1"
        )

    metadata = metadata_from_bytes(first_frame.payload)
    if metadata.cell_size is not None and metadata.cell_size != cell_size:
        raise DecodeError(
            f"metadata cell_size={metadata.cell_size} does not match runtime "
            f"cell_size={cell_size}"
        )
    if metadata.width is not None and metadata.width != width:
        raise DecodeError(
            f"metadata width={metadata.width} does not match runtime width={width}"
        )
    if metadata.height is not None and metadata.height != height:
        raise DecodeError(
            f"metadata height={metadata.height} does not match runtime height={height}"
        )
    if metadata.mode is not None and metadata.mode != mode:
        raise DecodeError(
            f"metadata mode={metadata.mode!r} does not match runtime mode={mode!r}"
        )

    total_frames = first_frame.header.total_frames
    destination = _resolve_output_path(output_path, metadata)
    if destination.exists() and not overwrite:
        raise FileExistsError(f"output file already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)

    report = _resolve_progress(progress, "decode")
    if report is not None:
        report(1, total_frames)

    written = 0
    expected_next = 2

    with destination.open("wb") as output:
        for path in frame_paths[1:]:
            try:
                frame = read_frame(
                    path,
                    width=width,
                    height=height,
                    cell_size=cell_size,
                    mode=mode,
                )
            except FrameReadError as exc:
                raise DecodeError(str(exc)) from exc

            header = frame.header
            if header.total_frames != total_frames:
                raise DecodeError(
                    f"{path} declares total_frames={header.total_frames}; "
                    f"expected {total_frames}"
                )
            if header.frame_number < expected_next:
                raise DecodeError(f"duplicate frame number {header.frame_number}")
            if header.frame_number > expected_next:
                missing = list(range(expected_next, header.frame_number))
                raise DecodeError(f"missing frame numbers: {missing}")
            if header.frame_number > total_frames:
                raise DecodeError(
                    f"frame_number {header.frame_number} exceeds total_frames "
                    f"{total_frames}"
                )

            remaining = metadata.filesize - written
            if remaining <= 0 and frame.payload:
                raise DecodeError("payload contains bytes beyond metadata filesize")
            chunk = frame.payload[:remaining]
            output.write(chunk)
            written += len(chunk)
            if report is not None:
                report(header.frame_number, total_frames)
            expected_next = header.frame_number + 1

    if expected_next - 1 != total_frames:
        missing = list(range(expected_next, total_frames + 1))
        raise DecodeError(f"missing frame numbers: {missing}")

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
        total_frames=total_frames,
    )


