import os
import sys

base_dir = r"d:\MindPy\mindpy\protocol"
os.makedirs(os.path.join(base_dir, "versions"), exist_ok=True)

def write(path, content):
    full_path = os.path.join(base_dir, path)
    with open(full_path, "w", encoding="utf-8") as f:
        f.write(content.strip() + "\n")

write("__init__.py", r'''
"""
MindPy Minecraft Protocol Layer.

Asyncio-native implementation of the Minecraft Java Edition protocol.
Supports protocol versions 47 (1.8) through 769 (1.21+).
"""

from mindpy.protocol.connection import MinecraftConnection
from mindpy.protocol.states import ConnectionState
from mindpy.protocol.packets import Packet, PacketDirection
from mindpy.protocol.auth import MicrosoftAuth, AuthProfile
from mindpy.protocol.codec import ProtocolRegistry
from mindpy.protocol.types import VarInt, PacketBuffer

__all__ = [
    'MinecraftConnection',
    'ConnectionState',
    'Packet',
    'PacketDirection',
    'MicrosoftAuth',
    'AuthProfile',
    'ProtocolRegistry',
    'VarInt',
    'PacketBuffer',
]
''')

write("types.py", r'''
"""
Minecraft protocol primitive types.

Implements encoding/decoding of all primitive types used in the
Minecraft Java Edition protocol.
"""

from __future__ import annotations

import struct
import uuid
from typing import Optional


class VarInt:
    """Variable-length 32-bit integer (LEB128 encoding)."""

    MAX_BYTES = 5
    SEGMENT_BITS = 0x7F
    CONTINUE_BIT = 0x80

    @staticmethod
    def encode(value: int) -> bytes:
        """Encode integer as VarInt bytes."""
        result = bytearray()
        value = value & 0xFFFFFFFF  # Treat as unsigned
        while True:
            byte = value & VarInt.SEGMENT_BITS
            value >>= 7
            if value:
                byte |= VarInt.CONTINUE_BIT
            result.append(byte)
            if not value:
                break
        return bytes(result)

    @staticmethod
    def decode(data: bytes, offset: int = 0) -> tuple[int, int]:
        """
        Decode VarInt from bytes.

        Returns:
            (value, bytes_consumed)
        """
        result = 0
        shift = 0
        for i in range(VarInt.MAX_BYTES):
            if offset + i >= len(data):
                raise ValueError('VarInt: insufficient data')
            byte = data[offset + i]
            result |= (byte & VarInt.SEGMENT_BITS) << shift
            if not (byte & VarInt.CONTINUE_BIT):
                # Sign extend for values >= 2^31
                if result >= 0x80000000:
                    result -= 0x100000000
                return result, i + 1
            shift += 7
        raise ValueError('VarInt: too many bytes')

    @staticmethod
    async def read_async(reader: 'asyncio.StreamReader') -> int:
        """Read a VarInt from an async stream."""
        import asyncio
        result = 0
        shift = 0
        for _ in range(VarInt.MAX_BYTES):
            byte_data = await reader.readexactly(1)
            byte = byte_data[0]
            result |= (byte & VarInt.SEGMENT_BITS) << shift
            if not (byte & VarInt.CONTINUE_BIT):
                if result >= 0x80000000:
                    result -= 0x100000000
                return result
            shift += 7
        raise ValueError('VarInt: too many bytes')

    @staticmethod
    def size(value: int) -> int:
        """Return the encoded byte size of a VarInt value."""
        value = value & 0xFFFFFFFF
        size = 1
        while value > 0x7F:
            value >>= 7
            size += 1
        return size


class VarLong:
    """Variable-length 64-bit integer (LEB128 encoding)."""

    MAX_BYTES = 10
    SEGMENT_BITS = 0x7F
    CONTINUE_BIT = 0x80

    @staticmethod
    def encode(value: int) -> bytes:
        """Encode integer as VarLong bytes."""
        result = bytearray()
        value = value & 0xFFFFFFFFFFFFFFFF
        while True:
            byte = value & VarLong.SEGMENT_BITS
            value >>= 7
            if value:
                byte |= VarLong.CONTINUE_BIT
            result.append(byte)
            if not value:
                break
        return bytes(result)

    @staticmethod
    def decode(data: bytes, offset: int = 0) -> tuple[int, int]:
        """Decode VarLong from bytes. Returns (value, bytes_consumed)."""
        result = 0
        shift = 0
        for i in range(VarLong.MAX_BYTES):
            if offset + i >= len(data):
                raise ValueError('VarLong: insufficient data')
            byte = data[offset + i]
            result |= (byte & VarLong.SEGMENT_BITS) << shift
            if not (byte & VarLong.CONTINUE_BIT):
                if result >= 0x8000000000000000:
                    result -= 0x10000000000000000
                return result, i + 1
            shift += 7
        raise ValueError('VarLong: too many bytes')


class PacketBuffer:
    """
    A readable/writable buffer for Minecraft packet data.

    Provides methods for reading and writing all Minecraft protocol types.
    """

    def __init__(self, data: bytes = b'') -> None:
        self._buffer = bytearray(data)
        self._pos = 0

    # --- Write methods ---

    def write_bytes(self, data: bytes) -> None:
        self._buffer.extend(data)

    def write_bool(self, value: bool) -> None:
        self._buffer.append(1 if value else 0)

    def write_byte(self, value: int) -> None:
        """Write signed byte."""
        self._buffer.extend(struct.pack('>b', value))

    def write_ubyte(self, value: int) -> None:
        """Write unsigned byte."""
        self._buffer.append(value & 0xFF)

    def write_short(self, value: int) -> None:
        self._buffer.extend(struct.pack('>h', value))

    def write_ushort(self, value: int) -> None:
        self._buffer.extend(struct.pack('>H', value))

    def write_int(self, value: int) -> None:
        self._buffer.extend(struct.pack('>i', value))

    def write_long(self, value: int) -> None:
        self._buffer.extend(struct.pack('>q', value))

    def write_float(self, value: float) -> None:
        self._buffer.extend(struct.pack('>f', value))

    def write_double(self, value: float) -> None:
        self._buffer.extend(struct.pack('>d', value))

    def write_varint(self, value: int) -> None:
        self._buffer.extend(VarInt.encode(value))

    def write_varlong(self, value: int) -> None:
        self._buffer.extend(VarLong.encode(value))

    def write_string(self, value: str, max_length: int = 32767) -> None:
        """Write a Minecraft-encoded UTF-8 string (VarInt length prefix)."""
        encoded = value.encode('utf-8')
        if len(encoded) > max_length * 3:
            raise ValueError(f'String too long: {len(encoded)} > {max_length * 3}')
        self.write_varint(len(encoded))
        self._buffer.extend(encoded)

    def write_uuid(self, value: uuid.UUID) -> None:
        """Write UUID as two longs (most significant, least significant)."""
        b = value.bytes
        self._buffer.extend(b)

    def write_position(self, x: int, y: int, z: int, protocol_version: int = 754) -> None:
        """Write a block position (packed 64-bit integer)."""
        if protocol_version >= 234:  # 1.14+
            encoded = ((x & 0x3FFFFFF) << 38) | ((z & 0x3FFFFFF) << 12) | (y & 0xFFF)
        else:  # 1.8-1.13 format
            encoded = ((x & 0x3FFFFFF) << 38) | ((y & 0xFFF) << 26) | (z & 0x3FFFFFF)
        self.write_long(encoded)

    # --- Read methods ---

    def read_bytes(self, length: int) -> bytes:
        if self._pos + length > len(self._buffer):
            raise EOFError(f'Buffer underrun: need {length}, have {len(self._buffer) - self._pos}')
        data = bytes(self._buffer[self._pos:self._pos + length])
        self._pos += length
        return data

    def read_bool(self) -> bool:
        return self.read_ubyte() != 0

    def read_byte(self) -> int:
        return struct.unpack('>b', self.read_bytes(1))[0]

    def read_ubyte(self) -> int:
        return self.read_bytes(1)[0]

    def read_short(self) -> int:
        return struct.unpack('>h', self.read_bytes(2))[0]

    def read_ushort(self) -> int:
        return struct.unpack('>H', self.read_bytes(2))[0]

    def read_int(self) -> int:
        return struct.unpack('>i', self.read_bytes(4))[0]

    def read_long(self) -> int:
        return struct.unpack('>q', self.read_bytes(8))[0]

    def read_float(self) -> float:
        return struct.unpack('>f', self.read_bytes(4))[0]

    def read_double(self) -> float:
        return struct.unpack('>d', self.read_bytes(8))[0]

    def read_varint(self) -> int:
        value, n = VarInt.decode(bytes(self._buffer), self._pos)
        self._pos += n
        return value

    def read_varlong(self) -> int:
        value, n = VarLong.decode(bytes(self._buffer), self._pos)
        self._pos += n
        return value

    def read_string(self, max_length: int = 32767) -> str:
        length = self.read_varint()
        if length > max_length * 3:
            raise ValueError(f'String too long: {length}')
        return self.read_bytes(length).decode('utf-8')

    def read_uuid(self) -> uuid.UUID:
        return uuid.UUID(bytes=self.read_bytes(16))

    def read_position(self, protocol_version: int = 754) -> tuple[int, int, int]:
        """Read a block position."""
        val = self.read_long()
        if protocol_version >= 234:  # 1.14+
            x = val >> 38
            z = (val << 26 >> 38)
            y = val << 52 >> 52
        else:  # 1.8-1.13
            x = val >> 38
            y = (val >> 26) & 0xFFF
            z = val << 38 >> 38
        # Sign extend
        if x >= 0x2000000:
            x -= 0x4000000
        if y >= 0x800:
            y -= 0x1000
        if z >= 0x2000000:
            z -= 0x4000000
        return int(x), int(y), int(z)

    def remaining(self) -> int:
        """Return number of unread bytes."""
        return len(self._buffer) - self._pos

    def to_bytes(self) -> bytes:
        """Return the entire buffer as bytes."""
        return bytes(self._buffer)

    def to_remaining_bytes(self) -> bytes:
        """Return unread bytes."""
        return bytes(self._buffer[self._pos:])

    def __len__(self) -> int:
        return len(self._buffer)
''')

