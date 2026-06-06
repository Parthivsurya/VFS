"""Video helpers for generated VisualFS PNG frames."""

from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from visualfs.decoder import DecodeResult, decode_frames
from visualfs.encoder import EncodeResult, encode_file
from visualfs.frame_generator import DEFAULT_CELL_SIZE, DEFAULT_HEIGHT, DEFAULT_WIDTH
from visualfs.metadata import FileMetadata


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


def _video_command(
    ffmpeg: str,
    frames_dir: Path,
    output_path: Path,
    *,
    fps: float,
    frame_count: int,
    overwrite: bool,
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
        "veryslow",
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


def export_video(
    frames_dir: str | Path,
    output_path: str | Path,
    *,
    fps: float = 60.0,
    overwrite: bool = False,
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

    numbers = _frame_numbers(source_dir)
    destination.parent.mkdir(parents=True, exist_ok=True)

    command = _video_command(
        _find_ffmpeg(),
        source_dir,
        destination,
        fps=fps,
        frame_count=len(numbers),
        overwrite=overwrite,
    )
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        message = completed.stderr.strip() or completed.stdout.strip()
        raise VideoExportError(f"ffmpeg failed: {message}")

    encoded_frames = _encoded_frame_count(completed.stdout)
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
) -> VideoEncodeResult:
    encoded: EncodeResult = encode_file(
        input_path,
        frames_dir,
        width=width,
        height=height,
        cell_size=cell_size,
        force=overwrite_frames,
    )
    video = export_video(
        frames_dir,
        output_path,
        fps=fps,
        overwrite=overwrite_video,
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
        )


def extract_video_frames(
    video_path: str | Path,
    frames_dir: str | Path,
    *,
    overwrite: bool = False,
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
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        message = completed.stderr.strip() or completed.stdout.strip()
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
    width: int,
    height: int,
    cell_size: int,
) -> VideoDecodeResult:
    decoded: DecodeResult = decode_frames(
        frames_dir,
        output_path,
        overwrite=overwrite_output,
        width=width,
        height=height,
        cell_size=cell_size,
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
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    cell_size: int = DEFAULT_CELL_SIZE,
) -> VideoDecodeResult:
    """Decode a lossless VisualFS video directly into the original file."""
    source = Path(video_path)
    if frames_dir is not None:
        extracted_dir = Path(frames_dir)
        extract_video_frames(source, extracted_dir, overwrite=overwrite_frames)
        return _decode_from_extracted_frames(
            source,
            extracted_dir,
            output_path,
            keep_frames=True,
            overwrite_output=overwrite_output,
            width=width,
            height=height,
            cell_size=cell_size,
        )

    if keep_frames:
        extracted_dir = Path(tempfile.mkdtemp(prefix="visualfs_frames_"))
        extract_video_frames(source, extracted_dir, overwrite=True)
        return _decode_from_extracted_frames(
            source,
            extracted_dir,
            output_path,
            keep_frames=True,
            overwrite_output=overwrite_output,
            width=width,
            height=height,
            cell_size=cell_size,
        )

    with tempfile.TemporaryDirectory(prefix="visualfs_frames_") as temporary:
        extracted_dir = Path(temporary)
        extract_video_frames(source, extracted_dir, overwrite=True)
        return _decode_from_extracted_frames(
            source,
            extracted_dir,
            output_path,
            keep_frames=False,
            overwrite_output=overwrite_output,
            width=width,
            height=height,
            cell_size=cell_size,
        )
