"""
Minecraft 1.21+ protocol (version 769) packet definitions.

Key changes from 1.20.4:
- KeepAlive: clientbound=0x26, serverbound=0x18
- PlayerPositionAndLook: clientbound=0x40
- JoinGame: clientbound=0x2B
- Various packet ID shifts due to new packets being inserted

This version also covers 1.21.1+ (same protocol 769) and
serves as the fallback for any future 1.21.x patches.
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
from mindpy.protocol.versions.v765 import (
    ClientInformationConfigurationPacket,
    ClientSettingsPacket,
    ConfigurationKeepAliveClientboundPacket,
    ConfigurationKeepAliveServerboundPacket,
    ConfigurationPongPacket,
    DisconnectLoginPacket,
    DisconnectPlayPacket,
    EncryptionRequestPacket,
    EncryptionResponsePacket,
    FinishConfigurationClientboundPacket,
    FinishConfigurationPacket,
    LoginAcknowledgedPacket,
    LoginStartPacket,
    LoginSuccessPacket,
    RespawnPacket,
    SetCompressionPacketLogin,
    SystemChatMessagePacket,
    TeleportConfirmPacket,
    UpdateHealthPacket,
)

if TYPE_CHECKING:
    from mindpy.protocol.types import PacketBuffer

PROTOCOL_VERSION = 769
_registry = PacketRegistry()

for _cls in [
    HandshakePacket,
    StatusRequestPacket,
    StatusResponsePacket,
    PingRequestPacket,
    PingResponsePacket,
    LoginStartPacket,
    LoginAcknowledgedPacket,
    EncryptionResponsePacket,
    EncryptionRequestPacket,
    LoginSuccessPacket,
    SetCompressionPacketLogin,
    DisconnectLoginPacket,
    ClientSettingsPacket,
    TeleportConfirmPacket,
    UpdateHealthPacket,
    RespawnPacket,
    DisconnectPlayPacket,
    SystemChatMessagePacket,
    ClientInformationConfigurationPacket,
    FinishConfigurationClientboundPacket,
    FinishConfigurationPacket,
    ConfigurationKeepAliveClientboundPacket,
    ConfigurationKeepAliveServerboundPacket,
    ConfigurationPongPacket,
]:
    _registry.register(_cls)


@dataclass
class KeepAliveClientboundPacket(Packet):
    packet_id = 0x26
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
    packet_id = 0x18
    state = ConnectionState.PLAY
    direction = PacketDirection.SERVERBOUND

    keep_alive_id: int = 0

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_long(self.keep_alive_id)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> KeepAliveServerboundPacket:
        return cls(keep_alive_id=buf.read_long())


@dataclass
class PlayerPositionAndLookServerboundPacket(Packet):
    packet_id = 0x1B
    state = ConnectionState.PLAY
    direction = PacketDirection.SERVERBOUND

    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    yaw: float = 0.0
    pitch: float = 0.0
    on_ground: bool = True

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_double(self.x)
        buf.write_double(self.y)
        buf.write_double(self.z)
        buf.write_float(self.yaw)
        buf.write_float(self.pitch)
        buf.write_bool(self.on_ground)

    @classmethod
    def decode(
        cls, buf: PacketBuffer, protocol_version: int
    ) -> PlayerPositionAndLookServerboundPacket:
        return cls(
            x=buf.read_double(),
            y=buf.read_double(),
            z=buf.read_double(),
            yaw=buf.read_float(),
            pitch=buf.read_float(),
            on_ground=buf.read_bool(),
        )


@dataclass
class PlayerPositionAndLookClientboundPacket(Packet):
    packet_id = 0x40
    state = ConnectionState.PLAY
    direction = PacketDirection.CLIENTBOUND

    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    yaw: float = 0.0
    pitch: float = 0.0
    flags: int = 0
    teleport_id: int = 0

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_double(self.x)
        buf.write_double(self.y)
        buf.write_double(self.z)
        buf.write_float(self.yaw)
        buf.write_float(self.pitch)
        buf.write_byte(self.flags)
        buf.write_varint(self.teleport_id)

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
        )


@dataclass
class JoinGamePacket(Packet):
    packet_id = 0x2B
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
    PlayerPositionAndLookServerboundPacket,
    PlayerPositionAndLookClientboundPacket,
    JoinGamePacket,
]:
    _registry.register(_cls)

# Register as primary AND as forward-compat fallback for 1.21.x patches
ProtocolRegistry.register(PROTOCOL_VERSION, _registry)
