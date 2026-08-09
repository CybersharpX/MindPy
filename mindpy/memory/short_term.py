"""
Short-term memory implementation for MindPy.

Short-term memory holds recent events and information for a limited time.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from mindpy.memory.base import Memory, MemoryEntry


class ShortTermMemory(Memory):
    """
    Short-term memory for recent events and information.

    Short-term memory has a larger capacity than working memory
    and holds information for a limited time before it expires.
    """

    def __init__(
        self,
        capacity: int = 100,
        max_age_hours: float = 24.0,
        max_age_seconds: float | None = None,
        persistence_enabled: bool = False,
        persistence_path: str | None = None,
    ):
        """
        Initialize short-term memory.

        Args:
            capacity: Maximum number of entries (default: 100)
            max_age_hours: Maximum age of entries in hours
            persistence_enabled: Whether to persist to disk
            persistence_path: Optional JSON file used by load/save
        """
        super().__init__(
            capacity=capacity,
            persistence_enabled=persistence_enabled,
            persistence_path=persistence_path,
        )
        self._max_age = (
            timedelta(seconds=max_age_seconds)
            if max_age_seconds is not None
            else timedelta(hours=max_age_hours)
        )

    def add(self, content: Any, entry_type: str = "general", **metadata) -> MemoryEntry:
        """
        Add an entry to short-term memory.

        Args:
            content: The content to store
            entry_type: Type of the entry
            **metadata: Additional metadata

        Returns:
            The created memory entry
        """
        if self.is_full():
            self._evict_oldest()
            while self._capacity is not None and len(self._data) >= self._capacity:
                oldest_key = next(iter(self._data))
                del self._data[oldest_key]

        entry = MemoryEntry(
            content=content,
            entry_type=entry_type,
            metadata=metadata,
            importance=metadata.get("importance", 0.5),
        )

        self._entries[entry.entry_id] = entry
        if isinstance(content, str) and entry_type != "general" and not metadata:
            self._data[content] = entry_type
        return entry

    def get(self, entry_id: str) -> MemoryEntry | None:
        """Get a key/value memory entry or a structured entry by ID."""
        if entry_id in self._data:
            return MemoryEntry(content=self._data[entry_id], entry_type="general")
        return super().get(entry_id)

    def add_event(self, event_type: str, event_data: dict[str, Any]) -> MemoryEntry:
        """
        Add an event to short-term memory.

        Args:
            event_type: Type of event
            event_data: Event data

        Returns:
            The memory entry
        """
        return self.add(
            {"type": event_type, "data": event_data}, entry_type="event", importance=0.6
        )

    def get_recent_events(self, event_type: str | None = None, limit: int = 10) -> list:
        """
        Get recent events.

        Args:
            event_type: Optional event type filter
            limit: Maximum number of events

        Returns:
            List of recent events
        """
        events = self.get_by_type("event")

        if event_type:
            events = [e for e in events if e.content.get("type") == event_type]

        events.sort(key=lambda e: e.timestamp, reverse=True)
        return [e.content for e in events[:limit]]

    def cleanup_expired(self) -> int:
        """
        Remove expired entries.

        Returns:
            Number of entries removed
        """
        now = datetime.now(UTC)
        expired_ids = [
            entry_id
            for entry_id, entry in self._entries.items()
            if now - entry.timestamp > self._max_age
        ]

        for entry_id in expired_ids:
            self.remove(entry_id)

        return len(expired_ids)

    def get_entries_since(self, since: datetime) -> list:
        """
        Get entries since a specific time.

        Args:
            since: The cutoff time

        Returns:
            List of entries since the cutoff
        """
        return [entry for entry in self._entries.values() if entry.timestamp >= since]
