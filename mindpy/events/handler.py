"""
Event handler decorator and utilities for MindPy.

Provides the @handler decorator for declarative event subscription.
"""

from collections.abc import Callable

from mindpy.events.event import EventPriority


def handler(event_type: str, priority: EventPriority = EventPriority.NORMAL) -> Callable:
    """
    Decorator to mark a function as an event handler.

    Args:
        event_type: The event type to listen for. Supports wildcards (e.g. 'player.*')
        priority: Handler priority

    Returns:
        Decorator function

    Example:
        @handler('player.chat')
        async def on_chat(event: Event) -> None:
            print(event.data)
    """

    def decorator(fn: Callable) -> Callable:
        if not hasattr(fn, "_mindpy_handlers"):
            fn._mindpy_handlers = []
        fn._mindpy_handlers.append((event_type, priority))
        fn.register_handlers = lambda bus: bus.subscribe(event_type, fn, priority)
        return fn

    return decorator
