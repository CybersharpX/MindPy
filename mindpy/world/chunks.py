"""
Chunk storage for MindPy using numpy arrays.

Each ChunkSection stores 16×16×16 block state IDs in a numpy uint16 array,
using only 8 KB per section vs. ~3 MB with the previous dict-of-objects design.

A full chunk (24 sections, covering Y=-64 to Y=319) uses ~192 KB.
A 21×21 chunk view distance uses ~85 MB — similar to vanilla Minecraft.
"""

from __future__ import annotations

import numpy as np
from typing import Dict, List, Optional, Tuple, Iterator

from mindpy.navigation.movement import Position
from mindpy.world.block_registry import BlockInfo, get_block_registry
from mindpy.logging import get_logger

# Chunk dimensions
SECTION_WIDTH = 16
SECTION_HEIGHT = 16
SECTION_DEPTH = 16
SECTION_VOLUME = SECTION_WIDTH * SECTION_HEIGHT * SECTION_DEPTH  # 4096

# Modern Minecraft: Y=-64 to Y=319 (24 sections)
# Legacy (1.8-1.17): Y=0 to Y=255 (16 sections)
DEFAULT_MIN_Y = -64
DEFAULT_SECTIONS = 24


class ChunkSection:
    """
    A 16×16×16 section of blocks stored as a numpy uint16 array.

    Array layout: blocks[y, z, x] for cache-friendly Y-major access.
    State ID 0 = air.

    Memory: 4096 × 2 bytes = 8 KB per section.
    """

    __slots__ = ('_blocks', 'non_air_count', 'section_y')

    def __init__(self, section_y: int) -> None:
        """
        Initialize a chunk section.

        Args:
            section_y: Y section index (e.g. 0 = bottom section).
        """
        self._blocks: np.ndarray = np.zeros(
            (SECTION_HEIGHT, SECTION_DEPTH, SECTION_WIDTH),
            dtype=np.uint16
        )
        self.non_air_count: int = 0
        self.section_y: int = section_y

    def get(self, x: int, y: int, z: int) -> int:
        """
        Get the block state ID at local coordinates.

        Args:
            x: Local X (0-15)
            y: Local Y within section (0-15)
            z: Local Z (0-15)

        Returns:
            Block state ID (0 = air).
        """
        return int(self._blocks[y, z, x])

    def set(self, x: int, y: int, z: int, state_id: int) -> None:
        """
        Set the block state ID at local coordinates.

        Args:
            x: Local X (0-15)
            y: Local Y within section (0-15)
            z: Local Z (0-15)
            state_id: Block state ID to set
        """
        old = int(self._blocks[y, z, x])
        if old == 0 and state_id != 0:
            self.non_air_count += 1
        elif old != 0 and state_id == 0:
            self.non_air_count -= 1
        self._blocks[y, z, x] = state_id

    def fill(self, state_id: int) -> None:
        """Fill the entire section with a single state ID."""
        self._blocks[:] = state_id
        self.non_air_count = SECTION_VOLUME if state_id != 0 else 0

    def is_empty(self) -> bool:
        """Return True if all blocks in this section are air."""
        return self.non_air_count == 0

    def load_from_array(self, data: np.ndarray) -> None:
        """
        Load block data from a pre-built array.

        Args:
            data: numpy array of shape (4096,) or (16, 16, 16) with uint16 state IDs.
        """
        if data.shape == (SECTION_VOLUME,):
            self._blocks[:] = data.reshape((SECTION_HEIGHT, SECTION_DEPTH, SECTION_WIDTH))
        elif data.shape == (SECTION_HEIGHT, SECTION_DEPTH, SECTION_WIDTH):
            self._blocks[:] = data
        else:
            raise ValueError(f'Expected shape (4096,) or (16,16,16), got {data.shape}')
        self.non_air_count = int(np.count_nonzero(self._blocks))

    def load_from_bytes(self, raw: bytes) -> None:
        """
        Load block data from raw little-endian uint16 bytes (from network packet).

        Args:
            raw: 8192 bytes (4096 × 2 bytes, little-endian uint16)
        """
        arr = np.frombuffer(raw, dtype='<u2').astype(np.uint16)
        self.load_from_array(arr)

    def find_blocks(self, state_id: int) -> List[Tuple[int, int, int]]:
        """
        Find all positions with a given state ID (vectorized).

        Returns:
            List of (local_x, local_y, local_z) tuples.
        """
        ys, zs, xs = np.where(self._blocks == state_id)
        return list(zip(xs.tolist(), ys.tolist(), zs.tolist()))

    def find_blocks_mask(self, state_ids: np.ndarray | list) -> np.ndarray:
        """
        Get a boolean mask for multiple state IDs (vectorized).

        Args:
            state_ids: Array-like of state IDs to match

        Returns:
            Boolean array of shape (16, 16, 16), True where block matches.
        """
        ids = np.asarray(state_ids, dtype=np.uint16)
        return np.isin(self._blocks, ids)

    def __repr__(self) -> str:
        return f'ChunkSection(y={self.section_y}, non_air={self.non_air_count})'


