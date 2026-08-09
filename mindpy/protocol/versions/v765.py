"""
Minecraft 1.20.4 protocol (version 765) packet definitions.

Key changes from 1.19.4:
- Configuration state introduced (between Login and Play)
- KeepAlive: clientbound=0x24, serverbound=0x15
- PlayerPositionAndLook: clientbound=0x3C
- JoinGame: clientbound=0x28
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from mindpy.protocol.codec import ProtocolRegistry
from mindpy.protocol.packets import Packet, PacketDirection, PacketRegistry
from mindpy.protocol.states import ConnectionState
from mindpy.protocol.types import PacketBuffer
from mindpy.protocol.versions.v762 import (
    LoginSuccessPacket, SetCompressionPacketLogin,
    EncryptionRequestPacket, EncryptionResponsePacket,
    DisconnectLoginPacket, ClientSettingsPacket,
    TeleportConfirmPacket, PlayerPositionAndLookServerboundPacket,
    UpdateHealthPacket, RespawnPacket, DisconnectPlayPacket,
    SystemChatMessagePacket,
)
from mindpy.protocol.versions.base import (
    HandshakePacket, StatusRequestPacket, StatusResponsePacket,
    PingRequestPacket, PingResponsePacket,
)

PROTOCOL_VERSION = 765
_registry = PacketRegistry()


@dataclass
class LoginStartPacket(Packet):
    """Login Start for 1.20+ - includes UUID for player profile."""
    packet_id = 0x00
    state = ConnectionState.LOGIN
    direction = PacketDirection.SERVERBOUND

    name: str = ''
    uuid: Optional[str] = None

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.name)
        # In offline mode, send empty UUID (all zeros)
        import uuid as uuid_mod
        if self.uuid:
            buf.write_uuid(uuid_mod.UUID(self.uuid))
        else:
            buf.write_uuid(uuid_mod.UUID('00000000-0000-0000-0000-000000000000'))

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'LoginStartPacket':
        name = buf.read_string()
        uuid = str(buf.read_uuid())
        return cls(name=name, uuid=uuid)


for _cls in [
    HandshakePacket, StatusRequestPacket, StatusResponsePacket,
    PingRequestPacket, PingResponsePacket,
    LoginStartPacket, EncryptionResponsePacket, EncryptionRequestPacket,
    LoginSuccessPacket, SetCompressionPacketLogin, DisconnectLoginPacket,
    ClientSettingsPacket, TeleportConfirmPacket,
    PlayerPositionAndLookServerboundPacket,
    UpdateHealthPacket, RespawnPacket, DisconnectPlayPacket,
    SystemChatMessagePacket,
]:
    _registry.register(_cls)


@dataclass
class KeepAliveClientboundPacket(Packet):
    packet_id = 0x24
    state = ConnectionState.PLAY
    direction = PacketDirection.CLIENTBOUND

    keep_alive_id: int = 0

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_long(self.keep_alive_id)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'KeepAliveClientboundPacket':
        return cls(keep_alive_id=buf.read_long())


@dataclass
class KeepAliveServerboundPacket(Packet):
    packet_id = 0x15
    state = ConnectionState.PLAY
    direction = PacketDirection.SERVERBOUND

    keep_alive_id: int = 0

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_long(self.keep_alive_id)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'KeepAliveServerboundPacket':
        return cls(keep_alive_id=buf.read_long())


@dataclass
class PlayerPositionAndLookClientboundPacket(Packet):
    packet_id = 0x3C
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
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'PlayerPositionAndLookClientboundPacket':
        return cls(
            x=buf.read_double(), y=buf.read_double(), z=buf.read_double(),
            yaw=buf.read_float(), pitch=buf.read_float(),
            flags=buf.read_byte(), teleport_id=buf.read_varint(),
        )


@dataclass
class JoinGamePacket(Packet):
    packet_id = 0x28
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
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'JoinGamePacket':
        return cls(
            entity_id=buf.read_int(),
            is_hardcore=buf.read_bool(),
            game_mode=buf.read_ubyte(),
            previous_game_mode=buf.read_byte(),
        )


# Finish client configuration (1.20.2+ Configuration state)
@dataclass
class FinishConfigurationPacket(Packet):
    """Client acknowledges configuration complete, transitions to Play."""
    packet_id = 0x02
    state = ConnectionState.CONFIGURATION
    direction = PacketDirection.SERVERBOUND

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        pass

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'FinishConfigurationPacket':
        return cls()


for _cls in [
    KeepAliveClientboundPacket, KeepAliveServerboundPacket,
    PlayerPositionAndLookClientboundPacket, JoinGamePacket,
    FinishConfigurationPacket,
]:
    _registry.register(_cls)

ProtocolRegistry.register(PROTOCOL_VERSION, _registry)
