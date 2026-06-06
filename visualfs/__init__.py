"""VisualFS v1.0 package."""

from visualfs.decoder import DecodeResult, decode_frames
from visualfs.encoder import EncodeResult, encode_file

__all__ = [
    "DecodeResult",
    "EncodeResult",
    "decode_frames",
    "encode_file",
]

