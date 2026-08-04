"""
Simple bot example — offline mode.

Demonstrates:
- Connecting to a server with async context manager
- Subscribing to events with @bot.on()
- Responding to chat messages
- Sending position-based status
"""

import asyncio
from mindpy import Bot, EventTypes, Event
from mindpy.logging import setup_logging, get_logger

setup_logging(level="INFO")
logger = get_logger(__name__)


async def main() -> None:
    bot = Bot(
        host="localhost",
        port=25565,
        username="SimpleBot",
        protocol_version=765,    # 1.20.4 — change to match your server
    )

    @bot.on(EventTypes.BOT_CONNECTED)
    async def on_connected(event: Event) -> None:
        logger.info("Connected to server")

    @bot.on(EventTypes.BOT_SPAWNED)
    async def on_spawn(event: Event) -> None:
        logger.info(f"Spawned as entity {bot.state.entity_id} at {bot.state.position}")
        await bot.chat("SimpleBot online! 👋")

    @bot.on(EventTypes.CHAT_MESSAGE)
    async def on_chat(event: Event) -> None:
        raw: str = event.data.get("raw", "")

        # Ignore own messages (simplistic check)
        if bot.username in raw:
            return

        logger.info(f"[CHAT] {raw}")

        lower = raw.lower()
        if "hello" in lower or "hi " in lower:
            await bot.chat("Hello! 👋")
        elif "status" in lower:
            x, y, z = bot.state.position
            await bot.chat(
                f"HP {bot.state.health:.0f}/20 | "
                f"Food {bot.state.hunger}/20 | "
                f"Pos ({x:.0f}, {y:.0f}, {z:.0f})"
            )
        elif "where" in lower:
            x, y, z = bot.state.position
            await bot.chat(f"I'm at ({x:.0f}, {y:.0f}, {z:.0f})")

    @bot.on(EventTypes.BOT_HEALTH_CHANGED)
    async def on_health(event: Event) -> None:
        hp = event.data["health"]
        if hp <= 5.0:
            logger.warning(f"Low health: {hp}")
            await bot.chat("Help! I'm almost dead! ❤️")

    @bot.on(EventTypes.BOT_DIED)
    async def on_death(event: Event) -> None:
        logger.warning("Bot died")
        await bot.chat("I died... 💀")

    @bot.on(EventTypes.BOT_DISCONNECTED)
    async def on_disconnect(event: Event) -> None:
        reason = event.data.get("reason", "unknown")
        logger.info(f"Disconnected: {reason}")

    logger.info(f"Starting SimpleBot → {bot.host}:{bot.port}")

    try:
        async with bot:
            await bot.run()
    except KeyboardInterrupt:
        logger.info("Stopped by user")


if __name__ == "__main__":
    asyncio.run(main())
