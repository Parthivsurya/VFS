from PIL import Image
import pytest

from visualfs.decoder import DecodeError, decode_frames
from visualfs.encoder import encode_file

TEST_WIDTH = 640
TEST_HEIGHT = 160
TEST_CELL_SIZE = 4


def test_crc_mismatch_is_rejected(tmp_path):
    source = tmp_path / "sample.bin"
    source.write_bytes(b"hello visualfs")
    frames = tmp_path / "frames"

    encode_file(
        source,
        frames,
        width=TEST_WIDTH,
        height=TEST_HEIGHT,
        cell_size=TEST_CELL_SIZE,
    )

    frame_path = frames / "frame_000002.png"
    with Image.open(frame_path) as image:
        image = image.convert("L")
        # Flip the first payload bit. Header occupies the first visual cell row.
        for x in range(4):
            for y in range(4, 8):
                image.putpixel((x, y), 255)
        image.save(frame_path)

    with pytest.raises(DecodeError, match="CRC32 mismatch"):
        decode_frames(
            frames,
            tmp_path / "recovered.bin",
            width=TEST_WIDTH,
            height=TEST_HEIGHT,
            cell_size=TEST_CELL_SIZE,
        )
