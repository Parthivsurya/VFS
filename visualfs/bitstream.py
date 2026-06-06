"""Bit-level helpers used by the visual frame codec."""

from collections.abc import Iterable, Iterator


def bytes_to_bits(data: bytes) -> Iterator[int]:
    """Yield bits most-significant-bit first for each byte."""
    for byte in data:
        for shift in range(7, -1, -1):
            yield (byte >> shift) & 1


def bits_to_bytes(bits: Iterable[int], expected_size: int | None = None) -> bytes:
    """Pack a stream of MSB-first bits into bytes."""
    if expected_size is not None and expected_size < 0:
        raise ValueError("expected_size must be non-negative")

    out = bytearray()
    current = 0
    count = 0

    for bit in bits:
        if bit not in (0, 1):
            raise ValueError(f"invalid bit value {bit!r}")
        current = (current << 1) | bit
        count += 1
        if count == 8:
            out.append(current)
            current = 0
            count = 0
            if expected_size is not None and len(out) == expected_size:
                return bytes(out)

    if count:
        current <<= 8 - count
        out.append(current)

    if expected_size is not None:
        if len(out) < expected_size:
            raise ValueError("not enough bits to produce expected byte count")
        return bytes(out[:expected_size])

    return bytes(out)

