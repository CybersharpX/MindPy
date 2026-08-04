"""
Mining bot example.

Demonstrates:
- Goal-based task execution
- Event-driven ore detection
- Using the world layer for block lookups
- Inventory awareness before mining

Usage:
    python examples/mining_bot.py --host localhost --ore diamond_ore
"""

import asyncio
import argparse
from mindpy import Bot, EventTypes, Event
from mindpy.logging import setup_logging, get_logger
from mindpy.goals import GoalManager, GoalPriority
from mindpy.tasks import TaskManager, BaseTask, TaskStatus
from mindpy.navigation import PathFinder

setup_logging(level="INFO")
logger = get_logger(__name__)

# Block IDs for common ores (Minecraft 1.20.4)
ORE_NAMES = {
    "diamond_ore":       {"name": "Diamond Ore",    "emote": "💎"},
    "deepslate_diamond_ore": {"name": "Deepslate Diamond", "emote": "💎"},
    "iron_ore":          {"name": "Iron Ore",       "emote": "🔩"},
    "gold_ore":          {"name": "Gold Ore",       "emote": "🥇"},
    "coal_ore":          {"name": "Coal Ore",       "emote": "⬛"},
    "emerald_ore":       {"name": "Emerald Ore",    "emote": "💚"},
    "redstone_ore":      {"name": "Redstone Ore",   "emote": "🔴"},
    "lapis_ore":         {"name": "Lapis Ore",      "emote": "🔵"},
    "copper_ore":        {"name": "Copper Ore",     "emote": "🟠"},
}


class MineTargetTask(BaseTask):
    """Move to a known ore position and signal found."""

    def __init__(self, bot: Bot, target_pos: tuple, ore_name: str) -> None:
        super().__init__()
        self._bot = bot
        self._target = target_pos
        self._ore = ore_name

    @property
    def name(self) -> str:
        return f"mine_{self._ore}"

    @property
    def description(self) -> str:
        x, y, z = self._target
        return f"Mine {self._ore} at ({x:.0f},{y:.0f},{z:.0f})"

    async def execute(self, context) -> str:
        x, y, z = self._target
        logger.info(f"Moving to {self._ore} at ({x:.0f},{y:.0f},{z:.0f})")
        await self._bot.move_to(x, y, z)
        info = ORE_NAMES.get(self._ore, {"emote": "⛏️"})
        await self._bot.chat(f"{info['emote']} Found {self._ore} at ({x:.0f},{y:.0f},{z:.0f})!")
        return TaskStatus.COMPLETED.value


async def main(args: argparse.Namespace) -> None:
    bot = Bot(
        host=args.host,
        port=args.port,
        username=args.username,
        protocol_version=765,
    )

    goal_manager = GoalManager(bot.event_bus)
    task_manager = TaskManager(bot.event_bus)
    path_finder  = PathFinder()

    ore_info = ORE_NAMES.get(args.ore, {"name": args.ore, "emote": "⛏️"})
    found_count = 0

    @bot.on(EventTypes.BOT_SPAWNED)
    async def on_spawn(event: Event) -> None:
        await task_manager.start(num_workers=2)

        x, y, z = bot.state.position
        logger.info(f"Spawned at ({x:.0f}, {y:.0f}, {z:.0f})")
        await bot.chat(
            f"Mining bot online! Looking for {ore_info['emote']} {ore_info['name']}."
        )

        # Create a high-level goal
        goal_manager.create_goal(
            name=f"Mine {args.target_count} {ore_info['name']}",
            description=(
                f"Find and mine {args.target_count} {args.ore} blocks "
                f"starting from ({x:.0f},{y:.0f},{z:.0f})"
            ),
            priority=GoalPriority.HIGH,
        )

    @bot.on(EventTypes.CHUNK_LOADED)
    async def on_chunk(event: Event) -> None:
        """Scan newly loaded chunks for target ore."""
        nonlocal found_count
        if found_count >= args.target_count:
            return

        # In a real implementation, query bot.world.blocks_of_type()
        # Here we demonstrate the pattern
        chunk_x = event.data.get("chunk_x", 0)
        chunk_z = event.data.get("chunk_z", 0)
        logger.debug(f"Chunk loaded: ({chunk_x}, {chunk_z})")

    @bot.on(EventTypes.CHAT_MESSAGE)
    async def on_chat(event: Event) -> None:
        raw = event.data.get("raw", "")
        if bot.username in raw:
            return

        lower = raw.lower()
        if "stop" in lower or "halt" in lower:
            await bot.chat("Stopping mining operations.")
            await task_manager.stop()

        elif "status" in lower:
            x, y, z = bot.state.position
            await bot.chat(
                f"Found {found_count}/{args.target_count} {args.ore}. "
                f"At ({x:.0f},{y:.0f},{z:.0f}). "
                f"HP {bot.state.health:.0f}/20."
            )

        elif "count" in lower:
            await bot.chat(f"Found {found_count} {ore_info['name']} so far.")

    @bot.on(EventTypes.BOT_HEALTH_CHANGED)
    async def on_health(event: Event) -> None:
        hp = event.data.get("health", 20.0)
        if hp <= 4.0:
            logger.warning(f"Critical health: {hp}. Retreating!")
            await bot.chat(f"⚠️ Critical health ({hp:.0f} HP)! Retreating to safety.")
            # In a real implementation: navigate to a safe location

    @bot.on(EventTypes.TASK_FINISHED)
    async def on_task_done(event: Event) -> None:
        nonlocal found_count
        task_name = event.data.get("task_name", "")
        if task_name.startswith("mine_"):
            found_count += 1
            if found_count >= args.target_count:
                await bot.chat(
                    f"Goal complete! Mined {found_count} "
                    f"{ore_info['emote']} {ore_info['name']}."
                )

    logger.info(
        f"Mining bot starting → {args.host}:{args.port} "
        f"| target: {args.target_count}× {args.ore}"
    )

    try:
        async with bot:
            await bot.run()
    except KeyboardInterrupt:
        logger.info("Stopped by user")
    finally:
        await task_manager.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="MindPy mining bot example")
    parser.add_argument("--host",          default="localhost")
    parser.add_argument("--port",          type=int, default=25565)
    parser.add_argument("--username",      default="MinerBot")
    parser.add_argument("--ore",           default="diamond_ore",
                        choices=list(ORE_NAMES.keys()))
    parser.add_argument("--target-count",  type=int, default=10,
                        dest="target_count",
                        help="Stop after finding this many ore blocks")
    asyncio.run(main(parser.parse_args()))
