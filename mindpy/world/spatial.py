"""
3D spatial index for fast entity proximity queries.

Uses a grid of buckets for O(1) average-case insertion/removal
and O(k) range queries where k is the number of results.
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Dict, Generic, Iterable, Iterator, List, Optional, Set, Tuple, TypeVar

T = TypeVar('T')

# Grid cell type: (ix, iy, iz)
CellKey = Tuple[int, int, int]


class SpatialIndex(Generic[T]):
    """
    3D grid-based spatial index.

    Items are stored in grid cells. Each item has an (x, y, z) position
    and a unique key. Lookup by position range is O(cells_searched * items_per_cell).

    Args:
        cell_size: Size of each grid cell in world units. Larger = fewer cells
                   but more items per cell. 16.0 is good for entity tracking.
    """

    def __init__(self, cell_size: float = 16.0) -> None:
        self._cell_size = cell_size
        self._cells: Dict[CellKey, Dict[str, T]] = defaultdict(dict)
        self._item_cells: Dict[str, CellKey] = {}  # item_key -> cell

    def _to_cell(self, x: float, y: float, z: float) -> CellKey:
        """Convert world coords to cell index."""
        return (
            int(math.floor(x / self._cell_size)),
            int(math.floor(y / self._cell_size)),
            int(math.floor(z / self._cell_size)),
        )

    def insert(self, key: str, item: T, x: float, y: float, z: float) -> None:
        """
        Insert or update an item's position.

        Args:
            key: Unique string key for this item
            item: The item to store
            x, y, z: World position
        """
        cell = self._to_cell(x, y, z)

        # Remove from old cell if it was moved
        old_cell = self._item_cells.get(key)
        if old_cell is not None and old_cell != cell:
            self._cells[old_cell].pop(key, None)
            if not self._cells[old_cell]:
                del self._cells[old_cell]

        self._cells[cell][key] = item
        self._item_cells[key] = cell

    def remove(self, key: str) -> bool:
        """
        Remove an item from the index.

        Args:
            key: Item key to remove

        Returns:
            True if removed, False if not found.
        """
        cell = self._item_cells.pop(key, None)
        if cell is None:
            return False
        self._cells[cell].pop(key, None)
        if not self._cells[cell]:
            del self._cells[cell]
        return True

    def query_sphere(
        self,
        cx: float,
        cy: float,
        cz: float,
        radius: float,
    ) -> Iterator[T]:
        """
        Yield all items within a spherical radius of a point.

        Args:
            cx, cy, cz: Center position
            radius: Search radius
        """
        r_sq = radius * radius
        # Expand search to all cells that could overlap the sphere
        cell_radius = int(math.ceil(radius / self._cell_size)) + 1
        cx_i, cy_i, cz_i = self._to_cell(cx, cy, cz)

        for dx in range(-cell_radius, cell_radius + 1):
            for dy in range(-cell_radius, cell_radius + 1):
                for dz in range(-cell_radius, cell_radius + 1):
                    cell = (cx_i + dx, cy_i + dy, cz_i + dz)
                    for item in self._cells.get(cell, {}).values():
                        yield item

    def query_box(
        self,
        min_x: float, min_y: float, min_z: float,
        max_x: float, max_y: float, max_z: float,
    ) -> Iterator[T]:
        """
        Yield all items within an axis-aligned bounding box.

        Args:
            min_x, min_y, min_z: Box minimum corner
            max_x, max_y, max_z: Box maximum corner
        """
        min_cell = self._to_cell(min_x, min_y, min_z)
        max_cell = self._to_cell(max_x, max_y, max_z)

        for ix in range(min_cell[0], max_cell[0] + 1):
            for iy in range(min_cell[1], max_cell[1] + 1):
                for iz in range(min_cell[2], max_cell[2] + 1):
                    yield from self._cells.get((ix, iy, iz), {}).values()

    def find_nearest(
        self,
        cx: float,
        cy: float,
        cz: float,
        max_radius: float,
        position_fn,
    ) -> Optional[T]:
        """
        Find the nearest item to a point.

        Args:
            cx, cy, cz: Query position
            max_radius: Maximum search radius
            position_fn: Callable(item) -> (x, y, z) to get item position

        Returns:
            Nearest item or None.
        """
        best: Optional[T] = None
        best_dist_sq = max_radius * max_radius

        for item in self.query_sphere(cx, cy, cz, max_radius):
            ix, iy, iz = position_fn(item)
            dist_sq = (ix - cx) ** 2 + (iy - cy) ** 2 + (iz - cz) ** 2
            if dist_sq < best_dist_sq:
                best_dist_sq = dist_sq
                best = item

        return best

    def __len__(self) -> int:
        return len(self._item_cells)

    def __contains__(self, key: str) -> bool:
        return key in self._item_cells

    def clear(self) -> None:
        """Remove all items."""
        self._cells.clear()
        self._item_cells.clear()
