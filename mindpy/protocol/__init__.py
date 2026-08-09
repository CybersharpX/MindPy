"""
MindPy Minecraft Protocol Layer.

Asyncio-native implementation of the Minecraft Java Edition protocol.
Supports protocol versions 47 (1.8) through 769 (1.21+).
"""

import mindpy.protocol.versions as _versions  # noqa: F401
from mindpy.protocol.auth import AuthProfile, MicrosoftAuth
from mindpy.protocol.codec import ProtocolRegistry
from mindpy.protocol.connection import MinecraftConnection
from mindpy.protocol.login import OnlineModeRequiredError
from mindpy.protocol.packets import Packet, PacketDirection
from mindpy.protocol.states import ConnectionState
from mindpy.protocol.types import PacketBuffer, VarInt

__all__ = [
    "MinecraftConnection",
    "ConnectionState",
    "Packet",
    "PacketDirection",
    "MicrosoftAuth",
    "AuthProfile",
    "ProtocolRegistry",
    "OnlineModeRequiredError",
    "VarInt",
    "PacketBuffer",
]
