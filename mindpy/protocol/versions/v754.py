"""
Minecraft 754 protocol (version 754) packet definitions.
"""
from mindpy.protocol.codec import ProtocolRegistry
from mindpy.protocol.packets import PacketRegistry

PROTOCOL_VERSION = 754
_registry = PacketRegistry()
ProtocolRegistry.register(PROTOCOL_VERSION, _registry)
