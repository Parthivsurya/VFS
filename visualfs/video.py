"""Video export helpers for generated VisualFS PNG frames."""

from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import subprocess


class VideoExportError(ValueError):
    """Raised when PNG frames cannot be exported to video."""


@dataclass(frozen=True)
class VideoExportResult:
    frames_dir: Path
    output_path: Path
    frame_count: int
    fps: float

    @property
    def duration_seconds(self) -> float:
        return self.frame_count / self.fps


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
