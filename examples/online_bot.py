"""
Online-mode bot example — Microsoft OAuth2 authentication.

Demonstrates:
- MicrosoftAuth device-code flow
- Connecting to an online-mode server
- Caching the auth profile to avoid re-authenticating every run

Usage:
    python examples/online_bot.py --host play.example.com
"""

import asyncio
import argparse
import json
import os
from pathlib import Path

from mindpy import Bot, EventTypes, Event
from mindpy.logging import setup_logging, get_logger
from mindpy.protocol.auth import MicrosoftAuth, AuthProfile

setup_logging(level="INFO")
logger = get_logger(__name__)

CACHE_PATH = Path.home() / ".config" / "mindpy" / "auth_cache.json"


def load_cached_profile() -> AuthProfile | None:
    """Load a previously saved auth profile from disk."""
    if not CACHE_PATH.exists():
        return None
    try:
        data = json.loads(CACHE_PATH.read_text())
        profile = AuthProfile.from_dict(data)
        logger.info(f"Loaded cached profile for {profile.username}")
        return profile
    except Exception as e:
        logger.warning(f"Could not load auth cache: {e}")
        return None


def save_profile(profile: AuthProfile) -> None:
    """Save an auth profile to disk for reuse."""
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(profile.to_dict()))
    logger.info(f"Auth profile cached to {CACHE_PATH}")


async def authenticate(force_reauth: bool = False) -> AuthProfile:
    """Authenticate with Microsoft. Uses cache if available."""
    if not force_reauth:
        profile = load_cached_profile()
        if profile is not None:
            return profile

    logger.info("Starting Microsoft Device Code authentication...")
    async with MicrosoftAuth() as auth:
        profile = await auth.device_flow_auth()

    logger.info(f"Authenticated as: {profile.username} ({profile.uuid})")
    save_profile(profile)
    return profile


async def main(args: argparse.Namespace) -> None:
    # Authenticate
    profile = await authenticate(force_reauth=args.reauth)

    # Create bot
    bot = Bot(
        host=args.host,
        port=args.port,
        username=profile.username,
        auth_profile=profile,
        online_mode=True,
        protocol_version=769,   # 1.21+
    )

    @bot.on(EventTypes.BOT_CONNECTED)
    async def on_connected(event: Event) -> None:
        logger.info(f"Online as {profile.username}")

    @bot.on(EventTypes.BOT_SPAWNED)
    async def on_spawn(event: Event) -> None:
        x, y, z = bot.state.position
        logger.info(f"Spawned at ({x:.0f}, {y:.0f}, {z:.0f})")
        await bot.chat(f"Hi! I'm {profile.username}, an online-mode MindPy bot.")

    @bot.on(EventTypes.CHAT_MESSAGE)
    async def on_chat(event: Event) -> None:
        raw = event.data.get("raw", "")
        if profile.username in raw:
            return
        logger.info(f"[CHAT] {raw}")

    @bot.on(EventTypes.BOT_DISCONNECTED)
    async def on_disconnect(event: Event) -> None:
        reason = event.data.get("reason", "")
        logger.info(f"Disconnected: {reason}")

    logger.info(f"Connecting to {args.host}:{args.port} (online mode)")
    try:
        async with bot:
            await bot.run()
    except KeyboardInterrupt:
        logger.info("Stopped by user")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="MindPy online-mode bot")
    parser.add_argument("--host",   default="play.example.com")
    parser.add_argument("--port",   type=int, default=25565)
    parser.add_argument("--reauth", action="store_true",
                        help="Force re-authentication, ignoring cache")
    asyncio.run(main(parser.parse_args()))
