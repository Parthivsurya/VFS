from visualfs.bitstream import bits_to_bytes, bytes_to_bits


def test_bits_round_trip():
    data = b"\x00A\xff"
    assert bits_to_bytes(bytes_to_bits(data), expected_size=len(data)) == data


def test_bits_to_bytes_pads_partial_byte():
    assert bits_to_bytes([1, 0, 1]) == b"\xa0"

