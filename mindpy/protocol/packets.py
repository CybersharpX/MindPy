"""
Base packet classes and packet registry for the Minecraft protocol.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar, Dict, Optional, Tuple, Type

from mindpy.protocol.types import PacketBuffer
from mindpy.protocol.states import ConnectionState


class PacketDirection(Enum):
    """Direction of a packet."""
    SERVERBOUND = 'serverbound'  # Client -> Server
    CLIENTBOUND = 'clientbound'  # Server -> Client


class Packet(ABC):
    """
    Base class for all Minecraft protocol packets.

    Each concrete packet class must define:
    - packet_id: The protocol packet ID
    - state: Which ConnectionState this packet belongs to
    - direction: SERVERBOUND or CLIENTBOUND
    """

    packet_id: ClassVar[int]
    state: ClassVar[ConnectionState]
    direction: ClassVar[PacketDirection]

    @abstractmethod
    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        """Encode packet fields into the buffer."""
        ...

    @classmethod
    @abstractmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'Packet':
        """Decode packet fields from the buffer."""
        ...

    def to_bytes(self, protocol_version: int) -> bytes:
        """Encode packet to bytes including packet ID prefix."""
        body = PacketBuffer()
        body.write_varint(self.packet_id)
        self.encode(body, protocol_version)
        return body.to_bytes()


class PacketRegistry:
    """
    Registry mapping (state, direction, packet_id) to packet classes.

    Each ProtocolCodec registers its packets here.
    """

    def __init__(self) -> None:
        # (state, direction, packet_id) -> Packet class
        self._registry: Dict[Tuple[ConnectionState, PacketDirection, int], Type[Packet]] = {}

    def register(self, cls: Type[Packet]) -> Type[Packet]:
        """
        Register a packet class.

        Can be used as a decorator or called directly.
        """
        key = (cls.state, cls.direction, cls.packet_id)
        self._registry[key] = cls
        return cls

    def get(
        self,
        state: ConnectionState,
        direction: PacketDirection,
        packet_id: int,
    ) -> Optional[Type[Packet]]:
        """Look up a packet class."""
        return self._registry.get((state, direction, packet_id))

    def decode_packet(
        self,
        state: ConnectionState,
        direction: PacketDirection,
        packet_id: int,
        buf: PacketBuffer,
        protocol_version: int,
    ) -> Optional[Packet]:
        """Decode a raw packet into a typed Packet object."""
        cls = self.get(state, direction, packet_id)
        if cls is None:
            return None
        return cls.decode(buf, protocol_version)
