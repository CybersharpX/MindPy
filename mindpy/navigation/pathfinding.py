"""
Pathfinding system for MindPy.

Provides A* pathfinding and navigation in the Minecraft world.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from heapq import heappop, heappush
from typing import Optional

from mindpy.logging import get_logger
from mindpy.navigation.movement import Position


@dataclass(order=True)
class PathNode:
    """
    A node in the pathfinding graph.

    The sort_index field (f_cost = g + h) must be first so that
    heapq uses it for comparisons, enabling correct A* priority queue behaviour.
    """

    sort_index: float = field(default=float("inf"))  # MUST be first — drives heapq
    position: Position = field(default=None, compare=False)
    g_cost: float = field(default=float("inf"), compare=False)
    h_cost: float = field(default=0.0, compare=False)
    parent: Optional["PathNode"] = field(default=None, compare=False)
    walkable: bool = field(default=True, compare=False)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, PathNode):
            return NotImplemented
        return self.position == other.position

    def __hash__(self) -> int:
        return hash((self.position.x, self.position.y, self.position.z))

    def update_costs(self, g: float, h: float) -> None:
        """Update costs and keep sort_index (f_cost) in sync."""
        self.g_cost = g
        self.h_cost = h
        self.sort_index = g + h  # Keeps heap key synchronised

    def get_path(self) -> list[Position]:
        """
        Reconstruct the path from start to this node.

        Returns:
            List of positions from start to this node.
        """
        path: list[Position] = []
        current: PathNode | None = self
        while current is not None:
            path.append(current.position)
            current = current.parent
        return path[::-1]


class PathFinder:
    """
    A* pathfinding implementation for Minecraft navigation.

    Finds optimal paths between positions while avoiding obstacles.
    """

    def __init__(self, is_blocking: Callable[[Position], bool] | None = None):
        """Initialize the path finder."""
        self._logger = get_logger(__name__)
        self._max_iterations = 10000
        self._allow_diagonal = True
        self._allow_breaking = False
        self._allow_placing = False
        self._is_blocking = is_blocking

    async def find_path(
        self,
        start: Position,
        goal: Position,
        is_walkable: Callable[[Position], bool] | None = None,
        get_neighbors: Callable[[Position], list[Position]] | None = None,
    ) -> list[Position]:
        if is_walkable is None:

            def is_walkable(pos: Position) -> bool:
                return True

        if get_neighbors is None:
            get_neighbors = self._get_default_neighbors

        h0 = self._heuristic(start, goal)
        start_node = PathNode(sort_index=h0, position=start, g_cost=0.0, h_cost=h0)

        open_heap: list[PathNode] = [start_node]
        open_positions: dict[tuple[float, float, float], PathNode] = {
            (start.x, start.y, start.z): start_node
        }
        closed_positions: set[tuple[float, float, float]] = set()

        iterations = 0

        while open_heap and iterations < self._max_iterations:
            iterations += 1

            if iterations % 100 == 0:
                await asyncio.sleep(0)  # Yield to event loop periodically

            current = heappop(open_heap)
            current_key = (current.position.x, current.position.y, current.position.z)

            if current_key in closed_positions:
                continue  # Skip stale heap entries

            if self._heuristic(current.position, goal) < 1.0:
                self._logger.info(f"Path found in {iterations} iterations")
                return current.get_path()

            closed_positions.add(current_key)
            open_positions.pop(current_key, None)

            for neighbor_pos in get_neighbors(current.position):
                if not is_walkable(neighbor_pos):
                    continue

                nk = (neighbor_pos.x, neighbor_pos.y, neighbor_pos.z)

                if nk in closed_positions:
                    continue

                tentative_g = current.g_cost + self._move_cost(current.position, neighbor_pos)

                existing = open_positions.get(nk)
                if existing is not None and tentative_g >= existing.g_cost:
                    continue  # Not a better path

                h = self._heuristic(neighbor_pos, goal)
                node = PathNode(
                    sort_index=tentative_g + h,
                    position=neighbor_pos,
                    g_cost=tentative_g,
                    h_cost=h,
                    parent=current,
                )
                open_positions[nk] = node
                heappush(open_heap, node)

        self._logger.warning(f"No path found after {iterations} iterations")
        return []

    def _heuristic(self, a: Position, b: Position) -> float:
        """Chebyshev distance heuristic — accurate for 3D grid movement."""
        return max(abs(a.x - b.x), abs(a.y - b.y), abs(a.z - b.z))

    def _move_cost(self, a: Position, b: Position) -> float:
        """Movement cost between adjacent positions."""
        dx = abs(a.x - b.x)
        dy = abs(a.y - b.y)
        dz = abs(a.z - b.z)
        # Diagonal movement costs more
        moving_diagonally = (dx + dz) > 1
        base = 1.414 if moving_diagonally else 1.0
        # Vertical movement (climbing/falling) adds cost
        return base + dy * 0.5

    def _get_default_neighbors(self, position: Position) -> list[Position]:
        """
        Get default neighbor positions for pathfinding.

        Args:
            position: Current position

        Returns:
            List of neighbor positions
        """
        neighbors = []

        # Cardinal directions
        directions = [(1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1), (0, 1, 0), (0, -1, 0)]

        # Add diagonal if enabled
        if self._allow_diagonal:
            diagonals = [
                (1, 0, 1),
                (1, 0, -1),
                (-1, 0, 1),
                (-1, 0, -1),
                (1, 1, 0),
                (1, -1, 0),
                (-1, 1, 0),
                (-1, -1, 0),
            ]
            directions.extend(diagonals)

        for dx, dy, dz in directions:
            neighbor = Position(position.x + dx, position.y + dy, position.z + dz)
            neighbors.append(neighbor)

        return neighbors

    def set_max_iterations(self, max_iterations: int) -> None:
        """
        Set the maximum number of pathfinding iterations.

        Args:
            max_iterations: Maximum iterations
        """
        self._max_iterations = max_iterations

    def set_allow_diagonal(self, allow: bool) -> None:
        """
        Enable or disable diagonal movement.

        Args:
            allow: Whether to allow diagonal movement
        """
        self._allow_diagonal = allow

    def set_allow_breaking(self, allow: bool) -> None:
        """
        Enable or allow breaking blocks during pathfinding.

        Args:
            allow: Whether to allow breaking blocks
        """
        self._allow_breaking = allow

    def set_allow_placing(self, allow: bool) -> None:
        """
        Enable or allow placing blocks during pathfinding.

        Args:
            allow: Whether to allow placing blocks
        """
        self._allow_placing = allow

    def smooth_path(self, path: list[Position]) -> list[Position]:
        """
        Smooth a path by removing unnecessary waypoints.

        Args:
            path: Original path

        Returns:
            Smoothed path
        """
        if len(path) <= 2:
            return path

        smoothed = [path[0]]
        i = 0

        while i < len(path) - 1:
            # Find the furthest visible point
            j = len(path) - 1
            while j > i + 1:
                if self._is_line_of_sight(path[i], path[j]):
                    smoothed.append(path[j])
                    i = j
                    break
                j -= 1
            else:
                smoothed.append(path[i + 1])
                i += 1

        return smoothed

    def _is_line_of_sight(self, a: Position, b: Position) -> bool:
        """
        Check if there is a clear line of sight between two positions.

        Args:
            a: First position
            b: Second position

        Returns:
            True if line of sight is clear
        """
        if self._is_blocking is None:
            return True

        dx = b.x - a.x
        dy = b.y - a.y
        dz = b.z - a.z
        steps = int(max(abs(dx), abs(dy), abs(dz)))
        if steps == 0:
            return not self._is_blocking(a)

        for i in range(1, steps):
            t = i / steps
            probe = Position(
                round(a.x + dx * t),
                round(a.y + dy * t),
                round(a.z + dz * t),
            )
            if self._is_blocking(probe):
                return False
        return True
