from __future__ import annotations

import asyncio
import contextlib
import math
import random
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from mindpy.config import Config
from mindpy.events import Event, EventBus, EventTypes
from mindpy.events.event import EventPriority
from mindpy.logging import get_logger
from mindpy.plugins import PluginManager
from mindpy.protocol.codec import ProtocolRegistry
from mindpy.protocol.connection import MinecraftConnection
from mindpy.protocol.login import LoginOrchestrator
from mindpy.protocol.packets import PacketDirection
from mindpy.protocol.states import ConnectionState

if TYPE_CHECKING:
    from collections.abc import Callable

    from mindpy.protocol.auth import AuthProfile


# ---------------------------------------------------------------------------
# Bot state
# ---------------------------------------------------------------------------


@dataclass
class BotState:
    """Immutable snapshot of the bot's current in-game state."""

    connected: bool = False
    # Vitals
    health: float = 20.0
    hunger: int = 20
    saturation: float = 5.0
    experience: int = 0
    level: int = 0
    # Position
    x: float = 0.0
    y: float = 64.0
    z: float = 0.0
    yaw: float = 0.0
    pitch: float = 0.0
    on_ground: bool = True
    # World
    dimension: str = "minecraft:overworld"
    game_mode: int = 0  # 0=survival, 1=creative, 2=adventure, 3=spectator
    entity_id: int = -1
    is_hardcore: bool = False

    @property
    def position(self) -> tuple[float, float, float]:
        """Convenience accessor returning (x, y, z)."""
        return self.x, self.y, self.z


# ---------------------------------------------------------------------------
# Bot
# ---------------------------------------------------------------------------


