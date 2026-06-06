import hashlib
from pathlib import Path

import pytest

from visualfs.decoder import DecodeError, decode_frames
from visualfs.encoder import encode_file
from visualfs.frame_generator import frame_payload_capacity

TEST_WIDTH = 640
TEST_HEIGHT = 160
TEST_CELL_SIZE = 4


def test_round_trip_binary_file(tmp_path):
    source = tmp_path / "sample.bin"
    source.write_bytes(bytes(range(256)) * 17 + b"tail")
    frames = tmp_path / "frames"
    recovered = tmp_path / "recovered.bin"

    encoded = encode_file(
        source,
        frames,
        width=TEST_WIDTH,
        height=TEST_HEIGHT,
        cell_size=TEST_CELL_SIZE,
    )
    decoded = decode_frames(
        frames,
        recovered,
        width=TEST_WIDTH,
        height=TEST_HEIGHT,
        cell_size=TEST_CELL_SIZE,
    )

    assert encoded.total_frames > 1
    assert recovered.read_bytes() == source.read_bytes()
    assert decoded.sha256 == hashlib.sha256(source.read_bytes()).hexdigest()


def test_empty_file_round_trip_uses_metadata_frame_only(tmp_path):
    source = tmp_path / "empty.txt"
    source.write_bytes(b"")
    frames = tmp_path / "frames"
    recovered = tmp_path / "recovered.txt"

    result = encode_file(
        source,
        frames,
        width=TEST_WIDTH,
        height=TEST_HEIGHT,
        cell_size=TEST_CELL_SIZE,
    )
    decode_frames(
        frames,
        recovered,
        width=TEST_WIDTH,
        height=TEST_HEIGHT,
        cell_size=TEST_CELL_SIZE,
    )

    assert result.total_frames == 1
    assert recovered.read_bytes() == b""


def test_decode_can_restore_metadata_filename_to_directory(tmp_path):
    source = tmp_path / "original.name"
    source.write_bytes(b"payload")
    frames = tmp_path / "frames"
    recovered_dir = tmp_path / "recovered"
    recovered_dir.mkdir()

    encode_file(
        source,
        frames,
        width=TEST_WIDTH,
        height=TEST_HEIGHT,
        cell_size=TEST_CELL_SIZE,
    )
    result = decode_frames(
        frames,
        recovered_dir,
        width=TEST_WIDTH,
        height=TEST_HEIGHT,
        cell_size=TEST_CELL_SIZE,
    )

    assert result.output_path == recovered_dir / "original.name"
    assert result.output_path.read_bytes() == b"payload"


def test_decode_can_restore_metadata_filename_by_default(tmp_path, monkeypatch):
    source = tmp_path / "source" / "original.bin"
    source.parent.mkdir()
    source.write_bytes(b"default output")
    frames = tmp_path / "frames"
    workdir = tmp_path / "restore_here"
    workdir.mkdir()

    encode_file(
        source,
        frames,
        width=TEST_WIDTH,
        height=TEST_HEIGHT,
        cell_size=TEST_CELL_SIZE,
    )
    monkeypatch.chdir(workdir)
    result = decode_frames(
        frames,
        width=TEST_WIDTH,
        height=TEST_HEIGHT,
        cell_size=TEST_CELL_SIZE,
    )

    assert result.output_path == Path("original.bin")
    assert (workdir / "original.bin").read_bytes() == b"default output"


def test_force_replaces_existing_frames(tmp_path):
    source = tmp_path / "sample.bin"
    source.write_bytes(b"abc")
    frames = tmp_path / "frames"

    encode_file(
        source,
        frames,
        width=TEST_WIDTH,
        height=TEST_HEIGHT,
        cell_size=TEST_CELL_SIZE,
    )
    with pytest.raises(FileExistsError):
        encode_file(
            source,
            frames,
            width=TEST_WIDTH,
            height=TEST_HEIGHT,
            cell_size=TEST_CELL_SIZE,
        )

    source.write_bytes(b"xyz")
    encode_file(
        source,
        frames,
        width=TEST_WIDTH,
        height=TEST_HEIGHT,
        cell_size=TEST_CELL_SIZE,
        force=True,
    )
    recovered = tmp_path / "recovered.bin"
    decode_frames(
        frames,
        recovered,
        width=TEST_WIDTH,
        height=TEST_HEIGHT,
        cell_size=TEST_CELL_SIZE,
    )

    assert recovered.read_bytes() == b"xyz"


def test_missing_frame_is_rejected(tmp_path):
    capacity = frame_payload_capacity(TEST_WIDTH, TEST_HEIGHT, TEST_CELL_SIZE)
    source = tmp_path / "sample.bin"
    source.write_bytes(b"a" * (capacity + 1))
    frames = tmp_path / "frames"

    encode_file(
        source,
        frames,
        width=TEST_WIDTH,
        height=TEST_HEIGHT,
        cell_size=TEST_CELL_SIZE,
    )
    (frames / "frame_000002.png").unlink()

    with pytest.raises(DecodeError, match="missing frame numbers"):
        decode_frames(
            frames,
            tmp_path / "recovered.bin",
            width=TEST_WIDTH,
            height=TEST_HEIGHT,
            cell_size=TEST_CELL_SIZE,
        )
