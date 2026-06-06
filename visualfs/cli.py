"""Command line interface for VisualFS."""

from argparse import ArgumentParser, Namespace
import sys

from visualfs.checksum import sha256_file
from visualfs.decoder import decode_frames
from visualfs.encoder import encode_file
from visualfs.frame_generator import DEFAULT_CELL_SIZE, DEFAULT_HEIGHT, DEFAULT_WIDTH


def _add_frame_options(parser: ArgumentParser) -> None:
    parser.add_argument("--width", type=int, default=DEFAULT_WIDTH)
    parser.add_argument("--height", type=int, default=DEFAULT_HEIGHT)
    parser.add_argument("--cell-size", type=int, default=DEFAULT_CELL_SIZE)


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
    _add_frame_options(encode)

    decode = subparsers.add_parser("decode", help="decode PNG frames into a file")
    decode.add_argument("frames", help="directory containing VisualFS PNG frames")
    decode.add_argument("output", help="path for recovered file")
    _add_frame_options(decode)

    verify = subparsers.add_parser("verify", help="print or compare a file SHA256 hash")
    verify.add_argument("file", help="file to hash")
    verify.add_argument("--expected", help="expected SHA256 hash to compare")

    return parser


def _run_encode(args: Namespace) -> int:
    result = encode_file(
        args.input,
        args.output_frames,
        width=args.width,
        height=args.height,
        cell_size=args.cell_size,
        force=args.force,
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
    except Exception as exc:
        print(f"visualfs: error: {exc}", file=sys.stderr)
        return 1

    parser.error(f"unknown command {args.command!r}")
    return 2

