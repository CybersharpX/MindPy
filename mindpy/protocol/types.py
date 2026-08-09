"""
Minecraft protocol primitive types.

Implements encoding/decoding of all primitive types used in the
Minecraft Java Edition protocol.
"""

from __future__ import annotations

import struct
import uuid
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import asyncio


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
                raise ValueError("VarInt: insufficient data")
            byte = data[offset + i]
            result |= (byte & VarInt.SEGMENT_BITS) << shift
            if not (byte & VarInt.CONTINUE_BIT):
                # Sign extend for values >= 2^31
                if result >= 0x80000000:
                    result -= 0x100000000
                return result, i + 1
            shift += 7
        raise ValueError("VarInt: too many bytes")

    @staticmethod
    async def read_async(reader: asyncio.StreamReader) -> int:
        """Read a VarInt from an async stream."""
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
        raise ValueError("VarInt: too many bytes")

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
                raise ValueError("VarLong: insufficient data")
            byte = data[offset + i]
            result |= (byte & VarLong.SEGMENT_BITS) << shift
            if not (byte & VarLong.CONTINUE_BIT):
                if result >= 0x8000000000000000:
                    result -= 0x10000000000000000
                return result, i + 1
            shift += 7
        raise ValueError("VarLong: too many bytes")


class PacketBuffer:
    """
    A readable/writable buffer for Minecraft packet data.

    Provides methods for reading and writing all Minecraft protocol types.
    """

    def __init__(self, data: bytes = b"") -> None:
        self._buffer = bytearray(data)
        self._pos = 0

    # --- Write methods ---

    def write_bytes(self, data: bytes) -> None:
        self._buffer.extend(data)

    def write_bool(self, value: bool) -> None:
        self._buffer.append(1 if value else 0)

    def write_byte(self, value: int) -> None:
        """Write signed byte."""
        self._buffer.extend(struct.pack(">b", value))

    def write_ubyte(self, value: int) -> None:
        """Write unsigned byte."""
        self._buffer.append(value & 0xFF)

    def write_short(self, value: int) -> None:
        self._buffer.extend(struct.pack(">h", value))

    def write_ushort(self, value: int) -> None:
        self._buffer.extend(struct.pack(">H", value))

    def write_int(self, value: int) -> None:
        self._buffer.extend(struct.pack(">i", value))

    def write_long(self, value: int) -> None:
        self._buffer.extend(struct.pack(">q", value))

    def write_float(self, value: float) -> None:
        self._buffer.extend(struct.pack(">f", value))

    def write_double(self, value: float) -> None:
        self._buffer.extend(struct.pack(">d", value))

    def write_varint(self, value: int) -> None:
        self._buffer.extend(VarInt.encode(value))

    def write_varlong(self, value: int) -> None:
        self._buffer.extend(VarLong.encode(value))

    def write_string(self, value: str, max_length: int = 32767) -> None:
        """Write a Minecraft-encoded UTF-8 string (VarInt length prefix)."""
        encoded = value.encode("utf-8")
        if len(encoded) > max_length * 3:
            raise ValueError(f"String too long: {len(encoded)} > {max_length * 3}")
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
            raise EOFError(f"Buffer underrun: need {length}, have {len(self._buffer) - self._pos}")
        data = bytes(self._buffer[self._pos : self._pos + length])
        self._pos += length
        return data

    def read_bool(self) -> bool:
        return self.read_ubyte() != 0

    def read_byte(self) -> int:
        return struct.unpack(">b", self.read_bytes(1))[0]

    def read_ubyte(self) -> int:
        return self.read_bytes(1)[0]

    def read_short(self) -> int:
        return struct.unpack(">h", self.read_bytes(2))[0]

    def read_ushort(self) -> int:
        return struct.unpack(">H", self.read_bytes(2))[0]

    def read_int(self) -> int:
        return struct.unpack(">i", self.read_bytes(4))[0]

    def read_long(self) -> int:
        return struct.unpack(">q", self.read_bytes(8))[0]

    def read_float(self) -> float:
        return struct.unpack(">f", self.read_bytes(4))[0]

    def read_double(self) -> float:
        return struct.unpack(">d", self.read_bytes(8))[0]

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
            raise ValueError(f"String too long: {length}")
        return self.read_bytes(length).decode("utf-8")

    def read_uuid(self) -> uuid.UUID:
        return uuid.UUID(bytes=self.read_bytes(16))

    def read_position(self, protocol_version: int = 754) -> tuple[int, int, int]:
        """Read a block position."""
        val = self.read_long()
        if protocol_version >= 234:  # 1.14+
            x = val >> 38
            z = val << 26 >> 38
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
        return bytes(self._buffer[self._pos :])

    def __len__(self) -> int:
        return len(self._buffer)
