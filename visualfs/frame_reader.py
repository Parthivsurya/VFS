"""PNG frame reader for VisualFS."""

from dataclasses import dataclass
from pathlib import Path
from PIL import Image

from visualfs.bitstream import bits_to_bytes
from visualfs.checksum import crc32_bytes
from visualfs.frame_generator import (
    BLACK,
    DEFAULT_CELL_SIZE,
    DEFAULT_HEIGHT,
    DEFAULT_WIDTH,
    HEADER_CELL_ROWS,
    WHITE,
    cell_dimensions,
    frame_payload_capacity,
)
from visualfs.header import HEADER_SIZE, FrameHeader, HeaderError, unpack_header


class FrameReadError(ValueError):
    """Raised when a visual frame cannot be decoded safely."""


@dataclass(frozen=True)
class DecodedFrame:
    path: Path
    header: FrameHeader
    payload: bytes


def _sample_bit(image: Image.Image, x_cell: int, y_cell: int, cell_size: int) -> int:
    value = image.getpixel((x_cell * cell_size, y_cell * cell_size))
    if value == BLACK:
        return 0
    if value == WHITE:
        return 1
    raise FrameReadError(
        f"non-binary pixel value {value!r} at cell ({x_cell}, {y_cell})"
    )


def _read_bits(
    image: Image.Image,
    *,
    start_cell: int,
    bit_count: int,
    cell_cols: int,
    cell_size: int,
) -> list[int]:
    bits: list[int] = []
    for offset in range(bit_count):
        cell_index = start_cell + offset
        y_cell, x_cell = divmod(cell_index, cell_cols)
        bits.append(_sample_bit(image, x_cell, y_cell, cell_size))
    return bits


def read_frame(
    path: str | Path,
    *,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    cell_size: int = DEFAULT_CELL_SIZE,
) -> DecodedFrame:
    """Read and validate one PNG visual frame."""
    frame_path = Path(path)
    cell_cols, _ = cell_dimensions(width, height, cell_size)
    capacity = frame_payload_capacity(width, height, cell_size)

    with Image.open(frame_path) as raw_image:
        if raw_image.size != (width, height):
            raise FrameReadError(
                f"{frame_path} has size {raw_image.size}; expected {(width, height)}"
            )
        image = raw_image.convert("L")
        header_bits = _read_bits(
            image,
            start_cell=0,
            bit_count=HEADER_SIZE * 8,
            cell_cols=cell_cols,
            cell_size=cell_size,
        )
        try:
            header = unpack_header(bits_to_bytes(header_bits, HEADER_SIZE))
        except HeaderError as exc:
            raise FrameReadError(f"{frame_path} has an invalid header: {exc}") from exc

        if header.payload_size > capacity:
            raise FrameReadError(
                f"{frame_path} payload size {header.payload_size} exceeds "
                f"frame capacity {capacity}"
            )

        payload_bits = _read_bits(
            image,
            start_cell=cell_cols * HEADER_CELL_ROWS,
            bit_count=header.payload_size * 8,
            cell_cols=cell_cols,
            cell_size=cell_size,
        )
        payload = bits_to_bytes(payload_bits, header.payload_size)

    actual_crc32 = crc32_bytes(payload)
    if actual_crc32 != header.crc32:
        raise FrameReadError(
            f"{frame_path} CRC32 mismatch: header={header.crc32:08x} "
            f"actual={actual_crc32:08x}"
        )

    return DecodedFrame(path=frame_path, header=header, payload=payload)