class Bot:
    """
    Main bot class for MindPy.

    Connects to a Minecraft server, manages the event bus and plugin
    system, and exposes a clean async API for all bot operations.

    Usage (offline mode)::

        async with Bot('localhost', username='MyBot') as bot:
            await bot.chat('Hello!')

    Usage (online mode with Microsoft auth)::

        from mindpy.protocol.auth import MicrosoftAuth
        async with MicrosoftAuth() as auth:
            profile = await auth.device_flow_auth()
        async with Bot('mc.example.com', auth_profile=profile) as bot:
            await bot.chat('Hello!')
    """

    # Default Minecraft protocol version (1.20.4)
    DEFAULT_PROTOCOL_VERSION = 765

    def __init__(
        self,
        host: str = "localhost",
        port: int = 25565,
        username: str = "MindPyBot",
        password: str | None = None,
        config: Config | None = None,
        auth_profile: AuthProfile | None = None,
        protocol_version: int = DEFAULT_PROTOCOL_VERSION,
        online_mode: bool = False,
        view_distance: int = 10,
    ) -> None:
        """
        Initialize the bot.

        Args:
            host: Server host address.
            port: Server port (default: 25565).
            username: Bot username (offline mode) or display name hint.
            password: Unused — kept for backward compatibility.
            config: Optional Config object.
            auth_profile: Microsoft auth profile for online mode.
            protocol_version: Minecraft protocol version to use.
            online_mode: Enable online-mode (Microsoft OAuth2) authentication.
            view_distance: Client-reported view distance (chunks).
        """
        self.host = host
        self.port = port
        self.username = username
        self.auth_profile = auth_profile
        self.protocol_version = protocol_version
        self.online_mode = online_mode and auth_profile is not None
        self.view_distance = view_distance

        self.config = config or Config()
        self.event_bus = EventBus()
        self.plugin_manager = PluginManager(self.event_bus)
        self.logger = get_logger(__name__)
        self.bot_id = username

        from mindpy.crafting import CraftingManager
        from mindpy.inventory import InventoryManager
        from mindpy.inventory.chest import ChestInteraction
        from mindpy.mining import Miner
        from mindpy.navigation import MovementController, PathFinder, Position
        from mindpy.world import BlockManager, ChunkManager, EntityManager

        self.movement = MovementController()
        self.pathfinder = PathFinder()
        self.inventory = InventoryManager()
        self.crafting = CraftingManager()
        self.chests = ChestInteraction()
        self.miner = Miner()
        self.chunks = ChunkManager()
        self.blocks = BlockManager()
        self.blocks.set_chunk_manager(self.chunks)
        self.entities = EntityManager()
        self._position_type = Position

        self.state = BotState()
        self._running = False
        self._reconnect_attempts = 0
        self._max_reconnect_attempts: int = self.config.get("bot.max_reconnect_attempts", 5)
        self._reconnect_delay: float = self.config.get("bot.reconnect_delay", 5.0)

        # Protocol layer — created fresh on each connect()
        self._connection: Any | None = None  # MinecraftConnection

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def connect(self) -> None:
        """
        Connect to the Minecraft server and complete the login sequence.

        Raises:
            ConnectionError: If the TCP connection or login fails.
        """
        if self.state.connected:
            self.logger.warning("Bot is already connected")
            return

        self.logger.info(f"Connecting to {self.host}:{self.port} as {self.username}")

        try:
            # Auto-detect server protocol version via ping
            temp_conn = MinecraftConnection(
                host=self.host,
                port=self.port,
                protocol_version=self.protocol_version,
                registry=ProtocolRegistry.get(self.protocol_version).registry,
            )
            await temp_conn.connect()
            orchestrator = LoginOrchestrator(
                connection=temp_conn,
                username=self.username,
                auth_profile=self.auth_profile,
                online_mode=self.online_mode,
            )
            server_info = await orchestrator.ping()
            await temp_conn.close()

            # Use detected protocol version
            detected_version = server_info.protocol_version
            self.logger.info(
                f"Detected server version: {server_info.version_name} "
                f"(protocol {detected_version})"
            )
            self.protocol_version = detected_version

            # Resolve codec for detected protocol version
            codec = ProtocolRegistry.get(self.protocol_version)

            # Create and connect the low-level TCP connection
            conn = MinecraftConnection(
                host=self.host,
                port=self.port,
                protocol_version=self.protocol_version,
                registry=codec.registry,
            )
            await conn.connect()
            self._connection = conn

            # Register packet handlers BEFORE starting login
            self._register_packet_handlers(conn)

            # Run the login state machine
            orchestrator = LoginOrchestrator(
                connection=conn,
                username=self.username,
                auth_profile=self.auth_profile,
                online_mode=self.online_mode,
            )
            await orchestrator.login()

            # Connection is now in PLAY state with read loop running
            self.state.connected = True
            self._running = True
            self._reconnect_attempts = 0

            # Start event bus worker
            await self.event_bus.start()

            # Publish connected event
            await self.event_bus.publish(
                Event(
                    event_type=EventTypes.BOT_CONNECTED,
                    data={"host": self.host, "port": self.port, "username": self.username},
                    source="bot",
                )
            )

            self.logger.info("Successfully connected and logged in")

        except Exception as e:
            self.logger.error(f"Failed to connect: {e}")
            if self._connection:
                with contextlib.suppress(Exception):
                    await self._connection.close()
                self._connection = None
            await self._handle_connection_error(e)
            raise ConnectionError(f"Connection failed: {e}") from e

    async def disconnect(self) -> None:
        """Gracefully disconnect from the server."""
        if not self.state.connected:
            self.logger.warning("Bot is not connected")
            return

        self.logger.info("Disconnecting from server")
        self._running = False

        # Close the protocol connection
        if self._connection:
            try:
                await self._connection.close()
            except Exception as e:
                self.logger.debug(f"Error closing connection: {e}")
            self._connection = None

        self.state.connected = False

        # Publish BEFORE stopping bus so handlers receive the event
        await self.event_bus.publish(
            Event(
                event_type=EventTypes.BOT_DISCONNECTED,
                data={"host": self.host, "port": self.port, "username": self.username},
                source="bot",
            )
        )

        await self.event_bus.stop()
        self.logger.info("Disconnected")

    async def reconnect(self) -> None:
        """
        Attempt to reconnect with exponential backoff and ±5% jitter.

        Tries up to max_reconnect_attempts times. Each failure doubles
        the delay (capped at 60s). Publishes BOT_RECONNECTING events.
        """
        for attempt in range(1, self._max_reconnect_attempts + 1):
            self._reconnect_attempts = attempt
            delay = min(self._reconnect_delay * (2 ** (attempt - 1)), 60.0)
            jitter = delay * 0.1 * (random.random() - 0.5)
            actual_delay = max(0.0, delay + jitter)

            self.logger.info(
                f"Reconnecting in {actual_delay:.1f}s "
                f"(attempt {attempt}/{self._max_reconnect_attempts})"
            )
            await self.event_bus.publish(
                Event(
                    event_type=EventTypes.BOT_RECONNECTING,
                    data={"attempt": attempt, "delay": actual_delay},
                    source="bot",
                )
            )

            await asyncio.sleep(actual_delay)

            try:
                if self.state.connected:
                    await self.disconnect()
                await self.connect()
                self._reconnect_attempts = 0
                return  # Success
            except Exception as e:
                self.logger.error(f"Reconnect attempt {attempt} failed: {e}")

        self.logger.error("All reconnect attempts exhausted")
        await self._handle_connection_error(Exception("max_reconnect_attempts_reached"))

    async def run(self) -> None:
        """
        Run the bot's main loop — blocks until disconnected.

        Connects if not already connected, then simply keeps the
        event loop alive while the background packet reader does the work.
        """
        if not self.state.connected:
            await self.connect()

        while self._running:
            try:
                await asyncio.sleep(0.05)

                # Check if the connection dropped unexpectedly
                if (
                    self._connection is not None
                    and not self._connection.connected
                    and self._running
                ):
                    self.logger.warning("Connection dropped — attempting reconnect")
                    self.state.connected = False
                    await self.reconnect()

            except asyncio.CancelledError:
                self.logger.info("Bot run cancelled")
                break
            except Exception as e:
                self.logger.error(f"Error in bot main loop: {e}")
                await self._handle_connection_error(e)
                await self.reconnect()

    # ------------------------------------------------------------------
    # Context manager
    # ------------------------------------------------------------------

    async def __aenter__(self) -> Bot:
        """Connect when used as an async context manager."""
        await self.connect()
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Disconnect when exiting the async context manager."""
        await self.disconnect()

    # ------------------------------------------------------------------
    # Packet handler registration
    # ------------------------------------------------------------------

    def _register_packet_handlers(self, conn: Any) -> None:
        """
        Register all Play-state packet handlers on the connection.

        Each handler updates BotState and/or publishes an Event.
        """
        cb = PacketDirection.CLIENTBOUND
        sb = PacketDirection.SERVERBOUND
        play = ConnectionState.PLAY

        codec = ProtocolRegistry.get(self.protocol_version)

        # Helper: look up packet class by state/direction/ID for this version
        def pkt(state, direction, pid):
            return codec.registry.get(state, direction, pid)

        def position_look_serverbound_packet():
            for _pid in (0x1B, 0x18, 0x17, 0x15, 0x12, 0x11, 0x06):
                _r = pkt(play, sb, _pid)
                if (
                    _r is not None
                    and hasattr(_r, "x")
                    and hasattr(_r, "yaw")
                    and hasattr(_r, "on_ground")
                ):
                    return _r
            return None

        # KeepAlive — must respond immediately
        ka_cls = pkt(play, cb, 0x00)  # v47
        # Try version-specific IDs
        for _pid in (0x26, 0x24, 0x20, 0x21, 0x1F, 0x00):
            _cls = pkt(play, cb, _pid)
            if _cls is not None and hasattr(_cls, "keep_alive_id"):
                ka_cls = _cls
                break

        if ka_cls:

            @conn.on_packet(ka_cls)
            async def _handle_keepalive(packet: Any) -> None:
                """Auto-respond to KeepAlive packets."""
                ka_resp_cls = pkt(play, sb, 0x00)
                for _pid in (0x18, 0x15, 0x11, 0x10, 0x0B, 0x00):
                    _r = pkt(play, sb, _pid)
                    if _r is not None and hasattr(_r, "keep_alive_id"):
                        ka_resp_cls = _r
                        break
                if ka_resp_cls:
                    try:
                        await conn.send_packet(ka_resp_cls(keep_alive_id=packet.keep_alive_id))
                    except Exception as e:
                        self.logger.debug(f"KeepAlive response failed: {e}")

        # PlayerPositionAndLook — forced teleport from server
        for _pid in (0x40, 0x3E, 0x3C, 0x39, 0x34, 0x08):
            _cls = pkt(play, cb, _pid)
            if _cls is not None and hasattr(_cls, "teleport_id"):

                @conn.on_packet(_cls)
                async def _handle_position_look(packet: Any) -> None:
                    """Update position from server-forced teleport."""
                    flags = getattr(packet, "flags", 0)
                    # flags bit mask: 0x01=x rel, 0x02=y rel, 0x04=z rel,
                    #                 0x08=yaw rel, 0x10=pitch rel
                    self.state.x = self.state.x + packet.x if flags & 0x01 else packet.x
                    self.state.y = self.state.y + packet.y if flags & 0x02 else packet.y
                    self.state.z = self.state.z + packet.z if flags & 0x04 else packet.z
                    self.state.yaw = self.state.yaw + packet.yaw if flags & 0x08 else packet.yaw
                    self.state.pitch = (
                        self.state.pitch + packet.pitch if flags & 0x10 else packet.pitch
                    )
                    self.movement.set_position(
                        self._position_type(self.state.x, self.state.y, self.state.z)
                    )

                    # Send TeleportConfirm if supported
                    tel_id = getattr(packet, "teleport_id", None)
                    if tel_id is not None:
                        confirm_cls = pkt(play, sb, 0x00)
                        if confirm_cls and hasattr(confirm_cls, "teleport_id"):
                            with contextlib.suppress(Exception):
                                await conn.send_packet(confirm_cls(teleport_id=tel_id))

                    # Vanilla clients immediately echo the accepted position after
                    # a server sync. Some servers keep a joining player half-spawned
                    # until this movement packet arrives.
                    movement_cls = position_look_serverbound_packet()
                    if movement_cls is not None:
                        with contextlib.suppress(Exception):
                            await conn.send_packet(
                                movement_cls(
                                    x=self.state.x,
                                    y=self.state.y,
                                    z=self.state.z,
                                    yaw=self.state.yaw,
                                    pitch=self.state.pitch,
                                    on_ground=True,
                                )
                            )

                    await self.event_bus.publish(
                        Event(
                            event_type=EventTypes.BOT_POSITION_CHANGED,
                            data={
                                "x": self.state.x,
                                "y": self.state.y,
                                "z": self.state.z,
                                "yaw": self.state.yaw,
                                "pitch": self.state.pitch,
                            },
                            source="bot",
                        )
                    )

                break

        # UpdateHealth
        for _pid in (0x06, 0x5B, 0x52):
            _cls = pkt(play, cb, _pid)
            if _cls is not None and hasattr(_cls, "health"):

                @conn.on_packet(_cls)
                async def _handle_health(packet: Any) -> None:
                    """Update health/hunger and publish event."""
                    self.state.health = packet.health
                    self.state.hunger = getattr(packet, "food", self.state.hunger)
                    self.state.saturation = getattr(
                        packet, "food_saturation", self.state.saturation
                    )
                    await self.event_bus.publish(
                        Event(
                            event_type=EventTypes.BOT_HEALTH_CHANGED,
                            data={
                                "health": self.state.health,
                                "hunger": self.state.hunger,
                                "saturation": self.state.saturation,
                            },
                            source="bot",
                        )
                    )
                    if self.state.health <= 0:
                        await self.event_bus.publish(
                            Event(
                                event_type=EventTypes.BOT_DIED,
                                data={},
                                source="bot",
                            )
                        )

                break

        # JoinGame
        for _pid in (0x2B, 0x29, 0x28, 0x23, 0x24, 0x01):
            _cls = pkt(play, cb, _pid)
            if _cls is not None and hasattr(_cls, "entity_id"):

                @conn.on_packet(_cls)
                async def _handle_join_game(packet: Any) -> None:
                    """Cache entity_id, game_mode from JoinGame."""
                    self.state.entity_id = packet.entity_id
                    self.state.game_mode = getattr(packet, "game_mode", 0)
                    self.state.is_hardcore = getattr(packet, "is_hardcore", False)
                    self.logger.info(
                        f"Joined game: entity_id={self.state.entity_id}, "
                        f"game_mode={self.state.game_mode}"
                    )
                    await self.event_bus.publish(
                        Event(
                            event_type=EventTypes.BOT_SPAWNED,
                            data={
                                "entity_id": self.state.entity_id,
                                "game_mode": self.state.game_mode,
                            },
                            source="bot",
                        )
                    )

                break

        # Chat messages (JSON)
        for _pid in (0x02, 0x69, 0x62, 0x60):
            _cls = pkt(play, cb, _pid)
            if _cls is not None and (hasattr(_cls, "json_data") or hasattr(_cls, "content")):

                @conn.on_packet(_cls)
                async def _handle_chat(packet: Any) -> None:
                    """Forward chat packets as events."""
                    raw = getattr(packet, "json_data", None) or getattr(packet, "content", "")
                    await self.event_bus.publish(
                        Event(
                            event_type=EventTypes.CHAT_MESSAGE,
                            data={"raw": raw, "position": getattr(packet, "position", 0)},
                            source="server",
                        )
                    )

                break

        # Disconnect (Play)
        for _pid in (0x40, 0x1B, 0x19, 0x1A, 0x17):
            _cls = pkt(play, cb, _pid)
            if _cls is not None and hasattr(_cls, "reason"):

                @conn.on_packet(_cls)
                async def _handle_disconnect(packet: Any) -> None:
                    """Handle forced disconnect from server."""
                    self.logger.warning(f"Disconnected by server: {packet.reason}")
                    self.state.connected = False
                    self._running = False
                    await self.event_bus.publish(
                        Event(
                            event_type=EventTypes.BOT_DISCONNECTED,
                            data={"reason": packet.reason, "host": self.host},
                            source="server",
                        )
                    )

                break

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    async def chat(self, message: str) -> None:
        """
        Send a chat message to the server.

        Args:
            message: The message to send (max 256 chars, truncated if longer).
        """
        if not self.state.connected or self._connection is None:
            self.logger.warning("Cannot send chat: not connected")
            return

        message = message[:256]  # Server-side limit
        self.logger.debug(f"Chat: {message}")

        from mindpy.protocol.codec import ProtocolRegistry
        from mindpy.protocol.packets import PacketDirection
        from mindpy.protocol.states import ConnectionState

        codec = ProtocolRegistry.get(self.protocol_version)
        # Try common chat serverbound packet IDs
        for _pid in (0x01, 0x04, 0x05):
            cls = codec.registry.get(ConnectionState.PLAY, PacketDirection.SERVERBOUND, _pid)
            if cls is not None and hasattr(cls, "message"):
                await self._connection.send_packet(cls(message=message))
                return

        self.logger.warning("No chat packet registered for this protocol version")

    async def say(self, message: str) -> None:
        """Alias for chat()."""
        await self.chat(message)

    async def whisper(self, target: str, message: str) -> None:
        """
        Send a private message to a player.

        Args:
            target: Player name to whisper to
            message: Message to send
        """
        await self.chat(f"/tell {target} {message}")

    async def command(self, command: str) -> None:
        """
        Execute a server command.

        Args:
            command: Command to execute (without leading /)
        """
        await self.chat(f"/{command}")

    async def move_to(
        self,
        x: float,
        y: float,
        z: float,
        yaw: float = 0.0,
        pitch: float = 0.0,
    ) -> None:
        """
        Send a position update to the server.

        Args:
            x, y, z: Target world coordinates.
            yaw: Horizontal rotation (degrees).
            pitch: Vertical rotation (degrees).
        """
        if not self.state.connected or self._connection is None:
            return

        from mindpy.protocol.codec import ProtocolRegistry
        from mindpy.protocol.packets import PacketDirection
        from mindpy.protocol.states import ConnectionState

        codec = ProtocolRegistry.get(self.protocol_version)
        for _pid in (0x1B, 0x18, 0x17, 0x15, 0x12, 0x11, 0x06):
            cls = codec.registry.get(ConnectionState.PLAY, PacketDirection.SERVERBOUND, _pid)
            if cls is not None and hasattr(cls, "x"):
                await self._connection.send_packet(
                    cls(
                        x=x,
                        y=y,
                        z=z,
                        yaw=yaw,
                        pitch=pitch,
                        on_ground=True,
                    )
                )
                self.state.x = x
                self.state.y = y
                self.state.z = z
                self.state.yaw = yaw
                self.state.pitch = pitch
                self.movement.set_position(self._position_type(x, y, z))
                return

        self.state.x = x
        self.state.y = y
        self.state.z = z
        self.state.yaw = yaw
        self.state.pitch = pitch
        self.movement.set_position(self._position_type(x, y, z))

    async def walk_to(self, x: float, y: float, z: float, timeout: float = 30.0) -> bool:
        """Navigate to a position using the local movement controller."""
        target = self._position_type(x, y, z)
        reached = await self.movement.move_to(target, timeout=timeout)
        if reached:
            self.state.x = x
            self.state.y = y
            self.state.z = z
            await self.move_to(x, y, z, self.state.yaw, self.state.pitch)
        return reached

    async def look_at(self, x: float, y: float, z: float) -> None:
        """Rotate the bot to face a world coordinate."""
        dx = x - self.state.x
        dy = y - self.state.y
        dz = z - self.state.z
        distance_xz = (dx * dx + dz * dz) ** 0.5
        yaw = -math.degrees(math.atan2(dx, dz))
        pitch = -math.degrees(math.atan2(dy, distance_xz))
        await self.move_to(self.state.x, self.state.y, self.state.z, yaw, pitch)

    async def look(self, yaw: float, pitch: float) -> None:
        """
        Set the bot's rotation.

        Args:
            yaw: Horizontal rotation in degrees
            pitch: Vertical rotation in degrees
        """
        await self.move_to(self.state.x, self.state.y, self.state.z, yaw, pitch)

    async def jump(self) -> None:
        """Make the bot jump."""
        await self.movement.jump()

    async def sneak(self, enabled: bool = True) -> None:
        """
        Enable or disable sneaking.

        Args:
            enabled: Whether to sneak
        """
        # This would send the appropriate entity action packet
        self.logger.debug(f"Sneaking: {enabled}")
        await asyncio.sleep(0)

    async def sprint(self, enabled: bool = True) -> None:
        """
        Enable or disable sprinting.

        Args:
            enabled: Whether to sprint
        """
        await self.movement.sprint(enabled)

    async def stop(self) -> None:
        """Stop all movement."""
        await self.movement.stop()

    async def swing_hand(self) -> None:
        """Swing the bot's hand (arm animation)."""
        # This would send the appropriate animation packet
        self.logger.debug("Swinging hand")
        await asyncio.sleep(0)

    async def goto(self, x: float, y: float, z: float, timeout: float = 30.0) -> bool:
        """
        Navigate to a position using pathfinding.

        Args:
            x, y, z: Target coordinates
            timeout: Maximum time to reach target

        Returns:
            True if reached, False if failed
        """
        from mindpy.navigation.movement import Position

        start = Position(self.state.x, self.state.y, self.state.z)
        goal = Position(x, y, z)

        # Use pathfinding to find a path
        path = await self.pathfinder.find_path(
            start,
            goal,
            is_walkable=lambda pos: self.blocks.is_walkable(pos),
        )

        if not path:
            self.logger.warning(f"No path found to ({x}, {y}, {z})")
            return False

        # Follow the path
        for position in path[1:]:  # Skip starting position
            reached = await self.walk_to(position.x, position.y, position.z, timeout / len(path))
            if not reached:
                return False

        return True

    # ------------------------------------------------------------------
    # Entity API
    # ------------------------------------------------------------------

    def get_entity(self, entity_id: str):
        """Get an entity by ID."""
        return self.entities.get_entity(entity_id)

    def find_entities_by_name(self, name: str) -> list:
        """Find entities by name."""
        return [e for e in self.entities._entities.values() if e.name == name]

    def find_entities_by_type(self, entity_type: str) -> list:
        """Find entities by type."""
        from mindpy.world.entities import EntityType

        try:
            et = EntityType(entity_type)
            return self.entities.get_entities_by_type(et)
        except ValueError:
            return []

    def get_nearby_entities(self, radius: float = 20.0) -> list:
        """Get all entities within a radius."""
        from mindpy.navigation.movement import Position

        pos = Position(self.state.x, self.state.y, self.state.z)
        return self.entities.find_entities_in_radius(pos, radius)

    # ------------------------------------------------------------------
    # Block Interaction
    # ------------------------------------------------------------------

    async def break_block(self, x: float, y: float, z: float) -> bool:
        """
        Break a block at the given position.

        Args:
            x, y, z: Block coordinates

        Returns:
            True if successful
        """
        return await self.dig(x, y, z)

    async def place(self, x: float, y: float, z: float, block_type: str) -> bool:
        """
        Place a block at the given position.

        Args:
            x, y, z: Block coordinates
            block_type: Block type to place

        Returns:
            True if successful
        """
        return await self.place_block(x, y, z, block_type)

    async def use(self, x: float, y: float, z: float) -> bool:
        """
        Use (right-click) a block at the given position.

        Args:
            x, y, z: Block coordinates

        Returns:
            True if successful
        """
        # This would send the appropriate use block packet
        self.logger.debug(f"Using block at ({x}, {y}, {z})")
        await asyncio.sleep(0)
        return True

    # ------------------------------------------------------------------
    # Tool and Equipment Management
    # ------------------------------------------------------------------

    async def equip_best_tool(self, block_type: str) -> bool:
        """
        Equip the best tool for mining a block type.

        Args:
            block_type: Block type to mine

        Returns:
            True if a tool was equipped
        """
        from mindpy.inventory.inventory import ItemStack

        # Find all tools in inventory
        tools = []
        for slot in range(36):
            item = self.inventory.get_player_inventory().get_item(slot)
            if item and ("pickaxe" in item.item_id or "shovel" in item.item_id or "axe" in item.item_id):
                tools.append(item)

        if not tools:
            return False

        # Select best tool using miner
        best_tool = self.miner.select_best_tool(block_type, tools)
        if best_tool:
            self.inventory.set_held_item(best_tool)
            return True

        return False

    async def equip_best_weapon(self) -> bool:
        """
        Equip the best weapon available.

        Returns:
            True if a weapon was equipped
        """
        from mindpy.inventory.inventory import ItemStack

        # Find weapons (swords, axes)
        weapons = []
        for slot in range(36):
            item = self.inventory.get_player_inventory().get_item(slot)
            if item and ("sword" in item.item_id or "axe" in item.item_id):
                weapons.append(item)

        if not weapons:
            return False

        # Prefer diamond > iron > stone > wooden
        weapon_priority = ["diamond", "iron", "stone", "wooden"]
        for priority in weapon_priority:
            for weapon in weapons:
                if priority in weapon.item_id:
                    self.inventory.set_held_item(weapon)
                    return True

        return False

    # ------------------------------------------------------------------
    # Combat API
    # ------------------------------------------------------------------

    async def defend(self) -> None:
        """Defensive combat stance - back away and face threats."""
        self.logger.debug("Entering defensive stance")
        await asyncio.sleep(0)

    async def flee(self, direction: tuple[float, float] = (0, -1)) -> bool:
        """
        Flee from current location in a direction.

        Args:
            direction: Direction to flee (x, z)

        Returns:
            True if successful
        """
        dx, dz = direction
        target_x = self.state.x + dx * 10
        target_z = self.state.z + dz * 10
        return await self.goto(target_x, self.state.y, target_z)

    # ------------------------------------------------------------------
    # Resource Gathering
    # ------------------------------------------------------------------

    async def mine(self, block_type: str, amount: int = 1, radius: int = 32) -> int:
        """
        Mine blocks of a specific type.

        Args:
            block_type: Block type to mine (e.g., "diamond_ore")
            amount: Number of blocks to mine
            radius: Search radius for blocks

        Returns:
            Number of blocks mined
        """
        from mindpy.navigation.movement import Position
        from mindpy.world.blocks import BlockType

        mined = 0

        # Try to find the block type enum
        try:
            bt = BlockType(f"minecraft:{block_type}")
        except ValueError:
            try:
                bt = BlockType(block_type)
            except ValueError:
                self.logger.warning(f"Unknown block type: {block_type}")
                return 0

        center = Position(self.state.x, self.state.y, self.state.z)
        blocks = self.blocks.find_blocks_by_type(bt, center, radius)

        for block_pos in blocks[:amount]:
            # Navigate to block
            reached = await self.goto(block_pos.x, block_pos.y, block_pos.z)
            if not reached:
                continue

            # Equip best tool
            await self.equip_best_tool(block_type)

            # Look at block
            await self.look_at(block_pos.x, block_pos.y, block_pos.z)

            # Mine block
            success = await self.dig(block_pos.x, block_pos.y, block_pos.z)
            if success:
                mined += 1

            if mined >= amount:
                break

        return mined

    async def collect(self, item_type: str, amount: int = 1, radius: int = 32) -> int:
        """
        Collect items of a specific type from the ground.

        Args:
            item_type: Item type to collect
            amount: Number of items to collect
            radius: Search radius for items

        Returns:
            Number of items collected
        """
        from mindpy.navigation.movement import Position
        from mindpy.world.entities import EntityType

        collected = 0
        center = Position(self.state.x, self.state.y, self.state.z)

        # Find item entities
        items = self.entities.find_entities_in_radius(center, radius, EntityType.ITEM)

        for item in items[:amount]:
            # Navigate to item
            reached = await self.goto(item.position.x, item.position.y, item.position.z)
            if reached:
                collected += 1

            if collected >= amount:
                break

        return collected

    async def harvest(self, block_type: str, amount: int = 1, radius: int = 32) -> int:
        """
        Harvest blocks (e.g., crops, logs).

        Args:
            block_type: Block type to harvest
            amount: Number of blocks to harvest
            radius: Search radius

        Returns:
            Number of blocks harvested
        """
        return await self.mine(block_type, amount, radius)

    # ------------------------------------------------------------------
    # High-Level Behaviors
    # ------------------------------------------------------------------

    async def explore(self, duration: float = 60.0, radius: int = 50) -> None:
        """
        Explore the surrounding area.

        Args:
            duration: How long to explore (seconds)
            radius: Exploration radius
        """
        import random

        self.logger.info(f"Exploring for {duration}s within {radius} blocks")
        end_time = asyncio.get_event_loop().time() + duration

        while asyncio.get_event_loop().time() < end_time:
            # Pick a random point within radius
            angle = random.random() * 2 * math.pi
            dist = random.random() * radius
            target_x = self.state.x + math.cos(angle) * dist
            target_z = self.state.z + math.sin(angle) * dist

            # Navigate to it
            await self.goto(target_x, self.state.y, target_z, timeout=10.0)

            # Brief pause
            await asyncio.sleep(1.0)

    async def guard(self, position: tuple[float, float, float] | None = None, radius: float = 10.0) -> None:
        """
        Guard a specific position or current location.

        Args:
            position: Position to guard (default: current position)
            radius: Guard radius
        """
        if position is None:
            position = (self.state.x, self.state.y, self.state.z)

        x, y, z = position
        self.logger.info(f"Guarding position ({x}, {y}, {z}) with radius {radius}")

        while self.state.connected:
            # Check for hostile entities
            hostiles = self.entities.get_hostile_entities()
            nearby_hostiles = [e for e in hostiles if e.distance_to(self._position_type(x, y, z)) < radius]

            if nearby_hostiles:
                target = nearby_hostiles[0]
                self.logger.info(f"Hostile detected: {target}")
                await self.attack(target.entity_id)
            else:
                # Return to guard position
                if self._position_type(self.state.x, self.state.y, self.state.z).distance_to(
                    self._position_type(x, y, z)
                ) > radius / 2:
                    await self.goto(x, y, z)

            await asyncio.sleep(1.0)

    async def farm(self, crop_type: str, area_radius: int = 10) -> None:
        """
        Farm crops in the surrounding area.

        Args:
            crop_type: Type of crop to farm
            area_radius: Area to search for crops
        """
        self.logger.info(f"Farming {crop_type} within {area_radius} blocks")

        while self.state.connected:
            # Find mature crops
            harvested = await self.harvest(crop_type, amount=1, radius=area_radius)

            if harvested == 0:
                # No crops found, wait a bit
                await asyncio.sleep(5.0)
            else:
                # Brief pause between harvesting
                await asyncio.sleep(0.5)

    async def build(self, block_type: str, positions: list[tuple[float, float, float]]) -> int:
        """
        Build blocks at specified positions.

        Args:
            block_type: Block type to place
            positions: List of (x, y, z) coordinates

        Returns:
            Number of blocks placed
        """
        placed = 0

        for x, y, z in positions:
            # Navigate to position
            reached = await self.goto(x, y, z, timeout=10.0)
            if not reached:
                continue

            # Place block
            success = await self.place(x, y, z, block_type)
            if success:
                placed += 1

        return placed

    # ------------------------------------------------------------------
    # Tasks and Concurrency
    # ------------------------------------------------------------------

    def create_task(self, coro) -> asyncio.Task:
        """
        Create a background task for the bot.

        Args:
            coro: Coroutine to run as a task

        Returns:
            Task object
        """
        return asyncio.create_task(coro, name=f"mindpy-bot-task-{self.bot_id}")

    async def wait_for(self, coro, timeout: float | None = None):
        """
        Wait for a coroutine to complete with optional timeout.

        Args:
            coro: Coroutine to wait for
            timeout: Optional timeout in seconds

        Returns:
            Result of the coroutine
        """
        if timeout:
            return await asyncio.wait_for(coro, timeout=timeout)
        return await coro

    async def follow(self, entity_id: str, distance: float = 3.0) -> bool:
        """Move near a tracked entity."""
        entity = self.entities.get_entity(entity_id)
        if entity is None:
            return False
        current = self._position_type(self.state.x, self.state.y, self.state.z)
        if current.distance_to(entity.position) <= distance:
            return True
        return await self.walk_to(entity.position.x, entity.position.y, entity.position.z)

    async def dig(self, x: float, y: float, z: float) -> bool:
        """Mine a block at a position and update local block cache on success."""
        from mindpy.mining import BlockTarget

        position = self._position_type(x, y, z)
        block = self.blocks.get_block(position)
        target = BlockTarget(
            position=position,
            block_type=block.name if block else "minecraft:air",
            hardness=block.hardness if block else 0.0,
        )
        success = await self.miner.mine_block(target, self.inventory.get_held_item())
        if success:
            self.blocks.remove_block(position)
        return success

    async def place_block(self, x: float, y: float, z: float, item_id: str) -> bool:
        """Place a block in the local world cache if the item is available."""
        if not self.inventory.has_item(item_id, 1):
            return False
        self.inventory.get_player_inventory().remove_item(item_id, 1)
        self.blocks.set_block_state(self._position_type(x, y, z), 1)
        return True

    async def attack(self, entity_id: str) -> bool:
        """Mark an attack against a tracked entity and publish an event."""
        entity = self.entities.get_entity(entity_id)
        if entity is None:
            return False
        await self.event_bus.publish(
            Event(
                event_type=EventTypes.ENTITY_DAMAGED,
                data={"entity_id": entity_id},
                source="bot",
            )
        )
        return True

    async def equip(self, item_id: str, slot: Any) -> bool:
        """Equip an item from inventory into an equipment slot."""
        from mindpy.inventory import EquipmentSlot, ItemStack

        equipment_slot = slot if isinstance(slot, EquipmentSlot) else EquipmentSlot(slot)
        item = self.inventory.find_item(item_id)
        if item is None:
            return False
        return self.inventory.equip_item(ItemStack(item_id=item.item_id, count=1), equipment_slot)

    async def craft(self, recipe_id: str, count: int = 1) -> bool:
        """Craft an item using the registered crafting recipes."""
        return await self.crafting.craft(recipe_id, self.inventory.get_player_inventory(), count)

    async def withdraw(self, item_id: str, count: int) -> int:
        """Withdraw items from the currently open chest."""
        return await self.chests.withdraw(item_id, count, self.inventory.get_player_inventory())

    async def deposit(self, item_id: str | None = None) -> int:
        """Deposit inventory items into the currently open chest."""
        return await self.chests.deposit_all(self.inventory.get_player_inventory(), item_id)

    async def open_container(self, x: float, y: float, z: float) -> bool:
        """
        Open a container at the given position.

        Args:
            x, y, z: Container position

        Returns:
            True if successful
        """
        return await self.chests.open_chest((x, y, z))

    async def close_container(self) -> bool:
        """
        Close the currently open container.

        Returns:
            True if successful
        """
        return await self.chests.close_chest()

    # ------------------------------------------------------------------
    # State accessors (backward-compatible)
    # ------------------------------------------------------------------

    def get_position(self) -> tuple[float, float, float]:
        """Get the bot's current (x, y, z) position."""
        return self.state.position

    def get_health(self) -> float:
        """Get the bot's current health."""
        return self.state.health

    def get_hunger(self) -> int:
        """Get the bot's current hunger."""
        return self.state.hunger

    def is_connected(self) -> bool:
        """Check if the bot is currently connected."""
        return self.state.connected

    # ------------------------------------------------------------------
    # Property-based access
    # ------------------------------------------------------------------

    @property
    def position(self) -> tuple[float, float, float]:
        """Get the bot's current position."""
        return self.state.position

    @property
    def health(self) -> float:
        """Get the bot's current health."""
        return self.state.health

    @property
    def food(self) -> int:
        """Get the bot's current food level."""
        return self.state.hunger

    @property
    def saturation(self) -> float:
        """Get the bot's current saturation."""
        return self.state.saturation

    @property
    def experience(self) -> int:
        """Get the bot's current experience."""
        return self.state.experience

    @property
    def level(self) -> int:
        """Get the bot's current level."""
        return self.state.level

    @property
    def game_mode(self) -> int:
        """Get the bot's current game mode."""
        return self.state.game_mode

    @property
    def dimension(self) -> str:
        """Get the bot's current dimension."""
        return self.state.dimension

    @property
    def rotation(self) -> tuple[float, float]:
        """Get the bot's rotation (yaw, pitch)."""
        return (self.state.yaw, self.state.pitch)

    @property
    def velocity(self) -> tuple[float, float, float]:
        """Get the bot's velocity (not yet implemented)."""
        return (0.0, 0.0, 0.0)

    # ------------------------------------------------------------------
    # Fluent event subscription
    # ------------------------------------------------------------------

    def on(
        self,
        event_type: str,
        priority: EventPriority = EventPriority.NORMAL,
    ) -> Callable:
        """
        Decorator to subscribe a coroutine to a bot event.

        Args:
            event_type: Event type pattern (wildcards supported, e.g. 'player.*').
            priority: Handler priority (default NORMAL).

        Returns:
            Decorator that registers the handler and returns the function.

        Example::

            @bot.on('player.chat')
            async def on_chat(event: Event) -> None:
                print(event.data['message'])
        """

        def decorator(fn: Callable) -> Callable:
            self.event_bus.subscribe(event_type, fn, priority)
            return fn

        return decorator

    def off(self, event_type: str, handler: Callable) -> None:
        """
        Unsubscribe a handler from an event type.

        Args:
            event_type: Event type to unsubscribe from
            handler: Handler function to remove
        """
        self.event_bus.unsubscribe(event_type, handler)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _handle_connection_error(self, error: Exception) -> None:
        """Publish a BOT_ERROR event for any connection-level exception."""
        await self.event_bus.publish(
            Event(
                event_type=EventTypes.BOT_ERROR,
                data={"error": str(error), "error_type": type(error).__name__},
                source="bot",
            )
        )

    def __repr__(self) -> str:
        return (
            f"Bot(username={self.username!r}, host={self.host!r}, "
            f"connected={self.state.connected})"
        )
