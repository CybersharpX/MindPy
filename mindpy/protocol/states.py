"""
Minecraft connection states.
"""

from enum import Enum


class ConnectionState(Enum):
    """Minecraft protocol connection states."""

    HANDSHAKING = "handshaking"
    STATUS = "status"
    LOGIN = "login"
    PLAY = "play"
    CONFIGURATION = "configuration"  # 1.20.2+
    TRANSFER = "transfer"  # 1.20.5+
