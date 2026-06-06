from pathlib import Path

import pytest

from visualfs.metadata import FileMetadata
from visualfs.video import (
    VideoEncodeResult,
    VideoExportError,
    _encoded_frame_count,
    _extract_command,
    _frame_numbers,
    _video_command,
)


def test_frame_numbers_require_contiguous_sequence(tmp_path):
    (tmp_path / "frame_000001.png").write_bytes(b"")
    (tmp_path / "frame_000003.png").write_bytes(b"")

    with pytest.raises(VideoExportError, match="missing frame numbers"):
        _frame_numbers(tmp_path)


def test_video_command_uses_lossless_60fps_settings(tmp_path):
    command = _video_command(
        "ffmpeg",
        tmp_path,
        Path("out.mp4"),
        fps=60.0,
        frame_count=541,
        overwrite=True,
    )

    assert "-framerate" in command
    assert "60" in command
    assert "-crf" in command
    assert "0" in command
    assert "-frames:v" in command
    assert "541" in command
    assert "libx264" in command


def test_encoded_frame_count_reads_final_progress_value():
    assert _encoded_frame_count("frame=1\nframe=541\nprogress=end\n") == 541


def test_extract_command_writes_numbered_png_frames(tmp_path):
    command = _extract_command(
        "ffmpeg",
        Path("visualfs.mp4"),
        tmp_path,
        overwrite=True,
    )

    assert "-map" in command
    assert "0:v:0" in command
    assert "-start_number" in command
    assert str(tmp_path / "frame_%06d.png") in command


def test_video_encode_result_reports_duration(tmp_path):
    result = VideoEncodeResult(
        input_path=Path("in.bin"),
        output_path=Path("out.mp4"),
        metadata=FileMetadata(
            filename="in.bin",
            original_extension=".bin",
            filesize=0,
            sha256="0" * 64,
        ),
        frame_count=120,
        fps=60,
    )

    assert result.duration_seconds == 2
