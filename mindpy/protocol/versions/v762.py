"""
Minecraft 762 protocol (version 762) packet definitions.
"""
from mindpy.protocol.codec import ProtocolRegistry
from mindpy.protocol.packets import PacketRegistry

PROTOCOL_VERSION = 762
_registry = PacketRegistry()
ProtocolRegistry.register(PROTOCOL_VERSION, _registry)
