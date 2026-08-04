"""
Minecraft 765 protocol (version 765) packet definitions.
"""
from mindpy.protocol.codec import ProtocolRegistry
from mindpy.protocol.packets import PacketRegistry

PROTOCOL_VERSION = 765
_registry = PacketRegistry()
ProtocolRegistry.register(PROTOCOL_VERSION, _registry)
