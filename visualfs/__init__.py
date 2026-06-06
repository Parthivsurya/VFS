"""VisualFS v1.0 package."""

from visualfs.decoder import DecodeResult, decode_frames
from visualfs.encoder import EncodeResult, encode_file
from visualfs.video import (
    VideoDecodeResult,
    VideoEncodeResult,
    VideoExportResult,
    decode_video,
    encode_video,
    export_video,
)

__all__ = [
    "DecodeResult",
    "EncodeResult",
    "VideoDecodeResult",
    "VideoEncodeResult",
    "VideoExportResult",
    "decode_video",
    "decode_frames",
    "encode_video",
    "encode_file",
    "export_video",
]
