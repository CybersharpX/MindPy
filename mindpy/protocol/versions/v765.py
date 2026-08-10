"""
Minecraft 1.20.4 protocol (version 765) packet definitions.

Key changes from 1.19.4:
- Configuration state introduced (between Login and Play)
- KeepAlive: clientbound=0x24, serverbound=0x15
- SynchronizePlayerPosition: clientbound=0x3E
- Login/JoinGame: clientbound=0x29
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
from mindpy.protocol.versions.v762 import (
    ClientSettingsPacket,
    DisconnectLoginPacket,
    EncryptionRequestPacket,
    EncryptionResponsePacket,
    LoginSuccessPacket,
    SetCompressionPacketLogin,
    TeleportConfirmPacket,
)

if TYPE_CHECKING:
    from mindpy.protocol.types import PacketBuffer

PROTOCOL_VERSION = 765
_registry = PacketRegistry()


@dataclass
class LoginStartPacket(Packet):
    """Login Start for 1.20+ - includes UUID for player profile."""

    packet_id = 0x00
    state = ConnectionState.LOGIN
    direction = PacketDirection.SERVERBOUND

    name: str = ""
    uuid: str | None = None

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.name)
        # In offline mode, send empty UUID (all zeros)
        import uuid as uuid_mod

        if self.uuid:
            buf.write_uuid(uuid_mod.UUID(self.uuid))
        else:
            buf.write_uuid(uuid_mod.UUID("00000000-0000-0000-0000-000000000000"))

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> LoginStartPacket:
        name = buf.read_string()
        uuid = str(buf.read_uuid())
        return cls(name=name, uuid=uuid)


@dataclass
class LoginAcknowledgedPacket(Packet):
    """Acknowledge Login Success and move into Configuration state."""

    packet_id = 0x03
    state = ConnectionState.LOGIN
    direction = PacketDirection.SERVERBOUND

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        return

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> LoginAcknowledgedPacket:
        return cls()


@dataclass
class ClientInformationConfigurationPacket(Packet):
    """Client information sent during the 1.20.2+ Configuration state."""

    packet_id = 0x00
    state = ConnectionState.CONFIGURATION
    direction = PacketDirection.SERVERBOUND

    locale: str = "en_US"
    view_distance: int = 10
    chat_mode: int = 0
    chat_colors: bool = True
    displayed_skin_parts: int = 127
    main_hand: int = 1
    enable_text_filtering: bool = False
    allow_server_listings: bool = True

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.locale, 16)
        buf.write_byte(self.view_distance)
        buf.write_varint(self.chat_mode)
        buf.write_bool(self.chat_colors)
        buf.write_ubyte(self.displayed_skin_parts)
        buf.write_varint(self.main_hand)
        buf.write_bool(self.enable_text_filtering)
        buf.write_bool(self.allow_server_listings)

    @classmethod
    def decode(
        cls, buf: PacketBuffer, protocol_version: int
    ) -> ClientInformationConfigurationPacket:
        return cls()


@dataclass
class PlayerPositionAndLookServerboundPacket(Packet):
    """Client reports its accepted feet position and look in 1.20.4."""

    packet_id = 0x18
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
    PlayerPositionAndLookServerboundPacket,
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
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> KeepAliveClientboundPacket:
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
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> KeepAliveServerboundPacket:
        return cls(keep_alive_id=buf.read_long())


@dataclass
class PlayerPositionAndLookClientboundPacket(Packet):
    packet_id = 0x3E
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
    packet_id = 0x29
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


@dataclass
class DisconnectPlayPacket(Packet):
    packet_id = 0x1B
    state = ConnectionState.PLAY
    direction = PacketDirection.CLIENTBOUND

    reason: str = ""

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.reason)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> DisconnectPlayPacket:
        return cls(reason=buf.read_string())


@dataclass
class UpdateHealthPacket(Packet):
    packet_id = 0x5B
    state = ConnectionState.PLAY
    direction = PacketDirection.CLIENTBOUND

    health: float = 20.0
    food: int = 20
    food_saturation: float = 5.0

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_float(self.health)
        buf.write_varint(self.food)
        buf.write_float(self.food_saturation)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> UpdateHealthPacket:
        return cls(
            health=buf.read_float(),
            food=buf.read_varint(),
            food_saturation=buf.read_float(),
        )


@dataclass
class RespawnPacket(Packet):
    packet_id = 0x45
    state = ConnectionState.PLAY
    direction = PacketDirection.CLIENTBOUND

    game_mode: int = 0
    previous_game_mode: int = -1

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_ubyte(self.game_mode)
        buf.write_byte(self.previous_game_mode)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> RespawnPacket:
        # The modern respawn packet has several registry/NBT-heavy fields before
        # game mode. Keep this packet registered for handler discovery, but avoid
        # partial parsing until full registry codecs exist.
        return cls()


@dataclass
class SystemChatMessagePacket(Packet):
    packet_id = 0x69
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


# Finish client configuration (1.20.2+ Configuration state)
@dataclass
class FinishConfigurationPacket(Packet):
    """Client acknowledges configuration complete, transitions to Play."""

    packet_id = 0x02
    state = ConnectionState.CONFIGURATION
    direction = PacketDirection.SERVERBOUND

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        return

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> FinishConfigurationPacket:
        return cls()


@dataclass
class FinishConfigurationClientboundPacket(Packet):
    """Server signals that Configuration is complete."""

    packet_id = 0x02
    state = ConnectionState.CONFIGURATION
    direction = PacketDirection.CLIENTBOUND

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        return

    @classmethod
    def decode(
        cls, buf: PacketBuffer, protocol_version: int
    ) -> FinishConfigurationClientboundPacket:
        return cls()


@dataclass
class ConfigurationKeepAliveClientboundPacket(Packet):
    packet_id = 0x03
    state = ConnectionState.CONFIGURATION
    direction = PacketDirection.CLIENTBOUND

    keep_alive_id: int = 0

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_long(self.keep_alive_id)

    @classmethod
    def decode(
        cls, buf: PacketBuffer, protocol_version: int
    ) -> ConfigurationKeepAliveClientboundPacket:
        return cls(keep_alive_id=buf.read_long())


@dataclass
class ConfigurationKeepAliveServerboundPacket(Packet):
    packet_id = 0x03
    state = ConnectionState.CONFIGURATION
    direction = PacketDirection.SERVERBOUND

    keep_alive_id: int = 0

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_long(self.keep_alive_id)

    @classmethod
    def decode(
        cls, buf: PacketBuffer, protocol_version: int
    ) -> ConfigurationKeepAliveServerboundPacket:
        return cls(keep_alive_id=buf.read_long())


@dataclass
class ConfigurationPongPacket(Packet):
    packet_id = 0x04
    state = ConnectionState.CONFIGURATION
    direction = PacketDirection.SERVERBOUND

    payload: int = 0

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_int(self.payload)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> ConfigurationPongPacket:
        return cls(payload=buf.read_int())


for _cls in [
    KeepAliveClientboundPacket,
    KeepAliveServerboundPacket,
    PlayerPositionAndLookClientboundPacket,
    JoinGamePacket,
    DisconnectPlayPacket,
    UpdateHealthPacket,
    RespawnPacket,
    SystemChatMessagePacket,
    ClientInformationConfigurationPacket,
    FinishConfigurationClientboundPacket,
    FinishConfigurationPacket,
    ConfigurationKeepAliveClientboundPacket,
    ConfigurationKeepAliveServerboundPacket,
    ConfigurationPongPacket,
]:
    _registry.register(_cls)

ProtocolRegistry.register(764, _registry)
ProtocolRegistry.register(PROTOCOL_VERSION, _registry)
