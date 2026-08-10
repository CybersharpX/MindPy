"""
Behavior-focused tests for world storage, block lookup, and entity indexing.
"""

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from mindpy.navigation.movement import Position
from mindpy.world import BlockManager, Chunk, ChunkManager
from mindpy.world.blocks import BlockType
from mindpy.world.chunks import SECTION_VOLUME, ChunkSection
from mindpy.world.entities import Entity, EntityManager, EntityType
from mindpy.world.spatial import SpatialIndex


class TestChunkSection:
    def test_set_tracks_non_air_count_only_on_air_transitions(self) -> None:
        section = ChunkSection(section_y=0)

        section.set(1, 2, 3, 5)
        section.set(1, 2, 3, 7)
        section.set(1, 2, 3, 0)

        assert section.non_air_count == 0
        assert section.get(1, 2, 3) == 0

    def test_load_from_array_accepts_flat_and_3d_shapes(self) -> None:
        flat = np.zeros(SECTION_VOLUME, dtype=np.uint16)
        flat[0] = 9
        section = ChunkSection(section_y=1)

        section.load_from_array(flat)

        assert section.get(0, 0, 0) == 9
        assert section.non_air_count == 1

        shaped = np.zeros((16, 16, 16), dtype=np.uint16)
        shaped[2, 3, 4] = 11
        section.load_from_array(shaped)

        assert section.get(4, 2, 3) == 11
        assert section.non_air_count == 1

    def test_load_from_array_rejects_invalid_shape(self) -> None:
        section = ChunkSection(section_y=0)

        with pytest.raises(ValueError, match="Expected shape"):
            section.load_from_array(np.zeros((2, 2), dtype=np.uint16))


class TestChunkAndBlockManager:
    def test_chunk_ignores_writes_outside_configured_height_range(self) -> None:
        chunk = Chunk(0, 0, min_y=0, sections_count=1)

        chunk.set_block_state(1, -1, 1, 3)
        chunk.set_block_state(1, 16, 1, 3)

        assert chunk.is_empty() is True
        assert chunk.get_block_state(1, -1, 1) == 0
        assert chunk.get_block_state(1, 16, 1) == 0

    def test_chunk_manager_handles_negative_world_coordinates(self) -> None:
        manager = ChunkManager(min_y=0, sections_count=16)

        manager.set_block_state(-1, 64, -17, 7)

        assert manager.get_chunk(-1, -2) is not None
        assert manager.get_block_state(-1, 64, -17) == 7

    def test_find_blocks_in_radius_filters_by_distance_across_chunks(self) -> None:
        manager = ChunkManager(min_y=0, sections_count=16)
        center = Position(0, 64, 0)
        manager.set_block_state(1, 64, 1, 4)
        manager.set_block_state(20, 64, 0, 4)

        assert manager.find_blocks_in_radius(center, state_id=4, radius=3) == [(1, 64, 1)]

    def test_block_manager_delegates_to_chunk_manager_for_walkability_and_counts(self) -> None:
        chunks = ChunkManager(min_y=0, sections_count=16)
        blocks = BlockManager()
        blocks.set_chunk_manager(chunks)

        blocks.set_block(Position(0, 63, 0), BlockType.STONE)

        assert blocks.is_walkable(Position(0, 64, 0)) is True
        assert blocks.is_solid(Position(0, 63, 0)) is True
        assert blocks.get_block_count() == 1


class TestSpatialAndEntities:
    def test_spatial_index_updates_cell_when_item_moves(self) -> None:
        index: SpatialIndex[str] = SpatialIndex(cell_size=10.0)

        index.insert("ore", "near", 1, 1, 1)
        index.insert("ore", "far", 35, 1, 1)

        assert list(index.query_box(0, 0, 0, 10, 10, 10)) == []
        assert list(index.query_box(30, 0, 0, 40, 10, 10)) == ["far"]

    def test_entity_manager_filters_nearest_entities_by_type_and_radius(self) -> None:
        manager = EntityManager()
        origin = Position(0, 64, 0)
        zombie = Entity("z1", EntityType.ZOMBIE, Position(5, 64, 0))
        player = Entity("p1", EntityType.PLAYER, Position(2, 64, 0), name="Alex")
        manager.add_entity(zombie)
        manager.add_entity(player)

        assert manager.find_nearest_entity(origin) is player
        assert manager.find_nearest_entity(origin, EntityType.ZOMBIE) is zombie
        assert manager.get_hostile_entities() == [zombie]

    def test_cleanup_old_entities_removes_stale_entries_from_all_indexes(self) -> None:
        manager = EntityManager()
        stale = Entity("old", EntityType.COW, Position(0, 64, 0))
        fresh = Entity("new", EntityType.COW, Position(1, 64, 0))
        stale.last_seen = datetime.now(UTC) - timedelta(seconds=600)
        manager.add_entity(stale)
        manager.add_entity(fresh)

        removed = manager.cleanup_old_entities(max_age_seconds=300)

        assert removed == 1
        assert manager.get_entity("old") is None
        assert manager.get_entities_by_type(EntityType.COW) == [fresh]
