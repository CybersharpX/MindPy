"""
Task base class and related utilities.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional, Dict, Any, Type
from uuid import uuid4


class TaskStatus(Enum):
    """Status of a task."""
    PENDING = 'pending'
    RUNNING = 'running'
    SUSPENDED = 'suspended'
    COMPLETED = 'completed'
    FAILED = 'failed'
    CANCELLED = 'cancelled'


class TaskPriority(Enum):
    """Priority levels for tasks."""
    CRITICAL = 0
    HIGH = 1
    NORMAL = 2
    LOW = 3


@dataclass
class TaskData:
    """
    Serializable task state.

    Holds all data fields that need to be persisted or transferred.
    Separate from the executable Task behaviour to allow serialization
    of abstract task state without instantiating abstract classes.
    """
    task_id: str = field(default_factory=lambda: str(uuid4()))
    task_type: str = ''
    description: str = ''
    status: TaskStatus = TaskStatus.PENDING
    priority: TaskPriority = TaskPriority.NORMAL
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    suspended_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    result: Optional[Any] = None
    error: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    progress: float = 0.0
    checkpoint: Optional[Dict[str, Any]] = None
    retry_count: int = 0
    max_retries: int = 3

    def __post_init__(self) -> None:
        if not self.task_type:
            raise ValueError('Task type cannot be empty')

    def mark_started(self) -> None:
        """Mark the task as started."""
        if self.status == TaskStatus.PENDING:
            self.status = TaskStatus.RUNNING
            self.started_at = datetime.now(timezone.utc)

    def mark_completed(self, result: Optional[Any] = None) -> None:
        """Mark the task as completed."""
        self.status = TaskStatus.COMPLETED
        self.completed_at = datetime.now(timezone.utc)
        self.progress = 1.0
        if result is not None:
            self.result = result

    def mark_failed(self, error: str) -> None:
        """Mark the task as failed."""
        self.status = TaskStatus.FAILED
        self.completed_at = datetime.now(timezone.utc)
        self.error = error
        self.retry_count += 1

    def mark_suspended(self) -> None:
        """Mark the task as suspended."""
        self.status = TaskStatus.SUSPENDED
        self.suspended_at = datetime.now(timezone.utc)

    def mark_cancelled(self) -> None:
        """Mark the task as cancelled."""
        self.status = TaskStatus.CANCELLED
        self.cancelled_at = datetime.now(timezone.utc)

    def update_progress(self, progress: float) -> None:
        """Update task progress (0.0 to 1.0)."""
        self.progress = max(0.0, min(1.0, progress))

    def can_retry(self) -> bool:
        """Check if the task can be retried."""
        return self.retry_count < self.max_retries

    def get_duration(self) -> Optional[float]:
        """Get duration in seconds."""
        if self.started_at and self.completed_at:
            return (self.completed_at - self.started_at).total_seconds()
        elif self.started_at:
            return (datetime.now(timezone.utc) - self.started_at).total_seconds()
        return None

    def to_dict(self) -> Dict[str, Any]:
        """Serialize task data to dictionary."""
        return {
            'task_id': self.task_id,
            'task_type': self.task_type,
            'description': self.description,
            'status': self.status.value,
            'priority': self.priority.value,
            'created_at': self.created_at.isoformat(),
            'started_at': self.started_at.isoformat() if self.started_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'suspended_at': self.suspended_at.isoformat() if self.suspended_at else None,
            'cancelled_at': self.cancelled_at.isoformat() if self.cancelled_at else None,
            'result': self.result,
            'error': self.error,
            'metadata': self.metadata,
            'progress': self.progress,
            'checkpoint': self.checkpoint,
            'retry_count': self.retry_count,
            'max_retries': self.max_retries,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'TaskData':
        """Deserialize task data from dictionary."""
        d = dict(data)
        for field_name in ('created_at', 'started_at', 'completed_at', 'suspended_at', 'cancelled_at'):
            if d.get(field_name):
                d[field_name] = datetime.fromisoformat(d[field_name])
        d['status'] = TaskStatus(d['status'])
        d['priority'] = TaskPriority(d['priority'])
        return cls(**d)

    def __repr__(self) -> str:
        return f'TaskData(id={self.task_id[:8]}, type={self.task_type}, status={self.status.value})'


# Backward-compatible alias
Task = TaskData


class BaseTask(ABC):
    """
    Abstract base class for executable tasks.

    Subclass this and implement execute() to create custom tasks.
    The data property holds all serializable task state.
    """

    def __init__(self, task_type: str, description: str = '', **kwargs: Any) -> None:
        """Initialize the base task."""
        self.data = TaskData(
            task_type=task_type,
            description=description,
            **kwargs
        )
        self._interrupted = False
        self._cancelled = False

    # Convenience property delegation
    @property
    def task_id(self) -> str:
        return self.data.task_id

    @property
    def task_type(self) -> str:
        return self.data.task_type

    @property
    def status(self) -> TaskStatus:
        return self.data.status

    @property
    def priority(self) -> TaskPriority:
        return self.data.priority

    @property
    def progress(self) -> float:
        return self.data.progress

    @abstractmethod
    async def execute(self, context: Dict[str, Any]) -> Any:
        """
        Execute the task.

        Args:
            context: Execution context (includes bot, world, inventory, etc.)

        Returns:
            Task result
        """
        ...

    async def interrupt(self) -> None:
        """Signal the task to stop at the next safe point."""
        self._interrupted = True

    async def suspend(self) -> Dict[str, Any]:
        """
        Suspend the task and save state.

        Returns:
            Checkpoint data for resuming.
        """
        self.data.mark_suspended()
        return {'progress': self.data.progress, 'metadata': self.data.metadata.copy()}

    async def resume(self, checkpoint: Dict[str, Any]) -> None:
        """
        Resume from a checkpoint.

        Args:
            checkpoint: Data returned by suspend().
        """
        self.data.checkpoint = checkpoint
        self.data.status = TaskStatus.RUNNING
        self._interrupted = False

    async def cancel(self) -> None:
        """Cancel the task."""
        self._cancelled = True
        self.data.mark_cancelled()

    def is_interrupted(self) -> bool:
        """Check if an interrupt was requested."""
        return self._interrupted

    def is_cancelled(self) -> bool:
        """Check if the task is cancelled."""
        return self._cancelled

    def __repr__(self) -> str:
        return f'{self.__class__.__name__}(id={self.task_id[:8]}, status={self.status.value})'
