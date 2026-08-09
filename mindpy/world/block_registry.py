"""
Minecraft block state registry.

Maps integer state IDs to BlockInfo namedtuples.
Loads data from bundled JSON data files or uses a built-in fallback.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True, slots=True)
class BlockInfo:
    """
    Immutable information about a block type.

    Stored as an immutable slotted dataclass for fast access.
    """

    name: str  # e.g. 'minecraft:stone'
    state_id: int  # Numeric state ID
    hardness: float  # Mining time factor (-1 = unbreakable)
    blast_resistance: float  # TNT resistance
    is_air: bool  # True for air/void
    is_solid: bool  # Blocks movement
    is_transparent: bool  # Allows light through
    is_fluid: bool  # Water/lava
    luminance: int  # Light level emitted (0-15)
    # Additional properties as JSON string (lazy parse only when needed)
    properties_json: str = "{}"

    @property
    def is_walkable_surface(self) -> bool:
        """Can be stood on (solid, not a fluid, not air)."""
        return self.is_solid and not self.is_fluid and not self.is_air

    @property
    def short_name(self) -> str:
        """Block name without 'minecraft:' prefix."""
        return self.name.removeprefix("minecraft:")


# Minimal hardcoded registry for common blocks (fallback when JSON not available)
_BUILTIN_BLOCKS: list[tuple] = [
    # (name, state_id, hardness, blast_resistance, is_air, is_solid,
    #  is_transparent, is_fluid, luminance)
    ("minecraft:air", 0, 0.0, 0.0, True, False, True, False, 0),
    ("minecraft:stone", 1, 1.5, 6.0, False, True, False, False, 0),
    ("minecraft:granite", 2, 1.5, 6.0, False, True, False, False, 0),
    ("minecraft:polished_granite", 3, 1.5, 6.0, False, True, False, False, 0),
    ("minecraft:diorite", 4, 1.5, 6.0, False, True, False, False, 0),
    ("minecraft:polished_diorite", 5, 1.5, 6.0, False, True, False, False, 0),
    ("minecraft:andesite", 6, 1.5, 6.0, False, True, False, False, 0),
    ("minecraft:polished_andesite", 7, 1.5, 6.0, False, True, False, False, 0),
    ("minecraft:grass_block", 8, 0.6, 0.6, False, True, False, False, 0),
    ("minecraft:dirt", 9, 0.5, 0.5, False, True, False, False, 0),
    ("minecraft:cobblestone", 14, 2.0, 6.0, False, True, False, False, 0),
    ("minecraft:oak_planks", 15, 2.0, 3.0, False, True, False, False, 0),
    ("minecraft:sand", 66, 0.5, 0.5, False, True, False, False, 0),
    ("minecraft:gravel", 68, 0.6, 0.6, False, True, False, False, 0),
    ("minecraft:gold_ore", 70, 3.0, 3.0, False, True, False, False, 0),
    ("minecraft:iron_ore", 72, 3.0, 3.0, False, True, False, False, 0),
    ("minecraft:coal_ore", 74, 3.0, 3.0, False, True, False, False, 0),
    ("minecraft:oak_log", 76, 2.0, 2.0, False, True, False, False, 0),
    ("minecraft:water", 34, 100.0, 100.0, False, False, True, True, 0),
    ("minecraft:lava", 50, 100.0, 100.0, False, False, True, True, 15),
    ("minecraft:bedrock", 33, -1.0, 3600000.0, False, True, False, False, 0),
    ("minecraft:diamond_ore", 80, 3.0, 3.0, False, True, False, False, 0),
    ("minecraft:diamond_block", 82, 5.0, 6.0, False, True, False, False, 0),
    ("minecraft:glowstone", 428, 0.3, 0.3, False, True, True, False, 15),
    ("minecraft:torch", 1376, 0.0, 0.0, False, False, True, False, 14),
]


class BlockRegistry:
    """
    Registry of all Minecraft block states.

    Maps state IDs (int) to BlockInfo objects for O(1) lookup.
    Can be populated from Minecraft's data generator output or
    falls back to the built-in minimal registry.
    """

    # Max state ID for array-based lookup (covers all vanilla states)
    _MAX_STATE_ID = 25000

    def __init__(self) -> None:
        # Array-based lookup for speed: index = state_id
        self._by_state_id: list[BlockInfo | None] = [None] * self._MAX_STATE_ID
        # Name to first state ID mapping
        self._by_name: dict[str, int] = {}
        # Air block sentinel
        self._air: BlockInfo = BlockInfo(
            name="minecraft:air",
            state_id=0,
            hardness=0.0,
            blast_resistance=0.0,
            is_air=True,
            is_solid=False,
            is_transparent=True,
            is_fluid=False,
            luminance=0,
        )
        self._register_builtins()

    def _register_builtins(self) -> None:
        """Register the built-in block definitions."""
        for row in _BUILTIN_BLOCKS:
            name, state_id, hardness, blast, is_air, is_solid, is_trans, is_fluid, lum = row
            info = BlockInfo(
                name=name,
                state_id=state_id,
                hardness=hardness,
                blast_resistance=blast,
                is_air=is_air,
                is_solid=is_solid,
                is_transparent=is_trans,
                is_fluid=is_fluid,
                luminance=lum,
            )
            self._register(info)

    def _register(self, info: BlockInfo) -> None:
        """Register a single BlockInfo."""
        if 0 <= info.state_id < self._MAX_STATE_ID:
            self._by_state_id[info.state_id] = info
        if info.name not in self._by_name:
            self._by_name[info.name] = info.state_id

    def load_from_json(self, json_path: Path) -> int:
        """
        Load block data from a Minecraft data generator JSON file.

        The expected format is the output of Minecraft's data generator:
        {
          "minecraft:stone": {
            "states": [
              {"id": 1, "default": true, "properties": {}}
            ],
            "properties": {}
          },
          ...
        }

        Args:
            json_path: Path to blocks.json

        Returns:
            Number of block states registered.
        """
        import orjson

        with open(json_path, "rb") as f:
            data = orjson.loads(f.read())

        count = 0
        # Hardness data is not in the basic blocks.json — use defaults
        hardness_defaults: dict[str, float] = {
            "air": 0.0,
            "stone": 1.5,
            "grass_block": 0.6,
            "dirt": 0.5,
            "cobblestone": 2.0,
            "bedrock": -1.0,
            "water": 100.0,
            "lava": 100.0,
            "sand": 0.5,
            "gravel": 0.6,
            "oak_log": 2.0,
            "coal_ore": 3.0,
            "iron_ore": 3.0,
            "gold_ore": 3.0,
            "diamond_ore": 3.0,
            "diamond_block": 5.0,
        }
        fluid_names = {
            "minecraft:water",
            "minecraft:lava",
            "minecraft:flowing_water",
            "minecraft:flowing_lava",
        }
        air_names = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air"}

        for block_name, block_data in data.items():
            short = block_name.removeprefix("minecraft:")
            hardness = hardness_defaults.get(short, 1.0)
            is_air = block_name in air_names
            is_fluid = block_name in fluid_names
            is_solid = not is_air and not is_fluid

            for state in block_data.get("states", []):
                state_id = state["id"]
                props = state.get("properties", {})
                info = BlockInfo(
                    name=block_name,
                    state_id=state_id,
                    hardness=hardness,
                    blast_resistance=hardness * 5,
                    is_air=is_air,
                    is_solid=is_solid,
                    is_transparent=is_air or is_fluid,
                    is_fluid=is_fluid,
                    luminance=0,
                    properties_json=json.dumps(props),
                )
                self._register(info)
                count += 1

        return count

    def get_by_state_id(self, state_id: int) -> BlockInfo:
        """
        Get BlockInfo by state ID.

        Args:
            state_id: Block state ID

        Returns:
            BlockInfo, or air if state_id is 0 or unknown.
        """
        if state_id == 0:
            return self._air
        if 0 < state_id < self._MAX_STATE_ID:
            result = self._by_state_id[state_id]
            if result is not None:
                return result
        return self._air

    def get_by_name(self, name: str) -> BlockInfo | None:
        """
        Get the default BlockInfo for a block name.

        Args:
            name: Block name (with or without 'minecraft:' prefix)

        Returns:
            BlockInfo or None if not found.
        """
        if not name.startswith("minecraft:"):
            name = "minecraft:" + name
        state_id = self._by_name.get(name)
        if state_id is not None:
            return self.get_by_state_id(state_id)
        return None

    def is_solid(self, state_id: int) -> bool:
        """Check if a block state is solid."""
        return self.get_by_state_id(state_id).is_solid

    def is_air(self, state_id: int) -> bool:
        """Check if a block state is air."""
        info = self._by_state_id[state_id] if 0 < state_id < self._MAX_STATE_ID else None
        return info is None or info.is_air

    def is_fluid(self, state_id: int) -> bool:
        """Check if a block state is a fluid."""
        return self.get_by_state_id(state_id).is_fluid

    def __len__(self) -> int:
        return sum(1 for s in self._by_state_id if s is not None)

    def __repr__(self) -> str:
        return f"BlockRegistry(states={len(self)}, names={len(self._by_name)})"


# Global singleton registry
_global_registry: BlockRegistry | None = None


def get_block_registry() -> BlockRegistry:
    """Get the global block registry, initializing it if needed."""
    global _global_registry
    if _global_registry is None:
        _global_registry = BlockRegistry()
    return _global_registry


def load_block_registry(json_path: Path) -> BlockRegistry:
    """
    Load block data from a JSON file and return the populated registry.

    This also sets the global registry singleton.

    Args:
        json_path: Path to Minecraft blocks.json data

    Returns:
        Populated BlockRegistry
    """
    global _global_registry
    registry = BlockRegistry()
    registry.load_from_json(json_path)
    _global_registry = registry
    return registry
