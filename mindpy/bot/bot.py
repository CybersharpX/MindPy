from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, Callable, TYPE_CHECKING

from mindpy.events import EventBus, Event, EventTypes
from mindpy.events.event import EventPriority
from mindpy.config import Config
from mindpy.plugins import PluginManager
from mindpy.logging import get_logger
from mindpy.protocol.connection import MinecraftConnection
from mindpy.protocol.login import LoginOrchestrator
from mindpy.protocol.codec import ProtocolRegistry
from mindpy.protocol.states import ConnectionState
from mindpy.protocol.packets import PacketDirection
import mindpy.protocol.versions  # ensure all versions are registered

if TYPE_CHECKING:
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
    dimension: str = 'minecraft:overworld'
    game_mode: int = 0      # 0=survival, 1=creative, 2=adventure, 3=spectator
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
        host: str = 'localhost',
        port: int = 25565,
        username: str = 'MindPyBot',
        password: Optional[str] = None,
        config: Optional[Config] = None,
        auth_profile: Optional['AuthProfile'] = None,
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

        self.state = BotState()
        self._running = False
        self._reconnect_attempts = 0
        self._max_reconnect_attempts: int = self.config.get(
            'bot.max_reconnect_attempts', 5
        )
        self._reconnect_delay: float = self.config.get(
            'bot.reconnect_delay', 5.0
        )

        # Protocol layer — created fresh on each connect()
        self._connection: Optional[Any] = None  # MinecraftConnection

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
            self.logger.warning('Bot is already connected')
            return

        self.logger.info(f'Connecting to {self.host}:{self.port} as {self.username}')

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
                f'Detected server version: {server_info.version_name} '
                f'(protocol {detected_version})'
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
            await self.event_bus.publish(Event(
                event_type=EventTypes.BOT_CONNECTED,
                data={'host': self.host, 'port': self.port, 'username': self.username},
                source='bot',
            ))

            self.logger.info('Successfully connected and logged in')

        except Exception as e:
            self.logger.error(f'Failed to connect: {e}')
            if self._connection:
                try:
                    await self._connection.close()
                except Exception:
                    pass
                self._connection = None
            await self._handle_connection_error(e)
            raise ConnectionError(f'Connection failed: {e}') from e

    async def disconnect(self) -> None:
        """Gracefully disconnect from the server."""
        if not self.state.connected:
            self.logger.warning('Bot is not connected')
            return

        self.logger.info('Disconnecting from server')
        self._running = False

        # Close the protocol connection
        if self._connection:
            try:
                await self._connection.close()
            except Exception as e:
                self.logger.debug(f'Error closing connection: {e}')
            self._connection = None

        self.state.connected = False

        # Publish BEFORE stopping bus so handlers receive the event
        await self.event_bus.publish(Event(
            event_type=EventTypes.BOT_DISCONNECTED,
            data={'host': self.host, 'port': self.port, 'username': self.username},
            source='bot',
        ))

        await self.event_bus.stop()
        self.logger.info('Disconnected')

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
                f'Reconnecting in {actual_delay:.1f}s '
                f'(attempt {attempt}/{self._max_reconnect_attempts})'
            )
            await self.event_bus.publish(Event(
                event_type=EventTypes.BOT_RECONNECTING,
                data={'attempt': attempt, 'delay': actual_delay},
                source='bot',
            ))

            await asyncio.sleep(actual_delay)

            try:
                if self.state.connected:
                    await self.disconnect()
                await self.connect()
                self._reconnect_attempts = 0
                return  # Success
            except Exception as e:
                self.logger.error(f'Reconnect attempt {attempt} failed: {e}')

        self.logger.error('All reconnect attempts exhausted')
        await self._handle_connection_error(
            Exception('max_reconnect_attempts_reached')
        )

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
                    self.logger.warning('Connection dropped — attempting reconnect')
                    self.state.connected = False
                    await self.reconnect()

            except asyncio.CancelledError:
                self.logger.info('Bot run cancelled')
                break
            except Exception as e:
                self.logger.error(f'Error in bot main loop: {e}')
                await self._handle_connection_error(e)
                await self.reconnect()

    # ------------------------------------------------------------------
    # Context manager
    # ------------------------------------------------------------------

    async def __aenter__(self) -> 'Bot':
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

        # KeepAlive — must respond immediately
        ka_cls = pkt(play, cb, 0x00)  # v47
        # Try version-specific IDs
        for _pid in (0x26, 0x24, 0x20, 0x21, 0x1F, 0x00):
            _cls = pkt(play, cb, _pid)
            if _cls is not None and hasattr(_cls, 'keep_alive_id'):
                ka_cls = _cls
                break

        if ka_cls:
            @conn.on_packet(ka_cls)
            async def _handle_keepalive(packet: Any) -> None:
                """Auto-respond to KeepAlive packets."""
                ka_resp_cls = pkt(play, sb, 0x00)
                for _pid in (0x18, 0x15, 0x11, 0x10, 0x0B, 0x00):
                    _r = pkt(play, sb, _pid)
                    if _r is not None and hasattr(_r, 'keep_alive_id'):
                        ka_resp_cls = _r
                        break
                if ka_resp_cls:
                    try:
                        await conn.send_packet(
                            ka_resp_cls(keep_alive_id=packet.keep_alive_id)
                        )
                    except Exception as e:
                        self.logger.debug(f'KeepAlive response failed: {e}')

        # PlayerPositionAndLook — forced teleport from server
        for _pid in (0x40, 0x3C, 0x39, 0x34, 0x08):
            _cls = pkt(play, cb, _pid)
            if _cls is not None and hasattr(_cls, 'teleport_id'):
                @conn.on_packet(_cls)
                async def _handle_position_look(packet: Any) -> None:
                    """Update position from server-forced teleport."""
                    flags = getattr(packet, 'flags', 0)
                    # flags bit mask: 0x01=x rel, 0x02=y rel, 0x04=z rel,
                    #                 0x08=yaw rel, 0x10=pitch rel
                    self.state.x = (
                        self.state.x + packet.x if flags & 0x01 else packet.x
                    )
                    self.state.y = (
                        self.state.y + packet.y if flags & 0x02 else packet.y
                    )
                    self.state.z = (
                        self.state.z + packet.z if flags & 0x04 else packet.z
                    )
                    self.state.yaw = (
                        self.state.yaw + packet.yaw if flags & 0x08 else packet.yaw
                    )
                    self.state.pitch = (
                        self.state.pitch + packet.pitch
                        if flags & 0x10 else packet.pitch
                    )

                    # Send TeleportConfirm if supported
                    tel_id = getattr(packet, 'teleport_id', None)
                    if tel_id is not None:
                        confirm_cls = pkt(play, sb, 0x00)
                        if confirm_cls and hasattr(confirm_cls, 'teleport_id'):
                            try:
                                await conn.send_packet(
                                    confirm_cls(teleport_id=tel_id)
                                )
                            except Exception:
                                pass

                    await self.event_bus.publish(Event(
                        event_type=EventTypes.BOT_POSITION_CHANGED,
                        data={
                            'x': self.state.x, 'y': self.state.y, 'z': self.state.z,
                            'yaw': self.state.yaw, 'pitch': self.state.pitch,
                        },
                        source='bot',
                    ))
                break

        # UpdateHealth
        for _pid in (0x06, 0x52):
            _cls = pkt(play, cb, _pid)
            if _cls is not None and hasattr(_cls, 'health'):
                @conn.on_packet(_cls)
                async def _handle_health(packet: Any) -> None:
                    """Update health/hunger and publish event."""
                    self.state.health = packet.health
                    self.state.hunger = getattr(packet, 'food', self.state.hunger)
                    self.state.saturation = getattr(
                        packet, 'food_saturation', self.state.saturation
                    )
                    await self.event_bus.publish(Event(
                        event_type=EventTypes.BOT_HEALTH_CHANGED,
                        data={
                            'health': self.state.health,
                            'hunger': self.state.hunger,
                            'saturation': self.state.saturation,
                        },
                        source='bot',
                    ))
                    if self.state.health <= 0:
                        await self.event_bus.publish(Event(
                            event_type=EventTypes.BOT_DIED,
                            data={},
                            source='bot',
                        ))
                break

        # JoinGame
        for _pid in (0x2B, 0x28, 0x23, 0x24, 0x01):
            _cls = pkt(play, cb, _pid)
            if _cls is not None and hasattr(_cls, 'entity_id'):
                @conn.on_packet(_cls)
                async def _handle_join_game(packet: Any) -> None:
                    """Cache entity_id, game_mode from JoinGame."""
                    self.state.entity_id = packet.entity_id
                    self.state.game_mode = getattr(packet, 'game_mode', 0)
                    self.state.is_hardcore = getattr(packet, 'is_hardcore', False)
                    self.logger.info(
                        f'Joined game: entity_id={self.state.entity_id}, '
                        f'game_mode={self.state.game_mode}'
                    )
                    await self.event_bus.publish(Event(
                        event_type=EventTypes.BOT_SPAWNED,
                        data={
                            'entity_id': self.state.entity_id,
                            'game_mode': self.state.game_mode,
                        },
                        source='bot',
                    ))
                break

        # Chat messages (JSON)
        for _pid in (0x02, 0x62, 0x60):
            _cls = pkt(play, cb, _pid)
            if _cls is not None and (
                hasattr(_cls, 'json_data') or hasattr(_cls, 'content')
            ):
                @conn.on_packet(_cls)
                async def _handle_chat(packet: Any) -> None:
                    """Forward chat packets as events."""
                    raw = getattr(packet, 'json_data', None) or getattr(
                        packet, 'content', ''
                    )
                    await self.event_bus.publish(Event(
                        event_type=EventTypes.CHAT_MESSAGE,
                        data={'raw': raw, 'position': getattr(packet, 'position', 0)},
                        source='server',
                    ))
                break

        # Disconnect (Play)
        for _pid in (0x40, 0x19, 0x1A, 0x17):
            _cls = pkt(play, cb, _pid)
            if _cls is not None and hasattr(_cls, 'reason'):
                @conn.on_packet(_cls)
                async def _handle_disconnect(packet: Any) -> None:
                    """Handle forced disconnect from server."""
                    self.logger.warning(f'Disconnected by server: {packet.reason}')
                    self.state.connected = False
                    self._running = False
                    await self.event_bus.publish(Event(
                        event_type=EventTypes.BOT_DISCONNECTED,
                        data={'reason': packet.reason, 'host': self.host},
                        source='server',
                    ))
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
            self.logger.warning('Cannot send chat: not connected')
            return

        message = message[:256]  # Server-side limit
        self.logger.debug(f'Chat: {message}')

        from mindpy.protocol.codec import ProtocolRegistry
        from mindpy.protocol.states import ConnectionState
        from mindpy.protocol.packets import PacketDirection

        codec = ProtocolRegistry.get(self.protocol_version)
        # Try common chat serverbound packet IDs
        for _pid in (0x01, 0x04, 0x05):
            cls = codec.registry.get(
                ConnectionState.PLAY, PacketDirection.SERVERBOUND, _pid
            )
            if cls is not None and hasattr(cls, 'message'):
                await self._connection.send_packet(cls(message=message))
                return

        self.logger.warning('No chat packet registered for this protocol version')

    async def say(self, message: str) -> None:
        """Alias for chat()."""
        await self.chat(message)

    async def move_to(
        self,
        x: float, y: float, z: float,
        yaw: float = 0.0, pitch: float = 0.0,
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
        from mindpy.protocol.states import ConnectionState
        from mindpy.protocol.packets import PacketDirection

        codec = ProtocolRegistry.get(self.protocol_version)
        for _pid in (0x12, 0x06, 0x11, 0x13):
            cls = codec.registry.get(
                ConnectionState.PLAY, PacketDirection.SERVERBOUND, _pid
            )
            if cls is not None and hasattr(cls, 'x'):
                await self._connection.send_packet(cls(
                    x=x, y=y, z=z, yaw=yaw, pitch=pitch, on_ground=True,
                ))
                self.state.x = x
                self.state.y = y
                self.state.z = z
                self.state.yaw = yaw
                self.state.pitch = pitch
                return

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

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _handle_connection_error(self, error: Exception) -> None:
        """Publish a BOT_ERROR event for any connection-level exception."""
        await self.event_bus.publish(Event(
            event_type=EventTypes.BOT_ERROR,
            data={'error': str(error), 'error_type': type(error).__name__},
            source='bot',
        ))

    def __repr__(self) -> str:
        return (
            f'Bot(username={self.username!r}, host={self.host!r}, '
            f'connected={self.state.connected})'
        )
