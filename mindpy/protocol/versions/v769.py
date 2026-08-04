"""
Minecraft 769 protocol (version 769) packet definitions.
"""
from mindpy.protocol.codec import ProtocolRegistry
from mindpy.protocol.packets import PacketRegistry

PROTOCOL_VERSION = 769
_registry = PacketRegistry()
ProtocolRegistry.register(PROTOCOL_VERSION, _registry)