class Chunk:
    """
    A full Minecraft chunk (16×height×16 blocks).

    Contains up to `sections_count` ChunkSection instances.
    Supports both legacy (1.8-1.17, Y=0-255) and modern (1.18+, Y=-64 to 319) layouts.
    """

    def __init__(
        self,
        chunk_x: int,
        chunk_z: int,
        min_y: int = DEFAULT_MIN_Y,
        sections_count: int = DEFAULT_SECTIONS,
    ) -> None:
        """
        Initialize a chunk.

        Args:
            chunk_x: Chunk X coordinate
            chunk_z: Chunk Z coordinate
            min_y: Minimum Y level (0 for 1.8-1.17, -64 for 1.18+)
            sections_count: Number of sections (16 for old, 24 for new)
        """
        self.chunk_x = chunk_x
        self.chunk_z = chunk_z
        self.min_y = min_y
        self.sections_count = sections_count
        # Sparse section storage — None for all-air sections
        self._sections: List[Optional[ChunkSection]] = [None] * sections_count
        self.loaded = False
        self.modified = False

    def _section_index(self, world_y: int) -> int:
        """Get section array index for a world Y coordinate."""
        return (world_y - self.min_y) >> 4  # (world_y - min_y) // 16

    def _local_y(self, world_y: int) -> int:
        """Get local Y within a section (0-15)."""
        return world_y & 15  # world_y % 16

    def _get_or_create_section(self, si: int) -> ChunkSection:
        """Get a section, creating it if it doesn't exist."""
        if self._sections[si] is None:
            self._sections[si] = ChunkSection(section_y=si)
        return self._sections[si]  # type: ignore

    def get_block_state(self, local_x: int, world_y: int, local_z: int) -> int:
        """
        Get the block state ID at local chunk coordinates.

        Args:
            local_x: X within chunk (0-15)
            world_y: Absolute Y coordinate
            local_z: Z within chunk (0-15)

        Returns:
            Block state ID (0 = air).
        """
        si = self._section_index(world_y)
        if not (0 <= si < self.sections_count):
            return 0
        section = self._sections[si]
        if section is None:
            return 0
        return section.get(local_x, self._local_y(world_y), local_z)

    def set_block_state(self, local_x: int, world_y: int, local_z: int, state_id: int) -> None:
        """
        Set the block state ID at local chunk coordinates.

        Args:
            local_x: X within chunk (0-15)
            world_y: Absolute Y coordinate
            local_z: Z within chunk (0-15)
            state_id: Block state ID
        """
        si = self._section_index(world_y)
        if not (0 <= si < self.sections_count):
            return
        section = self._get_or_create_section(si)
        section.set(local_x, self._local_y(world_y), local_z, state_id)
        self.modified = True

    def get_section(self, section_index: int) -> Optional[ChunkSection]:
        """Get a ChunkSection by index."""
        if 0 <= section_index < self.sections_count:
            return self._sections[section_index]
        return None

    def set_section(self, section_index: int, section: ChunkSection) -> None:
        """Replace a section (used when loading chunk data from packets)."""
        if 0 <= section_index < self.sections_count:
            self._sections[section_index] = section

    def find_blocks(self, state_id: int) -> List[Tuple[int, int, int]]:
        """
        Find all world positions of a given block state in this chunk.

        Returns:
            List of (world_x, world_y, world_z) tuples.
        """
        results = []
        world_x_base = self.chunk_x * 16
        world_z_base = self.chunk_z * 16

        for si, section in enumerate(self._sections):
            if section is None:
                continue
            local_positions = section.find_blocks(state_id)
            section_min_y = self.min_y + si * 16
            for lx, ly, lz in local_positions:
                results.append((
                    world_x_base + lx,
                    section_min_y + ly,
                    world_z_base + lz,
                ))
        return results

    def is_empty(self) -> bool:
        """Return True if all sections are air."""
        return all(s is None or s.is_empty() for s in self._sections)

    def non_air_count(self) -> int:
        """Return total non-air blocks in this chunk."""
        return sum(s.non_air_count for s in self._sections if s is not None)

    def __repr__(self) -> str:
        return f'Chunk({self.chunk_x}, {self.chunk_z}, loaded={self.loaded})'


