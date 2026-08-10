"""
MindPy exception hierarchy.

Provides structured exceptions for all MindPy operations.
"""


class MindPyError(Exception):
    """Base exception for all MindPy errors."""

    def __init__(self, message: str, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def __str__(self) -> str:
        if self.details:
            return f"{self.message} (details: {self.details})"
        return self.message


class ConnectionError(MindPyError):
    """Raised when connection to server fails."""

    pass


class ProtocolError(MindPyError):
    """Raised when protocol operations fail."""

    pass


class AuthenticationError(MindPyError):
    """Raised when authentication fails."""

    pass


class NavigationError(MindPyError):
    """Raised when navigation/pathfinding fails."""

    pass


class PathNotFound(NavigationError):
    """Raised when no path can be found to target."""

    pass


class ActionError(MindPyError):
    """Raised when a bot action fails."""

    pass


class InventoryError(MindPyError):
    """Raised when inventory operations fail."""

    pass


class CraftingError(MindPyError):
    """Raised when crafting operations fail."""

    pass


class InteractionError(MindPyError):
    """Raised when block/entity interaction fails."""

    pass


class EntityNotFound(MindPyError):
    """Raised when an entity cannot be found."""

    pass


class BlockNotFound(MindPyError):
    """Raised when a block cannot be found."""

    pass


class OperationCancelled(MindPyError):
    """Raised when an operation is cancelled."""

    pass


class ContainerError(MindPyError):
    """Raised when container operations fail."""

    pass


class CombatError(MindPyError):
    """Raised when combat operations fail."""

    pass


class TaskError(MindPyError):
    """Raised when task operations fail."""

    pass


class PluginError(MindPyError):
    """Raised when plugin operations fail."""

    pass


class StateError(MindPyError):
    """Raised when bot state is invalid for an operation."""

    pass


class TimeoutError(MindPyError):
    """Raised when an operation times out."""

    pass
