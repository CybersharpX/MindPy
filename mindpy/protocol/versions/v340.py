"""
Minecraft 1.12.2 protocol (version 340) packet definitions.

Inherits all packets from v47 but overrides KeepAlive (long vs VarInt),
chat max length (256 → 256), and updates changed packet IDs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from mindpy.protocol.codec import ProtocolRegistry
from mindpy.protocol.packets import Packet, PacketDirection, PacketRegistry
from mindpy.protocol.states import ConnectionState
from mindpy.protocol.versions.base import (
    HandshakePacket,
    PingRequestPacket,
    PingResponsePacket,
    StatusRequestPacket,
    StatusResponsePacket,
)
from mindpy.protocol.versions.v47 import (
    ChatMessageClientboundPacket,
    ChatMessageServerboundPacket,
    DisconnectLoginPacket,
    DisconnectPlayPacket,
    EncryptionRequestPacket,
    EncryptionResponsePacket,
    JoinGamePacket,
    LoginStartPacket,
    LoginSuccessPacket,
    PlayerPositionAndLookClientboundPacket,
    PlayerPositionAndLookServerboundPacket,
    RespawnPacket,
    SetCompressionPacketLogin,
    UpdateHealthPacket,
)

if TYPE_CHECKING:
    from mindpy.protocol.types import PacketBuffer

PROTOCOL_VERSION = 340
_registry = PacketRegistry()

# Re-register unchanged packets
for _cls in [
    HandshakePacket,
    StatusRequestPacket,
    StatusResponsePacket,
    PingRequestPacket,
    PingResponsePacket,
    LoginStartPacket,
    EncryptionResponsePacket,
    EncryptionRequestPacket,
    LoginSuccessPacket,
    SetCompressionPacketLogin,
    DisconnectLoginPacket,
    JoinGamePacket,
    ChatMessageClientboundPacket,
    ChatMessageServerboundPacket,
    PlayerPositionAndLookClientboundPacket,
    PlayerPositionAndLookServerboundPacket,
    UpdateHealthPacket,
    RespawnPacket,
    DisconnectPlayPacket,
]:
    _registry.register(_cls)


# --- 1.12.2 OVERRIDES ---
# KeepAlive uses int64 (long) not VarInt, and packet IDs changed.


@dataclass
class KeepAliveClientboundPacket(Packet):
    """Server keepalive — 1.12.2 uses long ID."""

    packet_id = 0x1F
    state = ConnectionState.PLAY
    direction = PacketDirection.CLIENTBOUND

    keep_alive_id: int = 0

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_long(self.keep_alive_id)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> KeepAliveClientboundPacket:
        return cls(keep_alive_id=buf.read_long())


@dataclass
class KeepAliveServerboundPacket(Packet):
    """Client keepalive response — 1.12.2 uses long ID."""

    packet_id = 0x0B
    state = ConnectionState.PLAY
    direction = PacketDirection.SERVERBOUND

    keep_alive_id: int = 0

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_long(self.keep_alive_id)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> KeepAliveServerboundPacket:
        return cls(keep_alive_id=buf.read_long())


@dataclass
class ClientSettingsPacket(Packet):
    """Client configuration: locale, view distance, chat mode."""

    packet_id = 0x04
    state = ConnectionState.PLAY
    direction = PacketDirection.SERVERBOUND

    locale: str = "en_US"
    view_distance: int = 10
    chat_mode: int = 0
    chat_colors: bool = True
    displayed_skin_parts: int = 127
    main_hand: int = 1

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.locale, 16)
        buf.write_byte(self.view_distance)
        buf.write_varint(self.chat_mode)
        buf.write_bool(self.chat_colors)
        buf.write_ubyte(self.displayed_skin_parts)
        buf.write_varint(self.main_hand)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> ClientSettingsPacket:
        return cls()  # Serverbound only


_registry.register(KeepAliveClientboundPacket)
_registry.register(KeepAliveServerboundPacket)
_registry.register(ClientSettingsPacket)

ProtocolRegistry.register(PROTOCOL_VERSION, _registry)
