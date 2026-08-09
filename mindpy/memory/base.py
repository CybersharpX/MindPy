"""
Base memory classes for MindPy.
"""

import json
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any


class MemoryType(Enum):
    """Types of memory."""

    WORKING = "working"
    SHORT_TERM = "short_term"
    LONG_TERM = "long_term"
    CONVERSATION = "conversation"
    WORLD = "world"
    PLAYER = "player"
    TASK = "task"
    KNOWLEDGE = "knowledge"


@dataclass
class MemoryEntry:
    """
    A single memory entry.

    Contains the content, metadata, and timing information.
    """

    content: Any
    entry_type: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))
    metadata: dict[str, Any] = field(default_factory=dict)
    importance: float = 1.0
    access_count: int = 0
    last_accessed: datetime | None = None
    entry_id: str = field(default_factory=lambda: str(hash(datetime.now(UTC).timestamp())))

    @property
    def data(self) -> Any:
        """Backward-compatible alias for entry content."""
        return self.content

    def access(self) -> None:
        """Record an access to this memory entry."""
        self.access_count += 1
        self.last_accessed = datetime.now(UTC)

    def update_importance(self, importance: float) -> None:
        """
        Update the importance score.

        Args:
            importance: New importance score (0.0 to 1.0)
        """
        self.importance = max(0.0, min(1.0, importance))

    def __repr__(self) -> str:
        return (
            f"MemoryEntry(type={self.entry_type}, id={self.entry_id[:8]}, "
            f"importance={self.importance})"
        )