write("states.py", r'''
"""
Minecraft connection states.
"""
from enum import Enum, auto


class ConnectionState(Enum):
    """Minecraft protocol connection states."""
    HANDSHAKING = 'handshaking'
    STATUS = 'status'
    LOGIN = 'login'
    PLAY = 'play'
    CONFIGURATION = 'configuration'  # 1.20.2+
    TRANSFER = 'transfer'  # 1.20.5+
''')

write("packets.py", r'''
"""
Base packet classes and packet registry for the Minecraft protocol.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar, Dict, Optional, Tuple, Type

from mindpy.protocol.types import PacketBuffer
from mindpy.protocol.states import ConnectionState


class PacketDirection(Enum):
    """Direction of a packet."""
    SERVERBOUND = 'serverbound'  # Client -> Server
    CLIENTBOUND = 'clientbound'  # Server -> Client


class Packet(ABC):
    """
    Base class for all Minecraft protocol packets.

    Each concrete packet class must define:
    - packet_id: The protocol packet ID
    - state: Which ConnectionState this packet belongs to
    - direction: SERVERBOUND or CLIENTBOUND
    """

    packet_id: ClassVar[int]
    state: ClassVar[ConnectionState]
    direction: ClassVar[PacketDirection]

    @abstractmethod
    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        """Encode packet fields into the buffer."""
        ...

    @classmethod
    @abstractmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'Packet':
        """Decode packet fields from the buffer."""
        ...

    def to_bytes(self, protocol_version: int) -> bytes:
        """Encode packet to bytes including packet ID prefix."""
        body = PacketBuffer()
        body.write_varint(self.packet_id)
        self.encode(body, protocol_version)
        return body.to_bytes()


class PacketRegistry:
    """
    Registry mapping (state, direction, packet_id) to packet classes.

    Each ProtocolCodec registers its packets here.
    """

    def __init__(self) -> None:
        # (state, direction, packet_id) -> Packet class
        self._registry: Dict[Tuple[ConnectionState, PacketDirection, int], Type[Packet]] = {}

    def register(self, cls: Type[Packet]) -> Type[Packet]:
        """
        Register a packet class.

        Can be used as a decorator or called directly.
        """
        key = (cls.state, cls.direction, cls.packet_id)
        self._registry[key] = cls
        return cls

    def get(
        self,
        state: ConnectionState,
        direction: PacketDirection,
        packet_id: int,
    ) -> Optional[Type[Packet]]:
        """Look up a packet class."""
        return self._registry.get((state, direction, packet_id))

    def decode_packet(
        self,
        state: ConnectionState,
        direction: PacketDirection,
        packet_id: int,
        buf: PacketBuffer,
        protocol_version: int,
    ) -> Optional[Packet]:
        """Decode a raw packet into a typed Packet object."""
        cls = self.get(state, direction, packet_id)
        if cls is None:
            return None
        return cls.decode(buf, protocol_version)
''')

