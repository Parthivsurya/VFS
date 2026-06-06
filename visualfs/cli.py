"""Command line interface for VisualFS."""

from argparse import ArgumentParser, Namespace
import sys

from visualfs.checksum import sha256_file
from visualfs.decoder import decode_frames
from visualfs.encoder import encode_file
from visualfs.frame_generator import (
    DEFAULT_CELL_SIZE,
    DEFAULT_HEIGHT,
    DEFAULT_MODE,
    DEFAULT_WIDTH,
    SUPPORTED_MODES,
)
from visualfs.video import (
    DEFAULT_PRESET,
    X264_PRESETS,
    decode_video,
    encode_video,
    export_video,
)


def _add_encode_frame_options(parser: ArgumentParser) -> None:
    parser.add_argument("--width", type=int, default=DEFAULT_WIDTH)
    parser.add_argument("--height", type=int, default=DEFAULT_HEIGHT)
    parser.add_argument("--cell-size", type=int, default=DEFAULT_CELL_SIZE)
    parser.add_argument(
        "--mode",
        choices=SUPPORTED_MODES,
        default=DEFAULT_MODE,
        help=(
            f"cell encoding mode (default: {DEFAULT_MODE}). "
            "bw1 = 1 bit per cell (black/white); gray2 = 2 bits per cell "
            "(black/dark/light/white)"
        ),
    )


def _add_decode_frame_options(parser: ArgumentParser) -> None:
    parser.add_argument(
        "--width",
        type=int,
        default=None,
        help="override frame width (auto-detected from frame 1 PNG by default)",
    )
    parser.add_argument(
        "--height",
        type=int,
        default=None,
        help="override frame height (auto-detected from frame 1 PNG by default)",
    )
    parser.add_argument(
        "--cell-size",
        type=int,
        default=None,
        help="override cell size (auto-detected from frame 1 by default)",
    )
    parser.add_argument(
        "--mode",
        choices=SUPPORTED_MODES,
        default=None,
        help="override cell encoding mode (auto-detected from frame 1 by default)",
    )


def _add_quiet_flag(parser: ArgumentParser) -> None:
    parser.add_argument(
        "--quiet", action="store_true", help="suppress progress reporting"
    )


def build_parser() -> ArgumentParser:
    parser = ArgumentParser(
        prog="visualfs",
        description="Encode binary files into lossless PNG frames and decode them back.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    encode = subparsers.add_parser("encode", help="encode a file into PNG frames")
    encode.add_argument("input", help="input file to encode")
    encode.add_argument("output_frames", help="directory for generated PNG frames")
    encode.add_argument(
        "--force",
        action="store_true",
        help="replace existing frame_*.png files in the output directory",
    )
    _add_encode_frame_options(encode)
    _add_quiet_flag(encode)

    decode = subparsers.add_parser("decode", help="decode PNG frames into a file")
    decode.add_argument("frames", help="directory containing VisualFS PNG frames")
    decode.add_argument("output", help="path for recovered file")
    _add_decode_frame_options(decode)
    _add_quiet_flag(decode)

    verify = subparsers.add_parser("verify", help="print or compare a file SHA256 hash")
    verify.add_argument("file", help="file to hash")
    verify.add_argument("--expected", help="expected SHA256 hash to compare")

    video = subparsers.add_parser("video", help="export PNG frames as a video")
    video.add_argument("frames", help="directory containing frame_*.png files")
    video.add_argument("output", help="output video path, usually .mp4")
    video.add_argument("--fps", type=float, default=60.0, help="frames per second")
    video.add_argument(
        "--overwrite",
        action="store_true",
        help="replace the output video if it already exists",
    )
    video.add_argument(
        "--preset",
        choices=X264_PRESETS,
        default=DEFAULT_PRESET,
        help=f"x264 preset (default: {DEFAULT_PRESET})",
    )
    _add_quiet_flag(video)

    encode_video_parser = subparsers.add_parser(
        "encode-video", help="encode any file directly as a VisualFS video"
    )
    encode_video_parser.add_argument("input", help="input file to encode")
    encode_video_parser.add_argument("output", help="output VisualFS video path")
    encode_video_parser.add_argument("--fps", type=float, default=60.0)
    encode_video_parser.add_argument(
        "--frames-dir",
        help="directory for generated PNG frames; defaults to a temporary directory",
    )
    encode_video_parser.add_argument(
        "--keep-frames",
        action="store_true",
        help="keep generated frames when using the temporary frames directory",
    )
    encode_video_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="replace the output video if it already exists",
    )
    encode_video_parser.add_argument(
        "--overwrite-frames",
        action="store_true",
        help="replace existing frame_*.png files in --frames-dir",
    )
    encode_video_parser.add_argument(
        "--preset",
        choices=X264_PRESETS,
        default=DEFAULT_PRESET,
        help=f"x264 preset (default: {DEFAULT_PRESET})",
    )
    _add_encode_frame_options(encode_video_parser)
    _add_quiet_flag(encode_video_parser)

    decode_video_parser = subparsers.add_parser(
        "decode-video", help="decode a VisualFS video into a file"
    )
    decode_video_parser.add_argument("video", help="VisualFS video to decode")
    decode_video_parser.add_argument(
        "output",
        nargs="?",
        help=(
            "path for recovered file, or an existing directory; defaults to the "
            "original filename from metadata"
        ),
    )
    decode_video_parser.add_argument(
        "--frames-dir",
        help="directory for extracted PNG frames; defaults to a temporary directory",
    )
    decode_video_parser.add_argument(
        "--keep-frames",
        action="store_true",
        help="keep extracted frames when using the temporary frames directory",
    )
    decode_video_parser.add_argument(
        "--overwrite-frames",
        action="store_true",
        help="replace existing frame_*.png files in --frames-dir",
    )
    decode_video_parser.add_argument(
        "--overwrite-output",
        action="store_true",
        help="replace the recovered output file if it already exists",
    )
    _add_decode_frame_options(decode_video_parser)
    _add_quiet_flag(decode_video_parser)

    return parser


