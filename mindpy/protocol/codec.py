"""
Protocol version registry and codec selection.

Maps Minecraft protocol version numbers to packet registries.
Supports 1.8 (47) through 1.21+ (769+).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mindpy.protocol.packets import PacketRegistry


class ProtocolCodec:
    """
    A versioned packet codec.

    Each supported Minecraft version has a ProtocolCodec instance
    that knows all packets for that version.
    """

    def __init__(self, protocol_version: int, registry: PacketRegistry) -> None:
        self.protocol_version = protocol_version
        self.registry = registry


class ProtocolRegistry:
    """
    Registry of all supported Minecraft protocol versions.

    Uses a 'closest supported version <= requested' fallback strategy,
    so newer minor versions that are packet-compatible work automatically.
    """

    _instance: ProtocolRegistry | None = None
    _codecs: dict[int, ProtocolCodec] = {}

    @classmethod
    def register(cls, protocol_version: int, registry: PacketRegistry) -> None:
        """Register a packet registry for a protocol version."""
        cls._codecs[protocol_version] = ProtocolCodec(protocol_version, registry)

    @classmethod
    def get(cls, protocol_version: int) -> ProtocolCodec:
        """
        Get the codec for a protocol version.

        Falls back to the closest supported version <= requested.

        Args:
            protocol_version: Minecraft protocol version number

        Returns:
            ProtocolCodec for the best-matching version

        Raises:
            ValueError: If no supported version is <= requested
        """
        if protocol_version in cls._codecs:
            return cls._codecs[protocol_version]

        # Find closest supported version that is <= requested
        supported = sorted(v for v in cls._codecs if v <= protocol_version)
        if not supported:
            raise ValueError(
                f"No supported protocol version <= {protocol_version}. "
                f"Supported: {sorted(cls._codecs.keys())}"
            )
        return cls._codecs[supported[-1]]

    @classmethod
    def supported_versions(cls) -> list[int]:
        """Return sorted list of explicitly supported protocol versions."""
        return sorted(cls._codecs.keys())

    @classmethod
    def is_supported(cls, protocol_version: int) -> bool:
        """Check if a protocol version is supported (directly or via fallback)."""
        return any(v <= protocol_version for v in cls._codecs)
