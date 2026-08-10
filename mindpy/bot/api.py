"""Public Bot API facades.

These small views keep :class:`mindpy.bot.bot.Bot` from becoming a dumping
ground while still exposing the ergonomic, Mineflayer-style API users expect.
They are intentionally thin: server-authoritative packet work remains in the
protocol layer, while these facades coordinate existing world, inventory,
navigation, and action managers.
"""

from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from mindpy.exceptions import PathNotFound
from mindpy.inventory import EquipmentSlot, Inventory, ItemStack
from mindpy.navigation import Position
from mindpy.world.block_registry import BlockInfo, get_block_registry

if TYPE_CHECKING:
    from collections.abc import Awaitable, Iterable

    from mindpy.bot.bot import Bot
    from mindpy.world import Chunk


def normalize_identifier(value: str) -> str:
    """Return a Minecraft identifier with a namespace."""
    return value if ":" in value else f"minecraft:{value}"


def coerce_position(*args: Any) -> Position:
    """Accept Position, object-with-xyz, tuple/list, or x/y/z arguments."""
    if len(args) == 1:
        value = args[0]
        if isinstance(value, Position):
            return value
        if all(hasattr(value, attr) for attr in ("x", "y", "z")):
            return Position(float(value.x), float(value.y), float(value.z))
        if isinstance(value, (tuple, list)) and len(value) == 3:
            return Position(float(value[0]), float(value[1]), float(value[2]))
    if len(args) == 3:
        return Position(float(args[0]), float(args[1]), float(args[2]))
    raise TypeError("expected Position, (x, y, z), or x, y, z")


@dataclass(frozen=True)
class KnownBlock:
    """A block known from the client-side cache."""

    info: BlockInfo
    position: Position
    confirmed: bool = True
    predicted: bool = False

    @property
    def name(self) -> str:
        return self.info.name

    @property
    def id(self) -> int:
        return self.info.state_id

    @property
    def state(self) -> dict[str, Any]:
        return {"raw": self.info.properties_json}

    @property
    def hardness(self) -> float:
        return self.info.hardness


class PlayerView:
    """Live view of the bot player's own state."""

    def __init__(self, bot: Bot) -> None:
        self._bot = bot

    @property
    def position(self) -> Position:
        return Position(*self._bot.state.position)

    @property
    def rotation(self) -> tuple[float, float]:
        return self._bot.rotation

    @property
    def velocity(self) -> tuple[float, float, float]:
        return self._bot.velocity

    @property
    def health(self) -> float:
        return self._bot.health

    @property
    def food(self) -> int:
        return self._bot.food

    @property
    def hunger(self) -> int:
        return self._bot.food

    @property
    def saturation(self) -> float:
        return self._bot.saturation

    @property
    def experience(self) -> int:
        return self._bot.experience

    @property
    def level(self) -> int:
        return self._bot.level

    @property
    def game_mode(self) -> int:
        return self._bot.game_mode

    @property
    def dimension(self) -> str:
        return self._bot.dimension

    @property
    def effects(self) -> dict[str, Any]:
        return self._bot.state.effects


class WorldView:
    """High-level world cache access with explicit known-state semantics."""

    def __init__(self, bot: Bot) -> None:
        self._bot = bot
        self.block_entities: dict[tuple[int, int, int], dict[str, Any]] = {}
        self.biomes: dict[tuple[int, int, int], str] = {}
        self.time: int = 0
        self.weather: str = "clear"
        self.world_border: dict[str, Any] | None = None

    def get_block(self, *position: Any) -> KnownBlock | None:
        pos = coerce_position(*position)
        if not self.is_loaded(pos):
            return None
        info = self._bot.blocks.get_block(pos)
        return KnownBlock(info=info, position=pos) if info else None

    def set_block(self, position: Any, block: str | int | BlockInfo) -> KnownBlock:
        pos = coerce_position(position)
        if isinstance(block, int):
            state_id = block
        elif isinstance(block, BlockInfo):
            state_id = block.state_id
        else:
            info = get_block_registry().get_by_name(normalize_identifier(block))
            state_id = info.state_id if info else 0
        self._bot.blocks.set_block_state(pos, state_id)
        info = get_block_registry().get_by_state_id(state_id)
        return KnownBlock(info=info, position=pos, confirmed=False, predicted=True)

    def is_loaded(self, *position: Any) -> bool:
        pos = coerce_position(*position)
        cx, cz = self._bot.chunks.position_to_chunk(pos)
        return self._bot.chunks.get_chunk(cx, cz) is not None

    def get_chunk(
        self,
        chunk_x: int | Position | tuple[float, float, float],
        chunk_z: int | None = None,
    ) -> Chunk | None:
        if chunk_z is None:
            pos = coerce_position(chunk_x)
            chunk_x, chunk_z = self._bot.chunks.position_to_chunk(pos)
        return self._bot.chunks.get_chunk(int(chunk_x), int(chunk_z))

    @property
    def dimension(self) -> str:
        return self._bot.dimension