class Memory(ABC):
    """
    Base class for all memory types.

    Provides common functionality for storing, retrieving, and managing
    memory entries with configurable persistence.
    """

    def __init__(
        self,
        capacity: int | None = None,
        persistence_enabled: bool = False,
        persistence_path: str | Path | None = None,
    ):
        """
        Initialize the memory.

        Args:
            capacity: Maximum number of entries (None for unlimited)
            persistence_enabled: Whether to persist memory to disk
            persistence_path: Optional JSON file used by load/save
        """
        self._entries: dict[str, MemoryEntry] = {}
        self._data: dict[str, Any] = {}
        self._capacity = capacity
        self._persistence_enabled = persistence_enabled
        self._persistence_path = (
            Path(persistence_path)
            if persistence_path is not None
            else Path("data/memory") / f"{self.__class__.__name__.lower()}.json"
        )
        self._loaded = False

    @abstractmethod
    def add(self, content: Any, entry_type: str, **metadata) -> MemoryEntry:
        """
        Add a new memory entry.

        Args:
            content: The content to store
            entry_type: Type of the entry
            **metadata: Additional metadata

        Returns:
            The created memory entry
        """
        pass

    def get(self, entry_id: str) -> MemoryEntry | None:
        """
        Get a memory entry by ID.

        Args:
            entry_id: The entry ID

        Returns:
            Memory entry or None if not found
        """
        entry = self._entries.get(entry_id)
        if entry:
            entry.access()
        return entry

    def get_by_type(self, entry_type: str) -> list[MemoryEntry]:
        """
        Get all entries of a specific type.

        Args:
            entry_type: The entry type to filter by

        Returns:
            List of matching entries
        """
        return [entry for entry in self._entries.values() if entry.entry_type == entry_type]

    def search(self, query: str, limit: int | None = None) -> list[MemoryEntry]:
        """
        Search memory entries by content.

        Args:
            query: Search query
            limit: Maximum number of results

        Returns:
            List of matching entries
        """
        results = []
        for entry in self._entries.values():
            if query.lower() in str(entry.content).lower():
                results.append(entry)
                entry.access()
                if limit and len(results) >= limit:
                    break
        return results

    def remove(self, entry_id: str) -> bool:
        """
        Remove a memory entry.

        Args:
            entry_id: The entry ID

        Returns:
            True if removed, False if not found
        """
        if entry_id in self._entries:
            del self._entries[entry_id]
            return True
        return False

    def clear(self) -> None:
        """Clear all memory entries."""
        self._entries.clear()
        self._data.clear()

    def size(self) -> int:
        """Get the number of entries."""
        return len(self._entries)

    def is_full(self) -> bool:
        """Check if memory is at capacity."""
        return self._capacity is not None and len(self._entries) >= self._capacity

    def _evict_oldest(self) -> None:
        """Evict the oldest entry based on timestamp."""
        if not self._entries:
            return

        oldest_entry = min(self._entries.values(), key=lambda e: e.timestamp)
        self.remove(oldest_entry.entry_id)

    def _evict_least_important(self) -> None:
        """Evict the least important entry."""
        if not self._entries:
            return

        least_important = min(self._entries.values(), key=lambda e: e.importance)
        self.remove(least_important.entry_id)

    def _evict_least_accessed(self) -> None:
        """Evict the least accessed entry."""
        if not self._entries:
            return

        least_accessed = min(self._entries.values(), key=lambda e: e.access_count)
        self.remove(least_accessed.entry_id)

    async def load(self) -> None:
        """Load memory from persistence if enabled."""
        if not self._persistence_enabled or self._loaded:
            return

        if not self._persistence_path.exists():
            self._loaded = True
            return

        with self._persistence_path.open("r", encoding="utf-8") as f:
            payload = json.load(f)

        entries = payload.get("entries", []) if isinstance(payload, Mapping) else payload
        self._entries.clear()
        self._data = dict(payload.get("data", {})) if isinstance(payload, Mapping) else {}

        for raw_entry in entries:
            if not isinstance(raw_entry, Mapping):
                continue
            entry = self._entry_from_dict(raw_entry)
            self._entries[entry.entry_id] = entry

        self._loaded = True

    async def save(self) -> None:
        """Save memory to persistence if enabled."""
        if not self._persistence_enabled:
            return

        self._persistence_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "entries": [self._entry_to_dict(entry) for entry in self._entries.values()],
            "data": self._data,
        }
        with self._persistence_path.open("w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, default=self._json_default)

    def get_all(self) -> list[MemoryEntry]:
        """Get all memory entries."""
        return list(self._entries.values())

    @property
    def capacity(self) -> int | None:
        """Maximum number of entries this memory can hold."""
        return self._capacity

    @staticmethod
    def _json_default(value: Any) -> Any:
        """JSON serializer for values commonly stored in memory metadata."""
        if isinstance(value, datetime):
            return {"__type__": "datetime", "value": value.isoformat()}
        if isinstance(value, set):
            return list(value)
        return repr(value)

    @classmethod
    def _restore_json_value(cls, value: Any) -> Any:
        """Restore tagged JSON values produced by _json_default."""
        if isinstance(value, list):
            return [cls._restore_json_value(item) for item in value]
        if isinstance(value, dict):
            if value.get("__type__") == "datetime" and isinstance(value.get("value"), str):
                return datetime.fromisoformat(value["value"])
            return {key: cls._restore_json_value(item) for key, item in value.items()}
        return value

    @classmethod
    def _entry_to_dict(cls, entry: MemoryEntry) -> dict[str, Any]:
        """Convert a MemoryEntry to a persistence-safe dictionary."""
        return {
            "content": entry.content,
            "entry_type": entry.entry_type,
            "timestamp": entry.timestamp.isoformat(),
            "metadata": entry.metadata,
            "importance": entry.importance,
            "access_count": entry.access_count,
            "last_accessed": entry.last_accessed.isoformat() if entry.last_accessed else None,
            "entry_id": entry.entry_id,
        }

    @classmethod
    def _entry_from_dict(cls, data: Mapping[str, Any]) -> MemoryEntry:
        """Create a MemoryEntry from persisted JSON data."""
        timestamp = data.get("timestamp")
        last_accessed = data.get("last_accessed")
        entry = MemoryEntry(
            content=cls._restore_json_value(data.get("content")),
            entry_type=str(data.get("entry_type", "general")),
            timestamp=(
                datetime.fromisoformat(timestamp)
                if isinstance(timestamp, str)
                else datetime.now(UTC)
            ),
            metadata=cls._restore_json_value(data.get("metadata", {})),
            importance=float(data.get("importance", 1.0)),
            access_count=int(data.get("access_count", 0)),
            last_accessed=(
                datetime.fromisoformat(last_accessed) if isinstance(last_accessed, str) else None
            ),
            entry_id=str(data.get("entry_id") or hash(datetime.now(UTC).timestamp())),
        )
        return entry

    def __len__(self) -> int:
        return self.size()

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(entries={self.size()}, capacity={self._capacity})"
