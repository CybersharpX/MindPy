"""
MindPy - A Python AI framework for controlling Minecraft bots.

Provides a comprehensive async-first framework for building intelligent
Minecraft bots with a clean, modular architecture.
"""

__version__ = "0.2.1"
__author__ = "MindPy Contributors"
__license__ = "MIT"

from mindpy.bot.bot import Bot, BotState
from mindpy.config import Config
from mindpy.events import Event, EventBus
from mindpy.events.bus import SubscriptionToken
from mindpy.events.event import EventPriority, EventTypes
from mindpy.events.handler import handler
from mindpy.plugins import Plugin, PluginManager

# Import exceptions
from mindpy.exceptions import (
    ActionError,
    AuthenticationError,
    BlockNotFound,
    CombatError,
    ConnectionError,
    ContainerError,
    CraftingError,
    EntityNotFound,
    InteractionError,
    InventoryError,
    MindPyError,
    NavigationError,
    OperationCancelled,
    PathNotFound,
    PluginError,
    ProtocolError,
    StateError,
    TaskError,
    TimeoutError,
)

__all__ = [
    "__version__",
    "__author__",
    "__license__",
    # Core
    "Bot",
    "BotState",
    # Events
    "EventBus",
    "Event",
    "EventTypes",
    "EventPriority",
    "SubscriptionToken",
    "handler",
    # Config & plugins
    "Config",
    "Plugin",
    "PluginManager",
    # Exceptions
    "MindPyError",
    "ConnectionError",
    "ProtocolError",
    "AuthenticationError",
    "NavigationError",
    "PathNotFound",
    "ActionError",
    "InventoryError",
    "CraftingError",
    "InteractionError",
    "EntityNotFound",
    "BlockNotFound",
    "OperationCancelled",
    "ContainerError",
    "CombatError",
    "TaskError",
    "PluginError",
    "StateError",
    "TimeoutError",
]