def _progress_flag(args: Namespace) -> bool:
    return not getattr(args, "quiet", False)


def _run_encode(args: Namespace) -> int:
    result = encode_file(
        args.input,
        args.output_frames,
        width=args.width,
        height=args.height,
        cell_size=args.cell_size,
        mode=args.mode,
        force=args.force,
        progress=_progress_flag(args),
    )
    print(f"encoded: {result.input_path}")
    print(f"frames: {result.total_frames}")
    print(f"payload_capacity: {result.payload_capacity} bytes/frame")
    print(f"output: {result.output_dir}")
    print(f"sha256: {result.metadata.sha256}")
    return 0


def _run_decode(args: Namespace) -> int:
    result = decode_frames(
        args.frames,
        args.output,
        width=args.width,
        height=args.height,
        cell_size=args.cell_size,
        mode=args.mode,
        progress=_progress_flag(args),
    )
    print(f"decoded: {result.output_path}")
    print(f"frames: {result.total_frames}")
    print(f"bytes: {result.metadata.filesize}")
    print(f"sha256: {result.sha256}")
    print("integrity: ok")
    return 0


def _run_verify(args: Namespace) -> int:
    digest = sha256_file(args.file)
    print(digest)
    if args.expected is None:
        return 0
    if digest.lower() == args.expected.lower():
        print("verified: ok")
        return 0
    print("verified: failed", file=sys.stderr)
    return 1


def _run_video(args: Namespace) -> int:
    result = export_video(
        args.frames,
        args.output,
        fps=args.fps,
        overwrite=args.overwrite,
        preset=args.preset,
        progress=_progress_flag(args),
    )
    print(f"video: {result.output_path}")
    print(f"frames: {result.frame_count}")
    print(f"fps: {result.fps:g}")
    print(f"duration: {result.duration_seconds:.2f}s")
    return 0


def _run_encode_video(args: Namespace) -> int:
    result = encode_video(
        args.input,
        args.output,
        fps=args.fps,
        frames_dir=args.frames_dir,
        keep_frames=args.keep_frames,
        overwrite_video=args.overwrite,
        overwrite_frames=args.overwrite_frames,
        width=args.width,
        height=args.height,
        cell_size=args.cell_size,
        mode=args.mode,
        preset=args.preset,
        progress=_progress_flag(args),
    )
    print(f"encoded: {result.input_path}")
    print(f"video: {result.output_path}")
    print(f"frames: {result.frame_count}")
    print(f"fps: {result.fps:g}")
    print(f"duration: {result.duration_seconds:.2f}s")
    print(f"sha256: {result.metadata.sha256}")
    if result.frames_dir is not None:
        print(f"frames_dir: {result.frames_dir}")
    return 0


def _run_decode_video(args: Namespace) -> int:
    result = decode_video(
        args.video,
        args.output,
        frames_dir=args.frames_dir,
        keep_frames=args.keep_frames,
        overwrite_frames=args.overwrite_frames,
        overwrite_output=args.overwrite_output or args.output is not None,
        width=args.width,
        height=args.height,
        cell_size=args.cell_size,
        mode=args.mode,
        progress=_progress_flag(args),
    )
    print(f"decoded: {result.output_path}")
    print(f"video: {result.video_path}")
    print(f"frames: {result.total_frames}")
    print(f"bytes: {result.metadata.filesize}")
    print(f"sha256: {result.sha256}")
    if result.frames_dir is not None:
        print(f"extracted_frames: {result.frames_dir}")
    print("integrity: ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "encode":
            return _run_encode(args)
        if args.command == "decode":
            return _run_decode(args)
        if args.command == "verify":
            return _run_verify(args)
        if args.command == "video":
            return _run_video(args)
        if args.command == "encode-video":
            return _run_encode_video(args)
        if args.command == "decode-video":
            return _run_decode_video(args)
    except Exception as exc:
        print(f"visualfs: error: {exc}", file=sys.stderr)
        return 1

    parser.error(f"unknown command {args.command!r}")
    return 2
