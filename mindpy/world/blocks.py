"""
Block manager for MindPy.

Provides block lookup and block state management.
Acts as a high-level facade over ChunkManager.
"""

from typing import Dict, List, Optional, Tuple
from enum import Enum

from mindpy.navigation.movement import Position
from mindpy.world.block_registry import BlockInfo, get_block_registry
from mindpy.logging import get_logger


class BlockType(Enum):
    """
    Common block type names.

    These are string names that can be looked up in the BlockRegistry.
    For raw state ID operations, use ChunkManager directly.
    """
    AIR = 'minecraft:air'
    STONE = 'minecraft:stone'
    DIRT = 'minecraft:dirt'
    GRASS_BLOCK = 'minecraft:grass_block'
    COBBLESTONE = 'minecraft:cobblestone'
    OAK_LOG = 'minecraft:oak_log'
    OAK_PLANKS = 'minecraft:oak_planks'
    WATER = 'minecraft:water'
    LAVA = 'minecraft:lava'
    SAND = 'minecraft:sand'
    GRAVEL = 'minecraft:gravel'
    COAL_ORE = 'minecraft:coal_ore'
    IRON_ORE = 'minecraft:iron_ore'
    GOLD_ORE = 'minecraft:gold_ore'
    DIAMOND_ORE = 'minecraft:diamond_ore'
    BEDROCK = 'minecraft:bedrock'
    DEEPSLATE_COAL_ORE = 'minecraft:deepslate_coal_ore'
    DEEPSLATE_IRON_ORE = 'minecraft:deepslate_iron_ore'
    DEEPSLATE_GOLD_ORE = 'minecraft:deepslate_gold_ore'
    DEEPSLATE_DIAMOND_ORE = 'minecraft:deepslate_diamond_ore'


class BlockManager:
    """
    High-level block manager.

    Delegates all storage to ChunkManager. This class provides
    convenience methods and backward-compatible API.
    """

    def __init__(self) -> None:
        from mindpy.world.chunks import ChunkManager
        self._chunk_manager: Optional['ChunkManager'] = None
        self._logger = get_logger(__name__)
        self._registry = get_block_registry()

    def set_chunk_manager(self, chunk_manager) -> None:
        """Link to the active ChunkManager."""
        self._chunk_manager = chunk_manager

    def _resolve_position(self, position: Position) -> Tuple[int, int, int]:
        return int(position.x), int(position.y), int(position.z)

    def get_block(self, position: Position) -> Optional[BlockInfo]:
        """
        Get the BlockInfo at a position.

        Args:
            position: Block position

        Returns:
            BlockInfo or None if chunk not loaded.
        """
        if self._chunk_manager is None:
            return None
        wx, wy, wz = self._resolve_position(position)
        state_id = self._chunk_manager.get_block_state(wx, wy, wz)
        return self._registry.get_by_state_id(state_id)

    def get_block_state_id(self, position: Position) -> int:
        """Get raw state ID at a position (0 = air/not loaded)."""
        if self._chunk_manager is None:
            return 0
        wx, wy, wz = self._resolve_position(position)
        return self._chunk_manager.get_block_state(wx, wy, wz)

    def set_block(self, position: Position, block_type: BlockType) -> None:
        """
        Set a block by type.

        Args:
            position: Block position
            block_type: Block type enum
        """
        if self._chunk_manager is None:
            return
        info = self._registry.get_by_name(block_type.value)
        state_id = info.state_id if info else 0
        wx, wy, wz = self._resolve_position(position)
        self._chunk_manager.set_block_state(wx, wy, wz, state_id)

    def set_block_state(self, position: Position, state_id: int) -> None:
        """Set a block by raw state ID."""
        if self._chunk_manager is None:
            return
        wx, wy, wz = self._resolve_position(position)
        self._chunk_manager.set_block_state(wx, wy, wz, state_id)

    def remove_block(self, position: Position) -> None:
        """Remove a block (set to air)."""
        self.set_block_state(position, 0)

    def is_solid(self, position: Position) -> bool:
        """Check if a block is solid."""
        if self._chunk_manager is None:
            return False
        wx, wy, wz = self._resolve_position(position)
        return self._chunk_manager.is_solid(wx, wy, wz)

    def is_air(self, position: Position) -> bool:
        """Check if a block is air."""
        if self._chunk_manager is None:
            return True
        wx, wy, wz = self._resolve_position(position)
        return self._chunk_manager.is_air(wx, wy, wz)

    def is_walkable(self, position: Position) -> bool:
        """Check if a position is walkable."""
        if self._chunk_manager is None:
            return True
        wx, wy, wz = self._resolve_position(position)
        return self._chunk_manager.is_walkable_at(wx, wy, wz)

    def find_blocks_by_type(
        self,
        block_type: BlockType,
        center: Position,
        radius: int = 10,
    ) -> List[Position]:
        """
        Find blocks of a type near a position.

        Args:
            block_type: Block type to find
            center: Center position
            radius: Search radius

        Returns:
            List of positions.
        """
        if self._chunk_manager is None:
            return []
        info = self._registry.get_by_name(block_type.value)
        if info is None:
            return []
        tuples = self._chunk_manager.find_blocks_in_radius(center, info.state_id, radius)
        return [Position(float(x), float(y), float(z)) for x, y, z in tuples]

    def get_block_hardness(self, position: Position) -> float:
        """Get the hardness of a block."""
        info = self.get_block(position)
        return info.hardness if info else 0.0

    def clear(self) -> None:
        """Clear does nothing — use ChunkManager.clear() instead."""
        pass

    def get_block_count(self) -> int:
        """Get block count from chunk manager."""
        if self._chunk_manager is None:
            return 0
        return sum(
            chunk.non_air_count()
            for chunk in self._chunk_manager.get_loaded_chunks()
        )

    def __repr__(self) -> str:
        if self._chunk_manager:
            return f'BlockManager(delegate={self._chunk_manager})'
        return 'BlockManager(no chunk manager)'
