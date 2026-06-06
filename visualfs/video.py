"""Video helpers for generated VisualFS PNG frames."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from visualfs.decoder import DecodeResult, decode_frames
from visualfs.encoder import EncodeResult, encode_file
from visualfs.frame_generator import (
    DEFAULT_CELL_SIZE,
    DEFAULT_HEIGHT,
    DEFAULT_MODE,
    DEFAULT_WIDTH,
)
from visualfs.metadata import FileMetadata


X264_PRESETS = (
    "ultrafast",
    "superfast",
    "veryfast",
    "faster",
    "fast",
    "medium",
    "slow",
    "slower",
    "veryslow",
    "placebo",
)
DEFAULT_PRESET = "medium"


ProgressCallback = Callable[[int, int | None], None]


class VideoExportError(ValueError):
    """Raised when PNG frames cannot be exported to video."""


class VideoDecodeError(ValueError):
    """Raised when a VisualFS video cannot be decoded."""


@dataclass(frozen=True)
class VideoExportResult:
    frames_dir: Path
    output_path: Path
    frame_count: int
    fps: float

    @property
    def duration_seconds(self) -> float:
        return self.frame_count / self.fps


@dataclass(frozen=True)
class VideoFrameExtractionResult:
    video_path: Path
    frames_dir: Path
    frame_count: int


@dataclass(frozen=True)
class VideoEncodeResult:
    input_path: Path
    output_path: Path
    metadata: FileMetadata
    frame_count: int
    fps: float
    frames_dir: Path | None = None

    @property
    def duration_seconds(self) -> float:
        return self.frame_count / self.fps


@dataclass(frozen=True)
class VideoDecodeResult:
    video_path: Path
    output_path: Path
    metadata: FileMetadata
    sha256: str
    total_frames: int
    frames_dir: Path | None = None


def _find_ffmpeg() -> str:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        return ffmpeg

    try:
        import imageio_ffmpeg
    except ImportError as exc:
        raise VideoExportError(
            "ffmpeg was not found. Install ffmpeg or run "
            'python3 -m pip install -e ".[video]".'
        ) from exc

    return imageio_ffmpeg.get_ffmpeg_exe()


def _frame_numbers(frames_dir: Path) -> list[int]:
    pattern = re.compile(r"^frame_(\d{6})\.png$")
    numbers: list[int] = []
    for path in frames_dir.glob("frame_*.png"):
        match = pattern.match(path.name)
        if match:
            numbers.append(int(match.group(1)))

    if not numbers:
        raise VideoExportError(f"no frame_*.png files found in {frames_dir}")

    numbers.sort()
    expected = list(range(1, numbers[-1] + 1))
    if numbers != expected:
        missing = sorted(set(expected).difference(numbers))
        raise VideoExportError(f"missing frame numbers: {missing}")

    return numbers


def _validate_preset(preset: str) -> str:
    if preset not in X264_PRESETS:
        raise VideoExportError(
            f"unknown x264 preset {preset!r}; expected one of {X264_PRESETS}"
        )
    return preset


def _video_command(
    ffmpeg: str,
    frames_dir: Path,
    output_path: Path,
    *,
    fps: float,
    frame_count: int,
    overwrite: bool,
    preset: str = DEFAULT_PRESET,
) -> list[str]:
    return [
        ffmpeg,
        "-y" if overwrite else "-n",
        "-nostats",
        "-progress",
        "pipe:1",
        "-framerate",
        f"{fps:g}",
        "-start_number",
        "1",
        "-i",
        str(frames_dir / "frame_%06d.png"),
        "-frames:v",
        str(frame_count),
        "-c:v",
        "libx264",
        "-preset",
        preset,
        "-crf",
        "0",
        "-pix_fmt",
        "yuv444p",
        "-r",
        f"{fps:g}",
        "-movflags",
        "+faststart",
        str(output_path),
    ]


def _encoded_frame_count(progress_output: str) -> int | None:
    frame_count: int | None = None
    for line in progress_output.splitlines():
        key, _, value = line.partition("=")
        if key == "frame":
            try:
                frame_count = int(value)
            except ValueError:
                continue
    return frame_count


def _extract_command(
    ffmpeg: str,
    video_path: Path,
    frames_dir: Path,
    *,
    overwrite: bool,
) -> list[str]:
    return [
        ffmpeg,
        "-y" if overwrite else "-n",
        "-nostats",
        "-progress",
        "pipe:1",
        "-i",
        str(video_path),
        "-map",
        "0:v:0",
        "-vsync",
        "0",
        "-start_number",
        "1",
        str(frames_dir / "frame_%06d.png"),
    ]


def _resolve_ffmpeg_progress(
    progress: ProgressCallback | bool | None, stage: str
) -> ProgressCallback | None:
    if progress is None or progress is False:
        return None
    if progress is True:
        return _stderr_ffmpeg_progress(stage)
    return progress


def _stderr_ffmpeg_progress(stage: str) -> ProgressCallback:
    is_tty = sys.stderr.isatty()

    def report(current: int, total: int | None) -> None:
        suffix = f"/{total}" if total else ""
        if is_tty:
            sys.stderr.write(f"\r{stage}: frame {current}{suffix}")
        else:
            sys.stderr.write(f"{stage}: frame {current}{suffix}\n")
        sys.stderr.flush()

    return report


def _run_ffmpeg_streaming(
    command: list[str],
    *,
    total: int | None,
    progress: ProgressCallback | bool | None,
    stage: str,
) -> tuple[int, str, str]:
    """Run ffmpeg with streamed -progress output and return (rc, stdout, stderr)."""
    report = _resolve_ffmpeg_progress(progress, stage)
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    assert process.stdout is not None
    assert process.stderr is not None

    stdout_chunks: list[str] = []
    last_frame: int | None = None
    for line in process.stdout:
        stdout_chunks.append(line)
        key, _, value = line.partition("=")
        if key == "frame":
            try:
                last_frame = int(value)
            except ValueError:
                continue
            if report is not None:
                report(last_frame, total)

    stderr_text = process.stderr.read()
    rc = process.wait()
    if report is not None and sys.stderr.isatty():
        sys.stderr.write("\n")
        sys.stderr.flush()
    return rc, "".join(stdout_chunks), stderr_text


def export_video(
    frames_dir: str | Path,
    output_path: str | Path,
    *,
    fps: float = 60.0,
    overwrite: bool = False,
    preset: str = DEFAULT_PRESET,
    progress: ProgressCallback | bool | None = True,
) -> VideoExportResult:
    """Export a contiguous frame_000001.png sequence as lossless H.264 video."""
    source_dir = Path(frames_dir)
    destination = Path(output_path)
    if fps <= 0:
        raise VideoExportError("fps must be greater than zero")
    if not source_dir.is_dir():
        raise FileNotFoundError(f"frames directory does not exist: {source_dir}")
    if destination.exists() and not overwrite:
        raise FileExistsError(f"output video already exists: {destination}")

    _validate_preset(preset)
    numbers = _frame_numbers(source_dir)
    destination.parent.mkdir(parents=True, exist_ok=True)

    command = _video_command(
        _find_ffmpeg(),
        source_dir,
        destination,
        fps=fps,
        frame_count=len(numbers),
        overwrite=overwrite,
        preset=preset,
    )
    rc, stdout_text, stderr_text = _run_ffmpeg_streaming(
        command,
        total=len(numbers),
        progress=progress,
        stage="ffmpeg encode",
    )
    if rc != 0:
        message = stderr_text.strip() or stdout_text.strip()
        raise VideoExportError(f"ffmpeg failed: {message}")

    encoded_frames = _encoded_frame_count(stdout_text)
    if encoded_frames is not None and encoded_frames != len(numbers):
        destination.unlink(missing_ok=True)
        raise VideoExportError(
            f"ffmpeg encoded {encoded_frames} frames but {len(numbers)} were expected"
        )

    return VideoExportResult(
        frames_dir=source_dir,
        output_path=destination,
        frame_count=len(numbers),
        fps=fps,
    )


def _encode_video_with_frames(
    input_path: str | Path,
    output_path: str | Path,
    frames_dir: Path,
    *,
    fps: float,
    keep_frames: bool,
    overwrite_video: bool,
    overwrite_frames: bool,
    width: int,
    height: int,
    cell_size: int,
    mode: str,
    preset: str,
    progress: ProgressCallback | bool | None,
) -> VideoEncodeResult:
    encoded: EncodeResult = encode_file(
        input_path,
        frames_dir,
        width=width,
        height=height,
        cell_size=cell_size,
        mode=mode,
        force=overwrite_frames,
        progress=progress,
    )
    video = export_video(
        frames_dir,
        output_path,
        fps=fps,
        overwrite=overwrite_video,
        preset=preset,
        progress=progress,
    )
    return VideoEncodeResult(
        input_path=encoded.input_path,
        output_path=video.output_path,
        metadata=encoded.metadata,
        frame_count=encoded.total_frames,
        fps=fps,
        frames_dir=frames_dir if keep_frames else None,
    )


def encode_video(
    input_path: str | Path,
    output_path: str | Path,
    *,
    fps: float = 60.0,
    frames_dir: str | Path | None = None,
    keep_frames: bool = False,
    overwrite_video: bool = False,
    overwrite_frames: bool = False,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    cell_size: int = DEFAULT_CELL_SIZE,
    mode: str = DEFAULT_MODE,
    preset: str = DEFAULT_PRESET,
    progress: ProgressCallback | bool | None = True,
) -> VideoEncodeResult:
    """Encode any input file directly into a lossless VisualFS video."""
    destination = Path(output_path)
    if destination.exists() and not overwrite_video:
        raise FileExistsError(f"output video already exists: {destination}")

    if frames_dir is not None:
        frame_path = Path(frames_dir)
        return _encode_video_with_frames(
            input_path,
            destination,
            frame_path,
            fps=fps,
            keep_frames=True,
            overwrite_video=overwrite_video,
            overwrite_frames=overwrite_frames,
            width=width,
            height=height,
            cell_size=cell_size,
            mode=mode,
            preset=preset,
            progress=progress,
        )

    if keep_frames:
        frame_path = Path(tempfile.mkdtemp(prefix="visualfs_frames_"))
        return _encode_video_with_frames(
            input_path,
            destination,
            frame_path,
            fps=fps,
            keep_frames=True,
            overwrite_video=overwrite_video,
            overwrite_frames=True,
            width=width,
            height=height,
            cell_size=cell_size,
            mode=mode,
            preset=preset,
            progress=progress,
        )

    with tempfile.TemporaryDirectory(prefix="visualfs_frames_") as temporary:
        frame_path = Path(temporary)
        return _encode_video_with_frames(
            input_path,
            destination,
            frame_path,
            fps=fps,
            keep_frames=False,
            overwrite_video=overwrite_video,
            overwrite_frames=True,
            width=width,
            height=height,
            cell_size=cell_size,
            mode=mode,
            preset=preset,
            progress=progress,
        )


def extract_video_frames(
    video_path: str | Path,
    frames_dir: str | Path,
    *,
    overwrite: bool = False,
    progress: ProgressCallback | bool | None = True,
) -> VideoFrameExtractionResult:
    """Extract a VisualFS video back into frame_000001.png-style PNG frames."""
    source = Path(video_path)
    destination = Path(frames_dir)
    if not source.is_file():
        raise FileNotFoundError(f"video file does not exist: {source}")

    destination.mkdir(parents=True, exist_ok=True)
    existing_frames = sorted(destination.glob("frame_*.png"))
    if existing_frames:
        if not overwrite:
            raise FileExistsError(
                f"{destination} already contains extracted frames; "
                "use overwrite=True to replace"
            )
        for frame in existing_frames:
            frame.unlink()

    command = _extract_command(
        _find_ffmpeg(),
        source,
        destination,
        overwrite=overwrite,
    )
    rc, stdout_text, stderr_text = _run_ffmpeg_streaming(
        command,
        total=None,
        progress=progress,
        stage="ffmpeg extract",
    )
    if rc != 0:
        message = stderr_text.strip() or stdout_text.strip()
        raise VideoDecodeError(f"ffmpeg failed: {message}")

    try:
        numbers = _frame_numbers(destination)
    except VideoExportError as exc:
        raise VideoDecodeError(str(exc)) from exc

    return VideoFrameExtractionResult(
        video_path=source,
        frames_dir=destination,
        frame_count=len(numbers),
    )


def _decode_from_extracted_frames(
    video_path: Path,
    frames_dir: Path,
    output_path: str | Path | None,
    *,
    keep_frames: bool,
    overwrite_output: bool,
    width: int | None,
    height: int | None,
    cell_size: int | None,
    mode: str | None,
    progress: ProgressCallback | bool | None,
) -> VideoDecodeResult:
    decoded: DecodeResult = decode_frames(
        frames_dir,
        output_path,
        overwrite=overwrite_output,
        width=width,
        height=height,
        cell_size=cell_size,
        mode=mode,
        progress=progress,
    )
    return VideoDecodeResult(
        video_path=video_path,
        output_path=decoded.output_path,
        metadata=decoded.metadata,
        sha256=decoded.sha256,
        total_frames=decoded.total_frames,
        frames_dir=frames_dir if keep_frames else None,
    )


def decode_video(
    video_path: str | Path,
    output_path: str | Path | None = None,
    *,
    frames_dir: str | Path | None = None,
    keep_frames: bool = False,
    overwrite_frames: bool = False,
    overwrite_output: bool = False,
    width: int | None = None,
    height: int | None = None,
    cell_size: int | None = None,
    mode: str | None = None,
    progress: ProgressCallback | bool | None = True,
) -> VideoDecodeResult:
    """Decode a lossless VisualFS video directly into the original file."""
    source = Path(video_path)
    if frames_dir is not None:
        extracted_dir = Path(frames_dir)
        extract_video_frames(
            source, extracted_dir, overwrite=overwrite_frames, progress=progress
        )
        return _decode_from_extracted_frames(
            source,
            extracted_dir,
            output_path,
            keep_frames=True,
            overwrite_output=overwrite_output,
            width=width,
            height=height,
            cell_size=cell_size,
            mode=mode,
            progress=progress,
        )

    if keep_frames:
        extracted_dir = Path(tempfile.mkdtemp(prefix="visualfs_frames_"))
        extract_video_frames(
            source, extracted_dir, overwrite=True, progress=progress
        )
        return _decode_from_extracted_frames(
            source,
            extracted_dir,
            output_path,
            keep_frames=True,
            overwrite_output=overwrite_output,
            width=width,
            height=height,
            cell_size=cell_size,
            mode=mode,
            progress=progress,
        )

    with tempfile.TemporaryDirectory(prefix="visualfs_frames_") as temporary:
        extracted_dir = Path(temporary)
        extract_video_frames(
            source, extracted_dir, overwrite=True, progress=progress
        )
        return _decode_from_extracted_frames(
            source,
            extracted_dir,
            output_path,
            keep_frames=False,
            overwrite_output=overwrite_output,
            width=width,
            height=height,
            cell_size=cell_size,
            mode=mode,
            progress=progress,
        )
