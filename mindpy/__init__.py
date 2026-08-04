"""
MindPy - A Python AI framework for controlling Minecraft bots.

Provides a comprehensive async-first framework for building intelligent
Minecraft bots with a clean, modular architecture.
"""

__version__ = "0.2.0"
__author__ = "MindPy Contributors"
__license__ = "MIT"

from mindpy.bot.bot import Bot, BotState
from mindpy.events import EventBus, Event
from mindpy.events.event import EventTypes, EventPriority
from mindpy.events.bus import SubscriptionToken
from mindpy.events.handler import handler
from mindpy.config import Config
from mindpy.plugins import Plugin, PluginManager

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
]
