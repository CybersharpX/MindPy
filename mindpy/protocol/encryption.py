"""
Minecraft protocol encryption.

Implements:
- RSA PKCS#1 v1.5 for the encryption handshake
- AES-128-CFB8 for ongoing packet encryption
"""

from __future__ import annotations

import os
from typing import Optional


class AesCfb8:
    """
    AES-128-CFB8 cipher for Minecraft packet encryption.

    Uses the cryptography library for actual AES operations.
    """

    def __init__(self, key: bytes, iv: bytes) -> None:
        """
        Initialize the cipher.

        Args:
            key: 16-byte AES key
            iv: 16-byte initialization vector
        """
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        from cryptography.hazmat.backends import default_backend

        if len(key) != 16:
            raise ValueError(f'AES-128 key must be 16 bytes, got {len(key)}')
        if len(iv) != 16:
            raise ValueError(f'AES-128 IV must be 16 bytes, got {len(iv)}')

        cipher = Cipher(
            algorithms.AES(key),
            modes.CFB8(iv),
            backend=default_backend()
        )
        self._encryptor = cipher.encryptor()
        self._decryptor = cipher.decryptor()

    def encrypt(self, data: bytes) -> bytes:
        """Encrypt bytes."""
        return self._encryptor.update(data)

    def decrypt(self, data: bytes) -> bytes:
        """Decrypt bytes."""
        return self._decryptor.update(data)


def generate_verification_hash(
    server_id: str,
    shared_secret: bytes,
    server_public_key: bytes
) -> str:
    """
    Generate the Minecraft auth verification hash.

    Minecraft uses a non-standard SHA1 hash (allows negative hex values).

    Args:
        server_id: Server ID string from Encryption Request packet
        shared_secret: 16-byte shared secret
        server_public_key: Server's DER-encoded public key

    Returns:
        Hex digest string (may be negative, e.g. '-3d59...'
    """
    import hashlib
    sha1 = hashlib.sha1()
    sha1.update(server_id.encode('ascii'))
    sha1.update(shared_secret)
    sha1.update(server_public_key)
    digest = int.from_bytes(sha1.digest(), byteorder='big', signed=True)
    return format(digest, 'x')  # Hex without '0x', negative if needed


def encrypt_with_public_key(public_key_der: bytes, data: bytes) -> bytes:
    """
    Encrypt data with server RSA public key (PKCS#1 v1.5).

    Args:
        public_key_der: DER-encoded RSA public key from server
        data: Data to encrypt (shared secret or verify token)

    Returns:
        Encrypted bytes
    """
    from cryptography.hazmat.primitives.serialization import load_der_public_key
    from cryptography.hazmat.primitives.asymmetric import padding

    public_key = load_der_public_key(public_key_der)
    return public_key.encrypt(data, padding.PKCS1v15())
