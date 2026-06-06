"""Binary frame header format."""

from dataclasses import dataclass
import struct

MAGIC = b"VFS1"
HEADER_STRUCT = struct.Struct(">4sIIII")
HEADER_SIZE = HEADER_STRUCT.size


class HeaderError(ValueError):
    """Raised when a frame header is missing or invalid."""


@dataclass(frozen=True)
class FrameHeader:
    frame_number: int
    total_frames: int
    payload_size: int
    crc32: int
    magic: bytes = MAGIC

    def pack(self) -> bytes:
        self.validate()
        return HEADER_STRUCT.pack(
            self.magic,
            self.frame_number,
            self.total_frames,
            self.payload_size,
            self.crc32,
        )

    def validate(self) -> None:
        if self.magic != MAGIC:
            raise HeaderError(f"invalid magic number {self.magic!r}")
        if self.frame_number < 1:
            raise HeaderError("frame_number must be 1 or greater")
        if self.total_frames < 1:
            raise HeaderError("total_frames must be 1 or greater")
        if self.frame_number > self.total_frames:
            raise HeaderError("frame_number cannot exceed total_frames")
        if self.payload_size < 0:
            raise HeaderError("payload_size must be non-negative")
        if not 0 <= self.crc32 <= 0xFFFFFFFF:
            raise HeaderError("crc32 must fit in uint32")


def unpack_header(data: bytes) -> FrameHeader:
    """Decode and validate a fixed-width header."""
    if len(data) != HEADER_SIZE:
        raise HeaderError(f"expected {HEADER_SIZE} header bytes, got {len(data)}")
    magic, frame_number, total_frames, payload_size, crc32 = HEADER_STRUCT.unpack(data)
    header = FrameHeader(
        magic=magic,
        frame_number=frame_number,
        total_frames=total_frames,
        payload_size=payload_size,
        crc32=crc32,
    )
    header.validate()
    return header

