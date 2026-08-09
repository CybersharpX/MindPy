"""
Minecraft 1.19.4 protocol (version 762) packet definitions.

Key changes from 1.16.5:
- Chat system rework: chat messages now have signed components
- PlayerChat vs SystemChat distinction
- KeepAlive: clientbound=0x20, serverbound=0x11
- PlayerPositionAndLook: clientbound=0x39
- JoinGame: clientbound=0x23, adds portal_cooldown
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
from mindpy.protocol.versions.v754 import (
    ClientSettingsPacket,
    DisconnectLoginPacket,
    DisconnectPlayPacket,
    EncryptionRequestPacket,
    EncryptionResponsePacket,
    LoginSuccessPacket,
    PlayerPositionAndLookServerboundPacket,
    RespawnPacket,
    SetCompressionPacketLogin,
    TeleportConfirmPacket,
    UpdateHealthPacket,
)

if TYPE_CHECKING:
    from mindpy.protocol.types import PacketBuffer

PROTOCOL_VERSION = 762
_registry = PacketRegistry()


@dataclass
class LoginStartPacket(Packet):
    """Login Start for 1.19+ - includes signature for signed chat."""

    packet_id = 0x00
    state = ConnectionState.LOGIN
    direction = PacketDirection.SERVERBOUND

    name: str = ""
    signature: bytes | None = None

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.name)
        if self.signature:
            buf.write_bool(True)
            buf.write_varint(len(self.signature))
            buf.write_bytes(self.signature)
        else:
            buf.write_bool(False)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> LoginStartPacket:
        name = buf.read_string()
        has_sig = buf.read_bool()
        signature = None
        if has_sig:
            sig_len = buf.read_varint()
            signature = buf.read_bytes(sig_len)
        return cls(name=name, signature=signature)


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
    ClientSettingsPacket,
    TeleportConfirmPacket,
    PlayerPositionAndLookServerboundPacket,
    UpdateHealthPacket,
    RespawnPacket,
    DisconnectPlayPacket,
]:
    _registry.register(_cls)


@dataclass
class KeepAliveClientboundPacket(Packet):
    packet_id = 0x20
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
    packet_id = 0x11
    state = ConnectionState.PLAY
    direction = PacketDirection.SERVERBOUND

    keep_alive_id: int = 0

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_long(self.keep_alive_id)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> KeepAliveServerboundPacket:
        return cls(keep_alive_id=buf.read_long())


@dataclass
class PlayerPositionAndLookClientboundPacket(Packet):
    packet_id = 0x39
    state = ConnectionState.PLAY
    direction = PacketDirection.CLIENTBOUND

    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    yaw: float = 0.0
    pitch: float = 0.0
    flags: int = 0
    teleport_id: int = 0
    dismount_vehicle: bool = False

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_double(self.x)
        buf.write_double(self.y)
        buf.write_double(self.z)
        buf.write_float(self.yaw)
        buf.write_float(self.pitch)
        buf.write_byte(self.flags)
        buf.write_varint(self.teleport_id)
        buf.write_bool(self.dismount_vehicle)

    @classmethod
    def decode(
        cls, buf: PacketBuffer, protocol_version: int
    ) -> PlayerPositionAndLookClientboundPacket:
        return cls(
            x=buf.read_double(),
            y=buf.read_double(),
            z=buf.read_double(),
            yaw=buf.read_float(),
            pitch=buf.read_float(),
            flags=buf.read_byte(),
            teleport_id=buf.read_varint(),
            dismount_vehicle=buf.read_bool(),
        )


@dataclass
class SystemChatMessagePacket(Packet):
    """System chat message (1.19+)."""

    packet_id = 0x60
    state = ConnectionState.PLAY
    direction = PacketDirection.CLIENTBOUND

    content: str = ""
    overlay: bool = False

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.content)
        buf.write_bool(self.overlay)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> SystemChatMessagePacket:
        return cls(content=buf.read_string(), overlay=buf.read_bool())


@dataclass
class JoinGamePacket(Packet):
    packet_id = 0x23
    state = ConnectionState.PLAY
    direction = PacketDirection.CLIENTBOUND

    entity_id: int = 0
    is_hardcore: bool = False
    game_mode: int = 0
    previous_game_mode: int = -1

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_int(self.entity_id)
        buf.write_bool(self.is_hardcore)
        buf.write_ubyte(self.game_mode)
        buf.write_byte(self.previous_game_mode)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> JoinGamePacket:
        return cls(
            entity_id=buf.read_int(),
            is_hardcore=buf.read_bool(),
            game_mode=buf.read_ubyte(),
            previous_game_mode=buf.read_byte(),
        )


for _cls in [
    KeepAliveClientboundPacket,
    KeepAliveServerboundPacket,
    PlayerPositionAndLookClientboundPacket,
    SystemChatMessagePacket,
    JoinGamePacket,
]:
    _registry.register(_cls)

ProtocolRegistry.register(PROTOCOL_VERSION, _registry)