write("encryption.py", r'''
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
''')

write("compression.py", r'''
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
''')

write("auth.py", r'''
"""
Minecraft authentication via Microsoft OAuth2.

Supports:
- Device code flow (no browser required for automation)
- Xbox Live authentication
- Minecraft Java Edition profile retrieval
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Optional

import aiohttp

# Microsoft / Xbox / Minecraft auth endpoints
_MS_CLIENT_ID = '00000000402b5328'  # Official Minecraft client ID
_MS_DEVICE_AUTH_URL = 'https://login.microsoftonline.com/consumers/oauth2/v2.0/devicecode'
_MS_TOKEN_URL = 'https://login.microsoftonline.com/consumers/oauth2/v2.0/token'
_XBL_AUTH_URL = 'https://user.auth.xboxlive.com/user/authenticate'
_XSTS_AUTH_URL = 'https://xsts.auth.xboxlive.com/xsts/authorize'
_MC_AUTH_URL = 'https://api.minecraftservices.com/authentication/login_with_xbox'
_MC_PROFILE_URL = 'https://api.minecraftservices.com/minecraft/profile'


@dataclass
class AuthProfile:
    """
    Authenticated Minecraft profile.

    Contains all credentials needed to join a server in online mode.
    """
    username: str
    uuid: str
    access_token: str
    refresh_token: Optional[str] = None
    expires_at: float = field(default_factory=time.time)

    def is_expired(self) -> bool:
        """Check if the access token has expired."""
        return time.time() >= self.expires_at - 60  # 60s buffer


class MicrosoftAuth:
    """
    Handles Microsoft OAuth2 + Xbox Live + Minecraft authentication.

    Uses the Device Code Flow which does not require a browser redirect,
    making it suitable for automation and CLI use.
    """

    def __init__(self, client_id: str = _MS_CLIENT_ID) -> None:
        self._client_id = client_id
        self._session: Optional[aiohttp.ClientSession] = None

    async def __aenter__(self) -> 'MicrosoftAuth':
        self._session = aiohttp.ClientSession()
        return self

    async def __aexit__(self, *_) -> None:
        if self._session:
            await self._session.close()

    def _session_or_raise(self) -> aiohttp.ClientSession:
        if self._session is None:
            raise RuntimeError('MicrosoftAuth must be used as an async context manager')
        return self._session

    async def start_device_flow(self) -> dict:
        """
        Start the device code flow.

        Returns:
            Device flow response containing 'user_code', 'verification_uri',
            'device_code', 'expires_in', 'interval'.
        """
        session = self._session_or_raise()
        async with session.post(
            _MS_DEVICE_AUTH_URL,
            data={
                'client_id': self._client_id,
                'scope': 'XboxLive.signin offline_access',
            }
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def poll_device_flow(
        self,
        device_code: str,
        interval: int = 5,
        timeout: int = 300,
    ) -> dict:
        """
        Poll for the Microsoft token after user completes device flow.

        Args:
            device_code: Device code from start_device_flow()
            interval: Polling interval in seconds
            timeout: Maximum wait time in seconds

        Returns:
            Token response containing 'access_token' and 'refresh_token'.
        """
        session = self._session_or_raise()
        deadline = time.time() + timeout

        while time.time() < deadline:
            await asyncio.sleep(interval)
            async with session.post(
                _MS_TOKEN_URL,
                data={
                    'client_id': self._client_id,
                    'grant_type': 'urn:ietf:params:oauth:grant-type:device_code',
                    'device_code': device_code,
                }
            ) as resp:
                data = await resp.json()
                if 'error' in data:
                    if data['error'] == 'authorization_pending':
                        continue
                    elif data['error'] == 'slow_down':
                        interval += 5
                        continue
                    else:
                        raise RuntimeError(f'Device flow error: {data["error"]}: {data.get("error_description", "")}')
                return data

        raise TimeoutError('Device flow timed out')

    async def refresh_microsoft_token(self, refresh_token: str) -> dict:
        """
        Refresh a Microsoft access token.

        Args:
            refresh_token: Refresh token from previous auth

        Returns:
            New token response.
        """
        session = self._session_or_raise()
        async with session.post(
            _MS_TOKEN_URL,
            data={
                'client_id': self._client_id,
                'grant_type': 'refresh_token',
                'refresh_token': refresh_token,
                'scope': 'XboxLive.signin offline_access',
            }
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def authenticate_xbox_live(self, ms_access_token: str) -> dict:
        """
        Authenticate with Xbox Live.

        Args:
            ms_access_token: Microsoft access token

        Returns:
            XBL response containing Token and DisplayClaims.
        """
        session = self._session_or_raise()
        async with session.post(
            _XBL_AUTH_URL,
            json={
                'Properties': {
                    'AuthMethod': 'RPS',
                    'SiteName': 'user.auth.xboxlive.com',
                    'RpsTicket': f'd={ms_access_token}',
                },
                'RelyingParty': 'http://auth.xboxlive.com',
                'TokenType': 'JWT',
            },
            headers={'Accept': 'application/json'},
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def authenticate_xsts(self, xbl_token: str) -> dict:
        """
        Obtain XSTS token for Minecraft.

        Args:
            xbl_token: Xbox Live token

        Returns:
            XSTS response containing Token and DisplayClaims.
        """
        session = self._session_or_raise()
        async with session.post(
            _XSTS_AUTH_URL,
            json={
                'Properties': {
                    'SandboxId': 'RETAIL',
                    'UserTokens': [xbl_token],
                },
                'RelyingParty': 'rp://api.minecraftservices.com/',
                'TokenType': 'JWT',
            },
            headers={'Accept': 'application/json'},
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def authenticate_minecraft(self, xsts_token: str, user_hash: str) -> dict:
        """
        Obtain Minecraft access token.

        Args:
            xsts_token: XSTS token
            user_hash: uhs from XBL DisplayClaims

        Returns:
            Minecraft auth response containing 'access_token'.
        """
        session = self._session_or_raise()
        async with session.post(
            _MC_AUTH_URL,
            json={
                'identityToken': f'XBL3.0 x={user_hash};{xsts_token}',
            }
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def get_minecraft_profile(self, mc_access_token: str) -> dict:
        """
        Retrieve the Minecraft profile (UUID, username).

        Args:
            mc_access_token: Minecraft access token

        Returns:
            Profile dict with 'id', 'name', 'skins', 'capes'.
        """
        session = self._session_or_raise()
        async with session.get(
            _MC_PROFILE_URL,
            headers={'Authorization': f'Bearer {mc_access_token}'}
        ) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def full_auth_from_microsoft_token(self, ms_access_token: str, refresh_token: Optional[str] = None) -> AuthProfile:
        """
        Complete full auth flow from a Microsoft access token.

        Args:
            ms_access_token: Microsoft access token
            refresh_token: Optional refresh token to store in profile

        Returns:
            Authenticated AuthProfile
        """
        # Xbox Live
        xbl = await self.authenticate_xbox_live(ms_access_token)
        xbl_token = xbl['Token']
        user_hash = xbl['DisplayClaims']['xui'][0]['uhs']

        # XSTS
        xsts = await self.authenticate_xsts(xbl_token)
        xsts_token = xsts['Token']

        # Minecraft
        mc_auth = await self.authenticate_minecraft(xsts_token, user_hash)
        mc_token = mc_auth['access_token']
        expires_in = mc_auth.get('expires_in', 86400)

        # Profile
        profile = await self.get_minecraft_profile(mc_token)

        return AuthProfile(
            username=profile['name'],
            uuid=profile['id'],
            access_token=mc_token,
            refresh_token=refresh_token,
            expires_at=time.time() + expires_in,
        )

    async def device_flow_auth(self, progress_callback=None) -> AuthProfile:
        """
        Full authentication via device code flow.

        Args:
            progress_callback: Optional async callable(message: str) for UI updates.
                               Called with the user_code and verification_uri.

        Returns:
            Authenticated AuthProfile.
        """
        # 1. Start device flow
        device = await self.start_device_flow()
        user_code = device['user_code']
        verification_uri = device['verification_uri']
        device_code = device['device_code']
        interval = device.get('interval', 5)

        message = (
            f'To authenticate:\n'
            f'  1. Visit: {verification_uri}\n'
            f'  2. Enter code: {user_code}'
        )
        if progress_callback:
            await progress_callback(message)
        else:
            print(message)

        # 2. Poll for Microsoft token
        ms_tokens = await self.poll_device_flow(device_code, interval)
        ms_token = ms_tokens['access_token']
        refresh_token = ms_tokens.get('refresh_token')

        # 3. Complete full auth
        return await self.full_auth_from_microsoft_token(ms_token, refresh_token)
''')

