"""
Minecraft 340 protocol (version 340) packet definitions.
"""
from mindpy.protocol.codec import ProtocolRegistry
from mindpy.protocol.packets import PacketRegistry

PROTOCOL_VERSION = 340
_registry = PacketRegistry()
ProtocolRegistry.register(PROTOCOL_VERSION, _registry)
