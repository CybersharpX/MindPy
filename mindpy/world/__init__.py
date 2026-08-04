"""
World perception system for MindPy.

Provides block lookup, biome lookup, chunk management, entities, players, mobs, containers, signs, maps, and dimensions.
"""

from mindpy.world.blocks import BlockManager
from mindpy.world.entities import EntityManager
from mindpy.world.chunks import ChunkManager, Chunk, ChunkSection
from mindpy.world.biomes import BiomeManager
from mindpy.world.block_registry import BlockRegistry, get_block_registry, BlockInfo
from mindpy.world.spatial import SpatialIndex

__all__ = [
    "BlockManager",
    "EntityManager",
    "ChunkManager",
    "Chunk",
    "ChunkSection",
    "BiomeManager",
    "BlockRegistry",
    "get_block_registry",
    "BlockInfo",
    "SpatialIndex",
]
