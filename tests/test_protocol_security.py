"""
Tests for compression and encryption helpers at protocol boundaries.
"""

import pytest

from mindpy.protocol.compression import compress_packet, decompress_packet
from mindpy.protocol.encryption import AesCfb8, generate_verification_hash


def test_compress_packet_respects_disabled_and_threshold_modes() -> None:
    payload = b"packet-body" * 10

    assert compress_packet(payload, threshold=-1) == (payload, False)
    assert compress_packet(b"tiny", threshold=100) == (b"tiny", False)

    compressed, was_compressed = compress_packet(payload, threshold=1)
    assert was_compressed is True
    assert compressed != payload
    assert decompress_packet(compressed, len(payload)) == payload


def test_decompress_packet_rejects_unexpected_uncompressed_length() -> None:
    compressed, _ = compress_packet(b"abc", threshold=1)

    with pytest.raises(ValueError, match="Decompressed length mismatch"):
        decompress_packet(compressed, data_length=4)


def test_decompress_packet_with_zero_data_length_returns_data_unchanged() -> None:
    assert decompress_packet(b"not-compressed", data_length=0) == b"not-compressed"


def test_aes_cfb8_rejects_invalid_key_or_iv_lengths() -> None:
    with pytest.raises(ValueError, match="key must be 16 bytes"):
        AesCfb8(b"short", b"0" * 16)

    with pytest.raises(ValueError, match="IV must be 16 bytes"):
        AesCfb8(b"0" * 16, b"short")


def test_aes_cfb8_encrypt_decrypt_round_trip() -> None:
    cipher = AesCfb8(b"1" * 16, b"2" * 16)
    ciphertext = cipher.encrypt(b"hello minecraft")

    assert ciphertext != b"hello minecraft"
    assert cipher.decrypt(ciphertext) == b"hello minecraft"


def test_generate_verification_hash_is_deterministic_for_same_inputs() -> None:
    digest = generate_verification_hash("server", b"secret", b"public-key")

    assert digest == generate_verification_hash("server", b"secret", b"public-key")
    assert digest
