"""
Minecraft 1.8 protocol (version 47) packet definitions.

Registers packets for protocol version 47.
Includes all Login and core Play-state packets that subsequent
version modules import and optionally override.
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

if TYPE_CHECKING:
    from mindpy.protocol.types import PacketBuffer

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

    name: str = ""

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.name, 16)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> LoginStartPacket:
        return cls(name=buf.read_string(16))


@dataclass
class EncryptionResponsePacket(Packet):
    """Client response to encryption request -- contains encrypted shared secret."""

    packet_id = 0x01
    state = ConnectionState.LOGIN
    direction = PacketDirection.SERVERBOUND

    shared_secret: bytes = b""
    verify_token: bytes = b""

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_ushort(len(self.shared_secret))
        buf.write_bytes(self.shared_secret)
        buf.write_ushort(len(self.verify_token))
        buf.write_bytes(self.verify_token)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> EncryptionResponsePacket:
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

    server_id: str = ""
    public_key: bytes = b""
    verify_token: bytes = b""

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.server_id)
        buf.write_ushort(len(self.public_key))
        buf.write_bytes(self.public_key)
        buf.write_ushort(len(self.verify_token))
        buf.write_bytes(self.verify_token)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> EncryptionRequestPacket:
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

    uuid: str = ""  # In 1.8, sent as string
    username: str = ""

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.uuid)
        buf.write_string(self.username)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> LoginSuccessPacket:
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
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> SetCompressionPacketLogin:
        return cls(threshold=buf.read_varint())


@dataclass
class DisconnectLoginPacket(Packet):
    """Server kicks client during login phase."""

    packet_id = 0x00
    state = ConnectionState.LOGIN
    direction = PacketDirection.CLIENTBOUND

    reason: str = ""

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.reason)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> DisconnectLoginPacket:
        return cls(reason=buf.read_string())


# ============================================================================
# PLAY (Clientbound) — 1.8
# ============================================================================


@dataclass
class JoinGamePacket(Packet):
    """Server sends join game info on first load into world."""

    packet_id = 0x01
    state = ConnectionState.PLAY
    direction = PacketDirection.CLIENTBOUND

    entity_id: int = 0
    game_mode: int = 0
    dimension: int = 0
    difficulty: int = 0
    max_players: int = 20
    level_type: str = "default"
    reduced_debug_info: bool = False
    is_hardcore: bool = False

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_int(self.entity_id)
        buf.write_ubyte(self.game_mode | (0x08 if self.is_hardcore else 0))
        buf.write_byte(self.dimension)
        buf.write_ubyte(self.difficulty)
        buf.write_ubyte(self.max_players)
        buf.write_string(self.level_type)
        buf.write_bool(self.reduced_debug_info)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> JoinGamePacket:
        entity_id = buf.read_int()
        gm_raw = buf.read_ubyte()
        is_hardcore = bool(gm_raw & 0x08)
        game_mode = gm_raw & ~0x08
        dimension = buf.read_byte()
        difficulty = buf.read_ubyte()
        max_players = buf.read_ubyte()
        level_type = buf.read_string(16)
        reduced_debug = buf.read_bool()
        return cls(
            entity_id=entity_id,
            game_mode=game_mode,
            dimension=dimension,
            difficulty=difficulty,
            max_players=max_players,
            level_type=level_type,
            reduced_debug_info=reduced_debug,
            is_hardcore=is_hardcore,
        )


@dataclass
class ChatMessageClientboundPacket(Packet):
    """Server sends a chat message to client."""

    packet_id = 0x02
    state = ConnectionState.PLAY
    direction = PacketDirection.CLIENTBOUND

    json_data: str = ""
    position: int = 0  # 0=chat, 1=system, 2=game info

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.json_data, 32767)
        buf.write_byte(self.position)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> ChatMessageClientboundPacket:
        return cls(json_data=buf.read_string(32767), position=buf.read_byte())


@dataclass
class DisconnectPlayPacket(Packet):
    """Server kicks client during play phase."""

    packet_id = 0x40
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
    """Server updates player health/hunger/saturation."""

    packet_id = 0x06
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
    """Server sends respawn info when player changes dimension or respawns."""

    packet_id = 0x07
    state = ConnectionState.PLAY
    direction = PacketDirection.CLIENTBOUND

    dimension: int = 0
    difficulty: int = 0
    game_mode: int = 0
    level_type: str = "default"

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_int(self.dimension)
        buf.write_ubyte(self.difficulty)
        buf.write_ubyte(self.game_mode)
        buf.write_string(self.level_type)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> RespawnPacket:
        return cls(
            dimension=buf.read_int(),
            difficulty=buf.read_ubyte(),
            game_mode=buf.read_ubyte(),
            level_type=buf.read_string(16),
        )


@dataclass
class PlayerPositionAndLookClientboundPacket(Packet):
    """Server corrects player position/look."""

    packet_id = 0x08
    state = ConnectionState.PLAY
    direction = PacketDirection.CLIENTBOUND

    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    yaw: float = 0.0
    pitch: float = 0.0
    flags: int = 0
    # 1.8 has no teleport_id; added for API consistency
    teleport_id: int = -1

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_double(self.x)
        buf.write_double(self.y)
        buf.write_double(self.z)
        buf.write_float(self.yaw)
        buf.write_float(self.pitch)
        buf.write_byte(self.flags)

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
        )


# ============================================================================
# PLAY (Serverbound) — 1.8
# ============================================================================


@dataclass
class ChatMessageServerboundPacket(Packet):
    """Client sends a chat message."""

    packet_id = 0x01
    state = ConnectionState.PLAY
    direction = PacketDirection.SERVERBOUND

    message: str = ""

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_string(self.message, 100)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> ChatMessageServerboundPacket:
        return cls(message=buf.read_string(100))


@dataclass
class PlayerPositionAndLookServerboundPacket(Packet):
    """Client reports its position and look."""

    packet_id = 0x06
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
class KeepAliveClientboundPacket(Packet):
    """Server keepalive — 1.8 uses VarInt ID."""

    packet_id = 0x00
    state = ConnectionState.PLAY
    direction = PacketDirection.CLIENTBOUND

    keep_alive_id: int = 0

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_varint(self.keep_alive_id)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> KeepAliveClientboundPacket:
        return cls(keep_alive_id=buf.read_varint())


@dataclass
class KeepAliveServerboundPacket(Packet):
    """Client keepalive response — 1.8 uses VarInt ID."""

    packet_id = 0x00
    state = ConnectionState.PLAY
    direction = PacketDirection.SERVERBOUND

    keep_alive_id: int = 0

    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        buf.write_varint(self.keep_alive_id)

    @classmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> KeepAliveServerboundPacket:
        return cls(keep_alive_id=buf.read_varint())


# Register all packets
for _cls in [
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
    KeepAliveClientboundPacket,
    KeepAliveServerboundPacket,
]:
    _registry.register(_cls)

ProtocolRegistry.register(PROTOCOL_VERSION, _registry)