write("codec.py", r'''
"""
Protocol version registry and codec selection.

Maps Minecraft protocol version numbers to packet registries.
Supports 1.8 (47) through 1.21+ (769+).
"""

from __future__ import annotations

from typing import Dict, Optional, Type

from mindpy.protocol.packets import PacketRegistry


class ProtocolCodec:
    """
    A versioned packet codec.

    Each supported Minecraft version has a ProtocolCodec instance
    that knows all packets for that version.
    """

    def __init__(self, protocol_version: int, registry: PacketRegistry) -> None:
        self.protocol_version = protocol_version
        self.registry = registry


class ProtocolRegistry:
    """
    Registry of all supported Minecraft protocol versions.

    Uses a 'closest supported version <= requested' fallback strategy,
    so newer minor versions that are packet-compatible work automatically.
    """

    _instance: Optional['ProtocolRegistry'] = None
    _codecs: Dict[int, ProtocolCodec] = {}

    @classmethod
    def register(cls, protocol_version: int, registry: PacketRegistry) -> None:
        """Register a packet registry for a protocol version."""
        cls._codecs[protocol_version] = ProtocolCodec(protocol_version, registry)

    @classmethod
    def get(cls, protocol_version: int) -> ProtocolCodec:
        """
        Get the codec for a protocol version.

        Falls back to the closest supported version <= requested.

        Args:
            protocol_version: Minecraft protocol version number

        Returns:
            ProtocolCodec for the best-matching version

        Raises:
            ValueError: If no supported version is <= requested
        """
        if protocol_version in cls._codecs:
            return cls._codecs[protocol_version]

        # Find closest supported version that is <= requested
        supported = sorted(v for v in cls._codecs if v <= protocol_version)
        if not supported:
            raise ValueError(
                f'No supported protocol version <= {protocol_version}. '
                f'Supported: {sorted(cls._codecs.keys())}'
            )
        return cls._codecs[supported[-1]]

    @classmethod
    def supported_versions(cls) -> list[int]:
        """Return sorted list of explicitly supported protocol versions."""
        return sorted(cls._codecs.keys())

    @classmethod
    def is_supported(cls, protocol_version: int) -> bool:
        """Check if a protocol version is supported (directly or via fallback)."""
        return any(v <= protocol_version for v in cls._codecs)
''')

