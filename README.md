# VisualFS v1.0

VisualFS encodes arbitrary binary files into lossless PNG image frames and decodes those frames back into the original bytes. Frame 1 stores metadata, subsequent frames store file payload chunks, and every frame includes a visual binary header with CRC32 validation.

## Install

```sh
python3 -m pip install -e .
```

## Usage

Encode a file:

```sh
visualfs encode input.pdf output_frames/
```

Decode frames:

```sh
visualfs decode output_frames/ recovered.pdf
```

Print or compare a SHA256 hash:

```sh
visualfs verify recovered.pdf
visualfs verify recovered.pdf --expected abc123...
```

Export generated frames as a 60 FPS video:

```sh
visualfs video output_frames/ visualfs_60fps.mp4
```

Decode directly from a VisualFS video:

```sh
visualfs decode-video visualfs_60fps.mp4 recovered.pdf
```

The video command uses `ffmpeg` from your PATH, or the optional `imageio-ffmpeg`
package:

```sh
python3 -m pip install -e ".[video]"
```

The default frame settings match the v1 specification:

- Resolution: `1920x1080`
- Cell size: `4x4` pixels
- Format: PNG
- Black cell: bit `0`
- White cell: bit `1`

The fixed frame header is 20 bytes:

```text
magic(4) frame_number(u32) total_frames(u32) payload_size(u32) crc32(u32)
```

Frame numbers are 1-based. Frame `1` is always the metadata frame.