class NavigationView:
    """Pathfinding and path following facade."""

    def __init__(self, bot: Bot) -> None:
        self._bot = bot

    async def find_path(self, target: Any, start: Any | None = None) -> list[Position]:
        start_pos = coerce_position(start) if start is not None else self._bot.player.position
        target_pos = coerce_position(target)
        return await self._bot.pathfinder.find_path(
            start_pos,
            target_pos,
            is_walkable=lambda pos: (
                self._bot.blocks.is_walkable(pos) or not self._bot.world.is_loaded(pos)
            ),
        )

    async def follow(self, path: Iterable[Position], timeout: float | None = None) -> bool:
        async def _follow() -> bool:
            reached_any = False
            for waypoint in path:
                reached_any = True
                await asyncio.sleep(0)
                if not await self._bot.walk_to(waypoint.x, waypoint.y, waypoint.z):
                    return False
            return reached_any

        if timeout is None:
            return await _follow()
        return await asyncio.wait_for(_follow(), timeout)

    async def goto(self, target: Any, timeout: float = 30.0) -> bool:
        path = await self.find_path(target)
        if not path:
            raise PathNotFound("No path found", {"target": target})
        return await self.follow(path[1:] or path, timeout=timeout)


class EquipmentView:
    """Convenient equipment slot access."""

    def __init__(self, inventory: Any) -> None:
        self._inventory = inventory

    def get(self, slot: str | EquipmentSlot) -> ItemStack | None:
        equipment_slot = slot if isinstance(slot, EquipmentSlot) else EquipmentSlot(slot)
        return self._inventory.get_equipment(equipment_slot)

    @property
    def main_hand(self) -> ItemStack | None:
        return self.get(EquipmentSlot.MAIN_HAND)

    @property
    def offhand(self) -> ItemStack | None:
        return self.get(EquipmentSlot.OFF_HAND)

    @property
    def helmet(self) -> ItemStack | None:
        return self.get(EquipmentSlot.HEAD)

    @property
    def chestplate(self) -> ItemStack | None:
        return self.get(EquipmentSlot.CHEST)

    @property
    def leggings(self) -> ItemStack | None:
        return self.get(EquipmentSlot.LEGS)

    @property
    def boots(self) -> ItemStack | None:
        return self.get(EquipmentSlot.FEET)


class ContainerSession:
    """Async context manager for an opened container."""

    def __init__(self, bot: Bot, position: Position) -> None:
        self._bot = bot
        self.position = position

    def __await__(self):
        return self._bot._open_container_now(
            self.position.x,
            self.position.y,
            self.position.z,
        ).__await__()

    async def __aenter__(self) -> ContainerSession:
        await self._bot._open_container_now(self.position.x, self.position.y, self.position.z)
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self._bot.close_container()

    @property
    def inventory(self) -> Inventory | None:
        return self._bot.chests.get_chest_inventory()

    async def deposit(self, item_id: str, count: int | None = None) -> int:
        if count is None:
            return await self._bot.deposit(item_id)
        player_inventory = self._bot.inventory.get_player_inventory()
        available = min(count, player_inventory.count_item(normalize_identifier(item_id)))
        transferred, _ = await self._bot.chests.transfer_to_chest(
            ItemStack(normalize_identifier(item_id), available),
            player_inventory,
        )
        return transferred

    async def withdraw(self, item_id: str, count: int) -> int:
        return await self._bot.withdraw(item_id, count)


class BotTaskGroup:
    """Tracks bot-owned asyncio tasks for graceful shutdown."""

    def __init__(self) -> None:
        self._tasks: set[asyncio.Task[Any]] = set()

    def create(self, awaitable: Awaitable[Any], *, name: str | None = None) -> asyncio.Task[Any]:
        task = asyncio.create_task(awaitable, name=name)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def cancel_all(self) -> None:
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


def yaw_pitch_to(target: Position, origin: Position) -> tuple[float, float]:
    """Compute Minecraft-style yaw and pitch from origin to target."""
    dx = target.x - origin.x
    dy = target.y - origin.y
    dz = target.z - origin.z
    horizontal = math.sqrt(dx * dx + dz * dz)
    yaw = math.degrees(math.atan2(-dx, dz))
    pitch = math.degrees(math.atan2(-dy, horizontal))
    return yaw, pitch