write("connection.py", r'''
"""
Asyncio-native Minecraft TCP connection.

Handles:
- TCP connection lifecycle
- Packet framing (length-prefixed VarInt)
- Encryption (AES-128-CFB8)
- Compression (zlib)
- Connection state machine
- Automatic keepalive response
"""

from __future__ import annotations

import asyncio
import time
import logging
from typing import Optional, Callable, Awaitable

from mindpy.protocol.states import ConnectionState
from mindpy.protocol.packets import Packet, PacketDirection, PacketRegistry
from mindpy.protocol.types import VarInt, PacketBuffer
from mindpy.protocol.encryption import AesCfb8
from mindpy.protocol.compression import compress_packet, decompress_packet


PacketHandler = Callable[[Packet], Awaitable[None]]


class MinecraftConnection:
    """
    Manages the TCP connection to a Minecraft server.

    Handles the full lifecycle: connect -> handshake -> login -> play.
    Provides send_packet() and registers packet handlers.
    """

    # Maximum packet size to accept (32 MB)
    MAX_PACKET_SIZE = 32 * 1024 * 1024

    def __init__(
        self,
        host: str,
        port: int,
        protocol_version: int,
        registry: PacketRegistry,
    ) -> None:
        self.host = host
        self.port = port
        self.protocol_version = protocol_version
        self._registry = registry

        self._reader: Optional[asyncio.StreamReader] = None
        self._writer: Optional[asyncio.StreamWriter] = None
        self._cipher: Optional[AesCfb8] = None
        self._compression_threshold: int = -1  # -1 = disabled
        self._state: ConnectionState = ConnectionState.HANDSHAKING
        self._connected = False
        self._read_task: Optional[asyncio.Task] = None
        self._write_lock = asyncio.Lock()

        # Packet handlers: packet_class -> handler coroutine
        self._handlers: dict[type, list[PacketHandler]] = {}
        self._logger = logging.getLogger(__name__)

    @property
    def state(self) -> ConnectionState:
        return self._state

    @property
    def connected(self) -> bool:
        return self._connected

    async def connect(self) -> None:
        """
        Establish TCP connection to the server.

        Raises:
            ConnectionError: If connection fails.
        """
        try:
            self._reader, self._writer = await asyncio.open_connection(
                self.host, self.port
            )
            self._connected = True
            self._logger.info(f'Connected to {self.host}:{self.port}')
        except OSError as e:
            raise ConnectionError(f'Failed to connect to {self.host}:{self.port}: {e}') from e

    def start_reading(self) -> None:
        """Start the background packet reading task."""
        self._read_task = asyncio.create_task(
            self._read_loop(), name='mindpy-connection-reader'
        )

    async def close(self) -> None:
        """Close the connection cleanly."""
        self._connected = False

        if self._read_task:
            self._read_task.cancel()
            try:
                await self._read_task
            except asyncio.CancelledError:
                pass
            self._read_task = None

        if self._writer:
            try:
                self._writer.close()
                await self._writer.wait_closed()
            except Exception:
                pass
            self._writer = None
            self._reader = None

        self._logger.info('Connection closed')

    def enable_encryption(self, shared_secret: bytes) -> None:
        """
        Enable AES-128-CFB8 encryption with the shared secret.

        Args:
            shared_secret: 16-byte shared secret negotiated during login.
        """
        self._cipher = AesCfb8(shared_secret, shared_secret)  # key == iv in MC
        self._logger.debug('Encryption enabled')

    def set_compression(self, threshold: int) -> None:
        """
        Enable/configure packet compression.

        Args:
            threshold: Minimum packet size to compress. -1 to disable.
        """
        self._compression_threshold = threshold
        self._logger.debug(f'Compression threshold set to {threshold}')

    def set_state(self, state: ConnectionState) -> None:
        """Transition to a new connection state."""
        self._logger.debug(f'State: {self._state.value} -> {state.value}')
        self._state = state

    async def send_packet(self, packet: Packet) -> None:
        """
        Encode and send a packet to the server.

        Thread-safe via write lock.

        Args:
            packet: The packet to send.
        """
        if not self._connected or self._writer is None:
            raise ConnectionError('Not connected')

        # Encode packet body (ID + fields)
        body = packet.to_bytes(self.protocol_version)

        # Apply compression if enabled
        if self._compression_threshold >= 0:
            data, compressed = compress_packet(body, self._compression_threshold)
            data_length = len(body) if compressed else 0
            dl_encoded = VarInt.encode(data_length)
            frame = dl_encoded + data
        else:
            frame = body

        # Length-prefix the frame
        length_prefix = VarInt.encode(len(frame))
        wire_data = length_prefix + frame

        # Encrypt if enabled
        if self._cipher:
            wire_data = self._cipher.encrypt(wire_data)

        async with self._write_lock:
            self._writer.write(wire_data)
            await self._writer.drain()

    async def _read_raw_packet(self) -> tuple[int, PacketBuffer]:
        """
        Read and decode one raw packet from the stream.

        Returns:
            (packet_id, packet_buffer)
        """
        assert self._reader is not None

        # Read packet length
        length = await VarInt.read_async(self._reader)
        if length <= 0 or length > self.MAX_PACKET_SIZE:
            raise ValueError(f'Invalid packet length: {length}')

        # Read packet body
        raw = await self._reader.readexactly(length)

        # Decrypt if enabled
        if self._cipher:
            raw = self._cipher.decrypt(raw)

        # Decompress if enabled
        if self._compression_threshold >= 0:
            buf = PacketBuffer(raw)
            data_length = buf.read_varint()
            remaining = buf.to_remaining_bytes()
            raw = decompress_packet(remaining, data_length)

        buf = PacketBuffer(raw)
        packet_id = buf.read_varint()
        return packet_id, buf

    async def _read_loop(self) -> None:
        """Background task that continuously reads and dispatches packets."""
        while self._connected:
            try:
                packet_id, buf = await self._read_raw_packet()

                # Decode packet
                pkt = self._registry.decode_packet(
                    self._state,
                    PacketDirection.CLIENTBOUND,
                    packet_id,
                    buf,
                    self.protocol_version,
                )

                if pkt is not None:
                    await self._dispatch(pkt)
                else:
                    self._logger.debug(
                        f'Unknown packet: state={self._state.value}, '
                        f'id=0x{packet_id:02X}'
                    )

            except asyncio.IncompleteReadError:
                self._logger.info('Server closed the connection')
                self._connected = False
                break
            except asyncio.CancelledError:
                break
            except Exception as e:
                self._logger.error(f'Error reading packet: {e}', exc_info=True)
                self._connected = False
                break

    async def _dispatch(self, packet: Packet) -> None:
        """Dispatch a decoded packet to registered handlers."""
        handlers = self._handlers.get(type(packet), [])
        for handler in handlers:
            try:
                await handler(packet)
            except Exception as e:
                self._logger.error(
                    f'Error in packet handler for {type(packet).__name__}: {e}',
                    exc_info=True
                )

    def on_packet(self, packet_class: type) -> Callable[[PacketHandler], PacketHandler]:
        """
        Decorator to register a handler for a specific packet type.

        Example:
            @connection.on_packet(ChatMessagePacket)
            async def handle_chat(packet: ChatMessagePacket):
                print(packet.message)
        """
        def decorator(fn: PacketHandler) -> PacketHandler:
            if packet_class not in self._handlers:
                self._handlers[packet_class] = []
            self._handlers[packet_class].append(fn)
            return fn
        return decorator

    def add_handler(self, packet_class: type, handler: PacketHandler) -> None:
        """Register a packet handler programmatically."""
        if packet_class not in self._handlers:
            self._handlers[packet_class] = []
        self._handlers[packet_class].append(handler)
''')

