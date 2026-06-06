"""PNG frame generation for VisualFS."""

from pathlib import Path
from PIL import Image

from visualfs.bitstream import bytes_to_bits
from visualfs.checksum import crc32_bytes
from visualfs.header import FrameHeader

DEFAULT_WIDTH = 1920
DEFAULT_HEIGHT = 1080
DEFAULT_CELL_SIZE = 4
HEADER_CELL_ROWS = 1
BLACK = 0
WHITE = 255


def cell_dimensions(width: int, height: int, cell_size: int) -> tuple[int, int]:
    if width <= 0 or height <= 0 or cell_size <= 0:
        raise ValueError("width, height, and cell_size must be positive")
    if width % cell_size != 0 or height % cell_size != 0:
        raise ValueError("width and height must be divisible by cell_size")
    cell_cols = width // cell_size
    cell_rows = height // cell_size
    if cell_rows <= HEADER_CELL_ROWS:
        raise ValueError("frame is too short to contain a data region")
    return cell_cols, cell_rows


def frame_payload_capacity(width: int, height: int, cell_size: int) -> int:
    cell_cols, cell_rows = cell_dimensions(width, height, cell_size)
    payload_bits = cell_cols * (cell_rows - HEADER_CELL_ROWS)
    return payload_bits // 8


def create_frame_image(
    payload: bytes,
    header: FrameHeader,
    *,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    cell_size: int = DEFAULT_CELL_SIZE,
) -> Image.Image:
    """Create a lossless visual frame for one payload chunk."""
    capacity = frame_payload_capacity(width, height, cell_size)
    if len(payload) > capacity:
        raise ValueError(
            f"payload has {len(payload)} bytes but frame capacity is {capacity} bytes"
        )
    if header.payload_size != len(payload):
        raise ValueError("header payload_size does not match payload length")

    cell_cols, cell_rows = cell_dimensions(width, height, cell_size)
    cell_pixels = bytearray(BLACK for _ in range(cell_cols * cell_rows))

    header_bits = list(bytes_to_bits(header.pack()))
    header_capacity = cell_cols * HEADER_CELL_ROWS
    if len(header_bits) > header_capacity:
        raise ValueError("header does not fit in the configured header region")

    for index, bit in enumerate(header_bits):
        cell_pixels[index] = WHITE if bit else BLACK

    data_start = cell_cols * HEADER_CELL_ROWS
    for index, bit in enumerate(bytes_to_bits(payload)):
        cell_pixels[data_start + index] = WHITE if bit else BLACK

    small = Image.frombytes("L", (cell_cols, cell_rows), bytes(cell_pixels))
    return small.resize((width, height), Image.Resampling.NEAREST)


def save_frame(
    payload: bytes,
    *,
    frame_number: int,
    total_frames: int,
    output_path: str | Path,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    cell_size: int = DEFAULT_CELL_SIZE,
) -> FrameHeader:
    """Create and save a frame, returning the header that was encoded."""
    header = FrameHeader(
        frame_number=frame_number,
        total_frames=total_frames,
        payload_size=len(payload),
        crc32=crc32_bytes(payload),
    )
    image = create_frame_image(
        payload,
        header,
        width=width,
        height=height,
        cell_size=cell_size,
    )
    image.save(Path(output_path), format="PNG")
    return header

