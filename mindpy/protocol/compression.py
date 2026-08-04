"""
Minecraft packet compression using zlib.
"""

import zlib
from typing import Tuple


def compress_packet(data: bytes, threshold: int) -> Tuple[bytes, bool]:
    """
    Compress packet data if it meets the threshold.

    Args:
        data: Uncompressed packet data (packet ID + fields)
        threshold: Minimum byte length to trigger compression (-1 = disabled)

    Returns:
        (compressed_data, was_compressed)
    """
    if threshold < 0 or len(data) < threshold:
        return data, False
    return zlib.compress(data), True


def decompress_packet(data: bytes, data_length: int) -> bytes:
    """
    Decompress packet data.

    Args:
        data: Compressed data
        data_length: Expected uncompressed length (0 = uncompressed)

    Returns:
        Decompressed data
    """
    if data_length == 0:
        return data  # Not compressed
    decompressed = zlib.decompress(data)
    if len(decompressed) != data_length:
        raise ValueError(
            f'Decompressed length mismatch: expected {data_length}, got {len(decompressed)}'
        )
    return decompressed