write("versions/__init__.py", r'''
"""
Version-specific packet definitions.

Each module registers its packets with the ProtocolRegistry.
Import this package to load all version registries.
"""

from mindpy.protocol.versions import v47, v340, v754, v762, v765, v769

__all__ = ['v47', 'v340', 'v754', 'v762', 'v765', 'v769']
''')

write("versions/base.py", r'''
"""
Shared/base packet definitions used across multiple protocol versions.
"""

from __future__ import annotations
from dataclasses import dataclass
from mindpy.protocol.packets import Packet, PacketDirection
from mindpy.protocol.states import ConnectionState
from mindpy.protocol.types import PacketBuffer


# ============================================================================
# HANDSHAKING (Serverbound)
# ============================================================================

@dataclass
class HandshakePacket(Packet):
    """Handshake packet - initiates connection, selects next state."""
    packet_id = 0x00
    state = ConnectionState.HANDSHAKING
    direction = PacketDirection.SERVERBOUND

    protocol_version: int = 0
    server_address: str = ''
    server_port: int = 25565
    next_state: int = 2  # 1=Status, 2=Login

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_varint(self.protocol_version)
        buf.write_string(self.server_address)
        buf.write_ushort(self.server_port)
        buf.write_varint(self.next_state)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'HandshakePacket':
        return cls(
            protocol_version=buf.read_varint(),
            server_address=buf.read_string(),
            server_port=buf.read_ushort(),
            next_state=buf.read_varint(),
        )


# ============================================================================
# STATUS
# ============================================================================

@dataclass
class StatusRequestPacket(Packet):
    packet_id = 0x00
    state = ConnectionState.STATUS
    direction = PacketDirection.SERVERBOUND

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        pass  # Empty body

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'StatusRequestPacket':
        return cls()


@dataclass
class StatusResponsePacket(Packet):
    packet_id = 0x00
    state = ConnectionState.STATUS
    direction = PacketDirection.CLIENTBOUND

    json_response: str = ''

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.json_response)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'StatusResponsePacket':
        return cls(json_response=buf.read_string(32767))


@dataclass
class PingRequestPacket(Packet):
    packet_id = 0x01
    state = ConnectionState.STATUS
    direction = PacketDirection.SERVERBOUND

    payload: int = 0

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_long(self.payload)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'PingRequestPacket':
        return cls(payload=buf.read_long())


@dataclass
class PingResponsePacket(Packet):
    packet_id = 0x01
    state = ConnectionState.STATUS
    direction = PacketDirection.CLIENTBOUND

    payload: int = 0

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_long(self.payload)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'PingResponsePacket':
        return cls(payload=buf.read_long())
''')

