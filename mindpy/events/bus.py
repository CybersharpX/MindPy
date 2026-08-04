"""
Event bus implementation for MindPy.

Provides a central event bus for all communication between components.
"""

import asyncio
import fnmatch
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Any

from mindpy.events.event import Event, EventPriority
from mindpy.logging import get_logger


@dataclass
class HandlerEntry:
    """A registered event handler with its priority."""
    fn: Callable[[Event], Any]
    priority: EventPriority = EventPriority.NORMAL
    event_type: str = "*"

    def __lt__(self, other: 'HandlerEntry') -> bool:
        return self.priority.value < other.priority.value


class SubscriptionToken:
    """
    Token returned by EventBus.subscribe().

    Can be used to unsubscribe via .cancel() or as a context manager.
    """

    def __init__(self, bus: 'EventBus', event_type: str, fn: Callable) -> None:
        self._bus = bus
        self._event_type = event_type
        self._fn = fn
        self._cancelled = False

    def cancel(self) -> None:
        """Unsubscribe the handler."""
        if not self._cancelled:
            self._bus.unsubscribe(self._event_type, self._fn)
            self._cancelled = True

    def __enter__(self) -> 'SubscriptionToken':
        return self

    def __exit__(self, *_: Any) -> None:
        self.cancel()


class EventBus:
    """
    Central event bus for all communication in MindPy.

    The event bus follows a publish-subscribe pattern and allows
    components to communicate without direct dependencies.

    Supports:
    - Typed subscriptions: subscribe('player.chat', handler)
    - Wildcard subscriptions: subscribe('player.*', handler)
    - Priority-ordered dispatch: CRITICAL > HIGH > NORMAL > LOW
    - Context-manager unsubscription via SubscriptionToken
    - Async and sync handlers
    """

    def __init__(self) -> None:
        """Initialize the event bus."""
        # Typed handlers: event_type -> sorted list of HandlerEntry
        self._handlers: Dict[str, List[HandlerEntry]] = defaultdict(list)
        # Wildcard handlers (patterns containing '*' or '?')
        self._wildcard_handlers: List[HandlerEntry] = []
        self._event_queue: Optional[asyncio.Queue[Event]] = None
        self._running = False
        self._worker_task: Optional[asyncio.Task] = None
        self._lock = asyncio.Lock()
        self._logger = get_logger(__name__)

    def subscribe(
        self,
        event_type: str,
        handler: Callable[[Event], Any],
        priority: EventPriority = EventPriority.NORMAL,
    ) -> SubscriptionToken:
        """
        Subscribe to events of a specific type.

        Args:
            event_type: The type of event to subscribe to. Supports
                        wildcards, e.g. 'player.*' matches 'player.chat'.
            handler: The callback function to handle the event.
                     Can be async or sync.
            priority: Handler priority (default: NORMAL).

        Returns:
            SubscriptionToken that can cancel the subscription.
        """
        entry = HandlerEntry(fn=handler, priority=priority, event_type=event_type)
        is_wildcard = '*' in event_type or '?' in event_type

        if is_wildcard:
            self._wildcard_handlers.append(entry)
            self._wildcard_handlers.sort(key=lambda e: e.priority.value)
        else:
            self._handlers[event_type].append(entry)
            self._handlers[event_type].sort(key=lambda e: e.priority.value)

        return SubscriptionToken(self, event_type, handler)

    def subscribe_wildcard(
        self,
        handler: Callable[[Event], Any],
        priority: EventPriority = EventPriority.NORMAL,
    ) -> SubscriptionToken:
        """
        Subscribe to ALL events.

        Args:
            handler: The callback function to handle all events.
            priority: Handler priority.

        Returns:
            SubscriptionToken that can cancel the subscription.
        """
        return self.subscribe('*', handler, priority)

    def unsubscribe(self, event_type: str, handler: Callable[[Event], Any]) -> None:
        """
        Unsubscribe a handler.

        Args:
            event_type: The event type the handler was subscribed to.
            handler: The handler to remove.
        """
        is_wildcard = '*' in event_type or '?' in event_type
        if is_wildcard:
            self._wildcard_handlers = [
                e for e in self._wildcard_handlers
                if not (e.fn is handler and e.event_type == event_type)
            ]
        else:
            self._handlers[event_type] = [
                e for e in self._handlers[event_type]
                if e.fn is not handler
            ]

    async def publish(self, event: Event) -> None:
        """
        Publish an event to the bus.

        If the bus is running, the event is queued for async dispatch.
        If not running, it is dispatched immediately (inline).

        Args:
            event: The event to publish.
        """
        if self._running and self._event_queue is not None:
            await self._event_queue.put(event)
        else:
            # Dispatch inline when bus is stopped (e.g. during shutdown)
            await self._dispatch(event)

    def publish_sync(self, event: Event) -> None:
        """
        Schedule an event for publication from synchronous code.

        Args:
            event: The event to publish.
        """
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self.publish(event))
        except RuntimeError:
            pass  # No event loop running

    async def start(self) -> None:
        """Start the event bus worker."""
        if self._running:
            return

        self._event_queue = asyncio.Queue()
        self._running = True
        self._worker_task = asyncio.create_task(
            self._worker(), name='mindpy-event-bus'
        )

    async def stop(self) -> None:
        """Stop the event bus worker and drain remaining events."""
        if not self._running:
            return

        self._running = False

        # Drain remaining events
        if self._event_queue is not None:
            while not self._event_queue.empty():
                try:
                    event = self._event_queue.get_nowait()
                    await self._dispatch(event)
                except asyncio.QueueEmpty:
                    break

        if self._worker_task:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass
            self._worker_task = None

        self._event_queue = None

    async def _worker(self) -> None:
        """Worker task that processes events from the queue."""
        while self._running:
            try:
                assert self._event_queue is not None
                event = await asyncio.wait_for(
                    self._event_queue.get(),
                    timeout=1.0
                )
                await self._dispatch(event)
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                break
            except Exception as e:
                self._logger.error(f'Error in event bus worker: {e}', exc_info=True)

    async def _dispatch(self, event: Event) -> None:
        """
        Dispatch an event to all matching handlers.

        Snapshot handlers under lock, then call them OUTSIDE the lock
        so handlers can re-publish events without deadlocking.

        Args:
            event: The event to dispatch.
        """
        # Snapshot under lock to avoid concurrent modification issues
        async with self._lock:
            typed = list(self._handlers.get(event.event_type, []))
            wildcard = [
                e for e in self._wildcard_handlers
                if fnmatch.fnmatch(event.event_type, e.event_type)
            ]

        # Merge and deduplicate, preserving priority order
        seen: set[int] = set()
        handlers: List[HandlerEntry] = []
        for entry in sorted(typed + wildcard, key=lambda e: e.priority.value):
            if id(entry.fn) not in seen:
                seen.add(id(entry.fn))
                handlers.append(entry)

        # Dispatch OUTSIDE the lock
        for entry in handlers:
            try:
                if asyncio.iscoroutinefunction(entry.fn):
                    await entry.fn(event)
                else:
                    entry.fn(event)
            except Exception as e:
                self._logger.error(
                    f'Error in event handler {entry.fn.__name__!r} '
                    f'for {event.event_type!r}: {e}',
                    exc_info=True
                )

    async def wait_for(
        self,
        event_type: str,
        timeout: Optional[float] = None,
        predicate: Optional[Callable[[Event], bool]] = None,
    ) -> Event:
        """
        Wait for a specific event type.

        Args:
            event_type: The type of event to wait for.
            timeout: Optional timeout in seconds.
            predicate: Optional predicate to filter events.

        Returns:
            The matching event.

        Raises:
            asyncio.TimeoutError: If timeout is reached.
        """
        future: asyncio.Future[Event] = asyncio.get_event_loop().create_future()

        def _handler(event: Event) -> None:
            if predicate is None or predicate(event):
                if not future.done():
                    future.set_result(event)

        token = self.subscribe(event_type, _handler)
        try:
            return await asyncio.wait_for(future, timeout)
        finally:
            token.cancel()

    def register_handlers(self, obj: Any) -> None:
        """
        Register all @handler-decorated methods on obj.

        Args:
            obj: Object whose methods decorated with @handler will be registered.
        """
        import inspect
        for _, method in inspect.getmembers(obj, predicate=inspect.ismethod):
            if hasattr(method, '_mindpy_handlers'):
                for event_type, priority in method._mindpy_handlers:
                    self.subscribe(event_type, method, priority)

    def clear(self) -> None:
        """Clear all handlers."""
        self._handlers.clear()
        self._wildcard_handlers.clear()

    def get_handler_count(self, event_type: Optional[str] = None) -> int:
        """
        Get the number of registered handlers.

        Args:
            event_type: Optional event type to filter by.

        Returns:
            Number of handlers.
        """
        if event_type:
            return len(self._handlers.get(event_type, []))
        typed_count = sum(len(h) for h in self._handlers.values())
        return typed_count + len(self._wildcard_handlers)
