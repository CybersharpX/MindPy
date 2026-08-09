"""
Shared/base packet definitions used across multiple protocol versions.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from mindpy.protocol.packets import Packet, PacketDirection
from mindpy.protocol.states import ConnectionState

if TYPE_CHECKING:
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
    server_address: str = ""
    server_port: int = 25565
    next_state: int = 2  # 1=Status, 2=Login

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_varint(self.protocol_version)
        buf.write_string(self.server_address)
        buf.write_ushort(self.server_port)
        buf.write_varint(self.next_state)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> HandshakePacket:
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
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> StatusRequestPacket:
        return cls()


@dataclass
class StatusResponsePacket(Packet):
    packet_id = 0x00
    state = ConnectionState.STATUS
    direction = PacketDirection.CLIENTBOUND

    json_response: str = ""

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.json_response)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> StatusResponsePacket:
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
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> PingRequestPacket:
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
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> PingResponsePacket:
        return cls(payload=buf.read_long())
