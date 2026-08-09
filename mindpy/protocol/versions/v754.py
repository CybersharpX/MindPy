"""
Minecraft 1.16.5 protocol (version 754) packet definitions.

Key changes from 1.12.2:
- Block position format: X26 Z26 Y12 (was X26 Y12 Z26 in older versions)
- LoginSuccess sends UUID as 16 raw bytes (not string) — handled in decode
- PlayerPositionAndLook includes teleport_id (VarInt) for confirmation
- KeepAlive: clientbound=0x21, serverbound=0x10, both use int64
- JoinGame extensively expanded (world names, hashed seed, etc.)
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
from mindpy.protocol.versions.v340 import (
    ChatMessageClientboundPacket,
    ChatMessageServerboundPacket,
    ClientSettingsPacket,
    DisconnectLoginPacket,
    DisconnectPlayPacket,
    EncryptionRequestPacket,
    EncryptionResponsePacket,
    LoginStartPacket,
    RespawnPacket,
    SetCompressionPacketLogin,
    UpdateHealthPacket,
)

if TYPE_CHECKING:
    from mindpy.protocol.types import PacketBuffer

PROTOCOL_VERSION = 754
_registry = PacketRegistry()

# Re-register unchanged base packets
for _cls in [
    HandshakePacket,
    StatusRequestPacket,
    StatusResponsePacket,
    PingRequestPacket,
    PingResponsePacket,
    LoginStartPacket,
    EncryptionResponsePacket,
    EncryptionRequestPacket,
    SetCompressionPacketLogin,
    DisconnectLoginPacket,
    ClientSettingsPacket,
    ChatMessageClientboundPacket,
    ChatMessageServerboundPacket,
    UpdateHealthPacket,
    RespawnPacket,
    DisconnectPlayPacket,
]:
    _registry.register(_cls)


# --- 1.16.5 LoginSuccess: UUID sent as 16 raw bytes ---


@dataclass
class LoginSuccessPacket(Packet):
    """Login Success — UUID is 16 bytes in 1.16+."""

    packet_id = 0x02
    state = ConnectionState.LOGIN
    direction = PacketDirection.CLIENTBOUND

    uuid: str = ""
    username: str = ""

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        import uuid as uuid_mod

        buf.write_uuid(uuid_mod.UUID(self.uuid))
        buf.write_string(self.username)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> LoginSuccessPacket:
        uid = buf.read_uuid()
        username = buf.read_string(16)
        return cls(uuid=str(uid), username=username)


# --- KeepAlive: new packet IDs ---


@dataclass
class KeepAliveClientboundPacket(Packet):
    packet_id = 0x21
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
    packet_id = 0x10
    state = ConnectionState.PLAY
    direction = PacketDirection.SERVERBOUND

    keep_alive_id: int = 0

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_long(self.keep_alive_id)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> KeepAliveServerboundPacket:
        return cls(keep_alive_id=buf.read_long())


# --- PlayerPositionAndLook: includes teleport_id ---


@dataclass
class PlayerPositionAndLookClientboundPacket(Packet):
    packet_id = 0x34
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
class TeleportConfirmPacket(Packet):
    """Client must confirm forced teleport with the teleport_id."""

    packet_id = 0x00
    state = ConnectionState.PLAY
    direction = PacketDirection.SERVERBOUND

    teleport_id: int = 0

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_varint(self.teleport_id)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> TeleportConfirmPacket:
        return cls(teleport_id=buf.read_varint())


@dataclass
class PlayerPositionAndLookServerboundPacket(Packet):
    packet_id = 0x12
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


# --- JoinGame (1.16) ---


@dataclass
class JoinGamePacket(Packet):
    packet_id = 0x24
    state = ConnectionState.PLAY
    direction = PacketDirection.CLIENTBOUND

    entity_id: int = 0
    is_hardcore: bool = False
    game_mode: int = 0
    previous_game_mode: int = -1
    world_count: int = 1
    dimension_codec: bytes = b""  # NBT
    dimension: bytes = b""  # NBT
    world_name: str = "minecraft:overworld"
    hashed_seed: int = 0
    max_players: int = 20
    view_distance: int = 10
    reduced_debug: bool = False
    enable_respawn_screen: bool = True
    is_debug: bool = False
    is_flat: bool = False

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_int(self.entity_id)
        buf.write_bool(self.is_hardcore)
        buf.write_ubyte(self.game_mode)
        buf.write_byte(self.previous_game_mode)
        # Simplified: skip full NBT encoding
        buf.write_varint(1)
        buf.write_string(self.world_name)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> JoinGamePacket:
        entity_id = buf.read_int()
        is_hardcore = buf.read_bool()
        game_mode = buf.read_ubyte()
        prev_game_mode = buf.read_byte()
        # Skip complex fields — just capture entity_id and game_mode for now
        return cls(
            entity_id=entity_id,
            is_hardcore=is_hardcore,
            game_mode=game_mode,
            previous_game_mode=prev_game_mode,
        )


for _cls in [
    LoginSuccessPacket,
    KeepAliveClientboundPacket,
    KeepAliveServerboundPacket,
    PlayerPositionAndLookClientboundPacket,
    PlayerPositionAndLookServerboundPacket,
    TeleportConfirmPacket,
    JoinGamePacket,
]:
    _registry.register(_cls)

ProtocolRegistry.register(PROTOCOL_VERSION, _registry)
