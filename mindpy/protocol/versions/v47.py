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