class ChunkManager:
    """
    Manages loading, storage, and querying of chunks.

    Stores chunks in a dict keyed by (chunk_x, chunk_z).
    The chunk Y range is configurable for legacy/modern support.
    """

    def __init__(
        self,
        min_y: int = DEFAULT_MIN_Y,
        sections_count: int = DEFAULT_SECTIONS,
    ) -> None:
        """
        Initialize the chunk manager.

        Args:
            min_y: Minimum world Y (0 for 1.8, -64 for 1.18+)
            sections_count: Number of sections per chunk
        """
        self._chunks: Dict[Tuple[int, int], Chunk] = {}
        self._min_y = min_y
        self._sections_count = sections_count
        self._loaded_radius = 5
        self._logger = get_logger(__name__)

    def position_to_chunk(self, position: Position) -> Tuple[int, int]:
        """
        Convert a world position to chunk coordinates.

        Args:
            position: World position

        Returns:
            (chunk_x, chunk_z)
        """
        return int(position.x) >> 4, int(position.z) >> 4  # // 16

    def chunk_to_world(self, chunk_x: int, chunk_z: int) -> Position:
        """Get the world position of a chunk's corner."""
        return Position(chunk_x * 16, 64, chunk_z * 16)

    def get_chunk(self, chunk_x: int, chunk_z: int) -> Optional[Chunk]:
        """Get a loaded chunk, or None if not loaded."""
        return self._chunks.get((chunk_x, chunk_z))

    def get_or_create_chunk(self, chunk_x: int, chunk_z: int) -> Chunk:
        """Get or create a chunk at the given coordinates."""
        key = (chunk_x, chunk_z)
        if key not in self._chunks:
            chunk = Chunk(
                chunk_x=chunk_x,
                chunk_z=chunk_z,
                min_y=self._min_y,
                sections_count=self._sections_count,
            )
            self._chunks[key] = chunk
            self._logger.debug(f'Created chunk {chunk_x},{chunk_z}')
        return self._chunks[key]

    def load_chunk(self, chunk_x: int, chunk_z: int) -> Chunk:
        """Load a chunk (create if not exists)."""
        chunk = self.get_or_create_chunk(chunk_x, chunk_z)
        chunk.loaded = True
        return chunk

    def unload_chunk(self, chunk_x: int, chunk_z: int) -> bool:
        """Unload a chunk from memory."""
        key = (chunk_x, chunk_z)
        if key in self._chunks:
            del self._chunks[key]
            self._logger.debug(f'Unloaded chunk {chunk_x},{chunk_z}')
            return True
        return False

    def get_block_state(self, world_x: int, world_y: int, world_z: int) -> int:
        """
        Get the block state ID at world coordinates.

        Returns 0 (air) if the chunk is not loaded.

        Args:
            world_x, world_y, world_z: World coordinates

        Returns:
            Block state ID.
        """
        cx, cz = world_x >> 4, world_z >> 4
        chunk = self._chunks.get((cx, cz))
        if chunk is None:
            return 0
        return chunk.get_block_state(world_x & 15, world_y, world_z & 15)

    def set_block_state(self, world_x: int, world_y: int, world_z: int, state_id: int) -> None:
        """
        Set the block state ID at world coordinates.

        Creates the chunk if it doesn't exist.

        Args:
            world_x, world_y, world_z: World coordinates
            state_id: Block state ID
        """
        cx, cz = world_x >> 4, world_z >> 4
        chunk = self.get_or_create_chunk(cx, cz)
        chunk.set_block_state(world_x & 15, world_y, world_z & 15, state_id)

    def get_block_info(self, world_x: int, world_y: int, world_z: int) -> BlockInfo:
        """
        Get BlockInfo for the block at world coordinates.

        Args:
            world_x, world_y, world_z: World coordinates

        Returns:
            BlockInfo (air if chunk not loaded or position is air).
        """
        state_id = self.get_block_state(world_x, world_y, world_z)
        return get_block_registry().get_by_state_id(state_id)

    def is_solid(self, world_x: int, world_y: int, world_z: int) -> bool:
        """Check if a block at world coordinates is solid."""
        return self.get_block_info(world_x, world_y, world_z).is_solid

    def is_air(self, world_x: int, world_y: int, world_z: int) -> bool:
        """Check if a block at world coordinates is air."""
        return self.get_block_state(world_x, world_y, world_z) == 0

    def is_walkable_at(self, world_x: int, world_y: int, world_z: int) -> bool:
        """
        Check if a position is walkable (solid block below, air at feet and head).

        Args:
            world_x, world_y, world_z: Feet position
        """
        # Block below must be solid
        if not self.is_solid(world_x, world_y - 1, world_z):
            return False
        # Block at feet and head must be passable
        if self.is_solid(world_x, world_y, world_z):
            return False
        if self.is_solid(world_x, world_y + 1, world_z):
            return False
        return True

    def find_blocks_in_radius(
        self,
        center: Position,
        state_id: int,
        radius: int,
    ) -> List[Tuple[int, int, int]]:
        """
        Find all blocks of a given state ID within a radius.

        Uses chunk-based iteration for efficiency.

        Args:
            center: Center position
            state_id: Block state ID to find
            radius: Search radius in blocks

        Returns:
            List of (world_x, world_y, world_z) tuples.
        """
        results = []
        cx, cz = int(center.x) >> 4, int(center.z) >> 4
        chunk_radius = (radius >> 4) + 1

        for dcx in range(-chunk_radius, chunk_radius + 1):
            for dcz in range(-chunk_radius, chunk_radius + 1):
                chunk = self._chunks.get((cx + dcx, cz + dcz))
                if chunk is None:
                    continue
                for wx, wy, wz in chunk.find_blocks(state_id):
                    dx = wx - center.x
                    dy = wy - center.y
                    dz = wz - center.z
                    if (dx * dx + dy * dy + dz * dz) <= radius * radius:
                        results.append((wx, wy, wz))
        return results

    def load_around_position(self, position: Position) -> List[Chunk]:
        """
        Ensure chunks around a position are loaded.

        Args:
            position: Center position

        Returns:
            List of loaded chunks.
        """
        cx, cz = self.position_to_chunk(position)
        loaded = []
        r = self._loaded_radius

        for dx in range(-r, r + 1):
            for dz in range(-r, r + 1):
                loaded.append(self.load_chunk(cx + dx, cz + dz))

        return loaded

    def unload_far_chunks(self, position: Position, extra_radius: int = 2) -> int:
        """
        Unload chunks that are too far from a position.

        Args:
            position: Reference position
            extra_radius: Extra buffer beyond loaded_radius before unloading

        Returns:
            Number of chunks unloaded.
        """
        cx, cz = self.position_to_chunk(position)
        threshold = self._loaded_radius + extra_radius
        to_unload = [
            (ccx, ccz) for (ccx, ccz) in self._chunks
            if max(abs(ccx - cx), abs(ccz - cz)) > threshold
        ]
        for ccx, ccz in to_unload:
            self.unload_chunk(ccx, ccz)
        return len(to_unload)

    def get_loaded_chunks(self) -> List[Chunk]:
        """Get all loaded chunks."""
        return list(self._chunks.values())

    def get_chunk_count(self) -> int:
        """Get the number of loaded chunks."""
        return len(self._chunks)

    def clear(self) -> None:
        """Unload all chunks."""
        self._chunks.clear()

    def __repr__(self) -> str:
        return f'ChunkManager(chunks={self.get_chunk_count()}, min_y={self._min_y})'