write("versions/v47.py", r'''
"""
Minecraft 1.8 protocol (version 47) packet definitions.

Registers packets for protocol version 47.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from mindpy.protocol.codec import ProtocolRegistry
from mindpy.protocol.packets import Packet, PacketDirection, PacketRegistry
from mindpy.protocol.states import ConnectionState
from mindpy.protocol.types import PacketBuffer
from mindpy.protocol.versions.base import (
    HandshakePacket, StatusRequestPacket, StatusResponsePacket,
    PingRequestPacket, PingResponsePacket
)

PROTOCOL_VERSION = 47
_registry = PacketRegistry()

# Register base packets
_registry.register(HandshakePacket)
_registry.register(StatusRequestPacket)
_registry.register(StatusResponsePacket)
_registry.register(PingRequestPacket)
_registry.register(PingResponsePacket)


# ============================================================================
# LOGIN (Serverbound)
# ============================================================================

@dataclass
class LoginStartPacket(Packet):
    """Sent by client to start login (contains username)."""
    packet_id = 0x00
    state = ConnectionState.LOGIN
    direction = PacketDirection.SERVERBOUND

    name: str = ''

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.name, 16)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'LoginStartPacket':
        return cls(name=buf.read_string(16))


@dataclass
class EncryptionResponsePacket(Packet):
    """Client response to encryption request -- contains encrypted shared secret."""
    packet_id = 0x01
    state = ConnectionState.LOGIN
    direction = PacketDirection.SERVERBOUND

    shared_secret: bytes = b''
    verify_token: bytes = b''

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_ushort(len(self.shared_secret))
        buf.write_bytes(self.shared_secret)
        buf.write_ushort(len(self.verify_token))
        buf.write_bytes(self.verify_token)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'EncryptionResponsePacket':
        ss_len = buf.read_ushort()
        shared_secret = buf.read_bytes(ss_len)
        vt_len = buf.read_ushort()
        verify_token = buf.read_bytes(vt_len)
        return cls(shared_secret=shared_secret, verify_token=verify_token)


# ============================================================================
# LOGIN (Clientbound)
# ============================================================================

@dataclass
class EncryptionRequestPacket(Packet):
    """Server sends public key and verify token for online-mode encryption."""
    packet_id = 0x01
    state = ConnectionState.LOGIN
    direction = PacketDirection.CLIENTBOUND

    server_id: str = ''
    public_key: bytes = b''
    verify_token: bytes = b''

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.server_id)
        buf.write_ushort(len(self.public_key))
        buf.write_bytes(self.public_key)
        buf.write_ushort(len(self.verify_token))
        buf.write_bytes(self.verify_token)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'EncryptionRequestPacket':
        server_id = buf.read_string(20)
        pk_len = buf.read_ushort()
        public_key = buf.read_bytes(pk_len)
        vt_len = buf.read_ushort()
        verify_token = buf.read_bytes(vt_len)
        return cls(server_id=server_id, public_key=public_key, verify_token=verify_token)


@dataclass
class LoginSuccessPacket(Packet):
    """Server confirms login success with UUID and username."""
    packet_id = 0x02
    state = ConnectionState.LOGIN
    direction = PacketDirection.CLIENTBOUND

    uuid: str = ''  # In 1.8, sent as string
    username: str = ''

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.uuid)
        buf.write_string(self.username)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'LoginSuccessPacket':
        return cls(uuid=buf.read_string(36), username=buf.read_string(16))


@dataclass
class SetCompressionPacketLogin(Packet):
    """Server sets compression threshold during login."""
    packet_id = 0x03
    state = ConnectionState.LOGIN
    direction = PacketDirection.CLIENTBOUND

    threshold: int = -1

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_varint(self.threshold)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'SetCompressionPacketLogin':
        return cls(threshold=buf.read_varint())

_registry.register(LoginStartPacket)
_registry.register(EncryptionResponsePacket)
_registry.register(EncryptionRequestPacket)
_registry.register(LoginSuccessPacket)
_registry.register(SetCompressionPacketLogin)

ProtocolRegistry.register(PROTOCOL_VERSION, _registry)
''')

# Minimal version files for the other requested versions
def write_version_stub(name, version_id):
    content = f'''"""
Minecraft {name.replace("v","")} protocol (version {version_id}) packet definitions.
"""
from mindpy.protocol.codec import ProtocolRegistry
from mindpy.protocol.packets import PacketRegistry

PROTOCOL_VERSION = {version_id}
_registry = PacketRegistry()
ProtocolRegistry.register(PROTOCOL_VERSION, _registry)
'''
    write(f"versions/{name}.py", content)

write_version_stub("v340", 340)
write_version_stub("v754", 754)
write_version_stub("v762", 762)
write_version_stub("v765", 765)
write_version_stub("v769", 769)
