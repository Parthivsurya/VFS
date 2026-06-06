"""PNG frame reader for VisualFS."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from visualfs.frame_generator import (
    BLACK,
    DEFAULT_CELL_SIZE,
    DEFAULT_HEIGHT,
    DEFAULT_MODE,
    DEFAULT_WIDTH,
    GRAY2_LEVELS,
    HEADER_CELL_ROWS,
    MODE_BW1,
    MODE_GRAY2,
    SUPPORTED_MODES,
    WHITE,
    cell_dimensions,
    frame_payload_capacity,
)
from visualfs.checksum import crc32_bytes
from visualfs.header import HEADER_SIZE, FrameHeader, HeaderError, unpack_header


class FrameReadError(ValueError):
    """Raised when a visual frame cannot be decoded safely."""


@dataclass(frozen=True)
class DecodedFrame:
    path: Path
    header: FrameHeader
    payload: bytes


def _sample_cells(image: Image.Image, cell_size: int) -> np.ndarray:
    arr = np.asarray(image, dtype=np.uint8)
    return arr[::cell_size, ::cell_size].reshape(-1)


def _header_cells_to_bytes(cells: np.ndarray, byte_count: int) -> bytes:
    """Header is always binary (1 bpc) regardless of mode."""
    needed_bits = byte_count * 8
    if cells.size < needed_bits:
        raise FrameReadError("not enough cells to decode requested bytes")
    region = cells[:needed_bits]
    is_white = region == WHITE
    is_black = region == BLACK
    if not np.all(is_white | is_black):
        bad = np.where(~(is_white | is_black))[0][0]
        raise FrameReadError(
            f"non-binary pixel value {int(region[bad])!r} at header cell index {int(bad)}"
        )
    bits = is_white.astype(np.uint8)
    return np.packbits(bits).tobytes()[:byte_count]


def _data_cells_to_bytes(cells: np.ndarray, byte_count: int, mode: str) -> bytes:
    if mode == MODE_BW1:
        return _header_cells_to_bytes(cells, byte_count)
    if mode == MODE_GRAY2:
        needed_cells = byte_count * 4
        if cells.size < needed_cells:
            raise FrameReadError("not enough cells to decode requested bytes")
        region = cells[:needed_cells]
        codes = np.full(region.size, 255, dtype=np.int16)
        for code, level in enumerate(GRAY2_LEVELS):
            codes[region == level] = code
        if np.any(codes == 255):
            bad = int(np.where(codes == 255)[0][0])
            raise FrameReadError(
                f"non-quaternary pixel value {int(region[bad])!r} "
                f"at data cell index {bad}"
            )
        codes = codes.astype(np.uint8).reshape(-1, 4)
        packed = (
            (codes[:, 0] << 6)
            | (codes[:, 1] << 4)
            | (codes[:, 2] << 2)
            | codes[:, 3]
        ).astype(np.uint8)
        return packed.tobytes()
    raise FrameReadError(f"unknown mode {mode!r}; expected one of {SUPPORTED_MODES}")


def read_frame(
    path: str | Path,
    *,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    cell_size: int = DEFAULT_CELL_SIZE,
    mode: str = DEFAULT_MODE,
) -> DecodedFrame:
    """Read and validate one PNG visual frame."""
    frame_path = Path(path)
    cell_cols, _ = cell_dimensions(width, height, cell_size)
    capacity = frame_payload_capacity(width, height, cell_size, mode)

    with Image.open(frame_path) as raw_image:
        if raw_image.size != (width, height):
            raise FrameReadError(
                f"{frame_path} has size {raw_image.size}; expected {(width, height)}"
            )
        image = raw_image.convert("L")
        cells = _sample_cells(image, cell_size)

    try:
        header = unpack_header(_header_cells_to_bytes(cells, HEADER_SIZE))
    except HeaderError as exc:
        raise FrameReadError(f"{frame_path} has an invalid header: {exc}") from exc

    if header.payload_size > capacity:
        raise FrameReadError(
            f"{frame_path} payload size {header.payload_size} exceeds "
            f"frame capacity {capacity}"
        )

    data_start = cell_cols * HEADER_CELL_ROWS
    payload_cells = cells[data_start:]
    payload = _data_cells_to_bytes(payload_cells, header.payload_size, mode)

    actual_crc32 = crc32_bytes(payload)
    if actual_crc32 != header.crc32:
        raise FrameReadError(
            f"{frame_path} CRC32 mismatch: header={header.crc32:08x} "
            f"actual={actual_crc32:08x}"
        )

    return DecodedFrame(path=frame_path, header=header, payload=payload)


def detect_frame_parameters(
    path: str | Path,
    *,
    preferred_cell_size: int = DEFAULT_CELL_SIZE,
    preferred_mode: str = DEFAULT_MODE,
) -> tuple[int, int, int, str]:
    """Detect (width, height, cell_size, mode) from a VisualFS PNG."""
    frame_path = Path(path)
    with Image.open(frame_path) as raw_image:
        width, height = raw_image.size
        image = raw_image.convert("L")
        arr = np.asarray(image, dtype=np.uint8)

    cell_size_candidates = _cell_size_candidates(
        width, height, preferred=preferred_cell_size
    )
    if not cell_size_candidates:
        raise FrameReadError(
            f"{frame_path} has no viable cell sizes for size {(width, height)}"
        )
    mode_candidates = _mode_candidates(preferred=preferred_mode)

    last_error: Exception | None = None
    for cell_size in cell_size_candidates:
        for mode in mode_candidates:
            try:
                _verify_frame_one(arr, width, height, cell_size, mode)
            except (FrameReadError, HeaderError, ValueError) as exc:
                last_error = exc
                continue
            return width, height, cell_size, mode

    raise FrameReadError(
        f"{frame_path} could not be decoded with any candidate (cell_size, mode); "
        f"last error: {last_error}"
    )


def _cell_size_candidates(
    width: int, height: int, *, preferred: int
) -> list[int]:
    from math import gcd

    g = gcd(width, height)
    divisors: list[int] = []
    for d in range(1, g + 1):
        if g % d == 0 and width % d == 0 and height % d == 0:
            cell_rows = height // d
            if cell_rows > HEADER_CELL_ROWS:
                divisors.append(d)

    ordered: list[int] = []
    if preferred in divisors:
        ordered.append(preferred)
    for d in divisors:
        if d != preferred:
            ordered.append(d)
    return ordered


def _mode_candidates(*, preferred: str) -> list[str]:
    ordered = [preferred] if preferred in SUPPORTED_MODES else []
    for mode in SUPPORTED_MODES:
        if mode not in ordered:
            ordered.append(mode)
    return ordered


def _verify_frame_one(
    arr: np.ndarray, width: int, height: int, cell_size: int, mode: str
) -> None:
    cell_cols, _ = cell_dimensions(width, height, cell_size)
    capacity = frame_payload_capacity(width, height, cell_size, mode)
    cells = arr[::cell_size, ::cell_size].reshape(-1)

    header = unpack_header(_header_cells_to_bytes(cells, HEADER_SIZE))
    if header.frame_number != 1:
        raise FrameReadError("candidate parameters do not yield frame 1")
    if header.payload_size > capacity:
        raise FrameReadError("candidate parameters yield oversized payload")

    data_start = cell_cols * HEADER_CELL_ROWS
    payload = _data_cells_to_bytes(
        cells[data_start:], header.payload_size, mode
    )
    if crc32_bytes(payload) != header.crc32:
        raise FrameReadError("candidate parameters yield CRC mismatch")
