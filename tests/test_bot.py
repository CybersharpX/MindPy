"""
Tests for the Bot class: lifecycle, event bus wiring, packet handlers.
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from mindpy.bot.bot import Bot, BotState
from mindpy.bot.manager import BotManager
from mindpy.events import Event, EventBus
from mindpy.events.event import EventTypes
from mindpy.protocol.codec import ProtocolRegistry
from mindpy.protocol.packets import PacketDirection
from mindpy.protocol.states import ConnectionState

# ---------------------------------------------------------------------------
# BotState
# ---------------------------------------------------------------------------


class TestBotState:
    def test_defaults(self) -> None:
        state = BotState()
        assert state.health == 20.0
        assert state.hunger == 20
        assert state.connected is False
        assert state.position == (0.0, 64.0, 0.0)

    def test_position_property(self) -> None:
        state = BotState(x=1.0, y=2.0, z=3.0)
        assert state.position == (1.0, 2.0, 3.0)


# ---------------------------------------------------------------------------
# Bot init
# ---------------------------------------------------------------------------


class TestBotInit:
    def test_default_init(self) -> None:
        bot = Bot()
        assert bot.host == "localhost"
        assert bot.port == 25565
        assert bot.username == "MindPyBot"
        assert bot.state.connected is False
        assert isinstance(bot.event_bus, EventBus)

    def test_custom_init(self) -> None:
        bot = Bot(host="mc.example.com", port=19132, username="Agent007")
        assert bot.host == "mc.example.com"
        assert bot.port == 19132
        assert bot.username == "Agent007"

    def test_repr(self) -> None:
        bot = Bot(username="TestBot", host="localhost")
        r = repr(bot)
        assert "TestBot" in r
        assert "localhost" in r


# ---------------------------------------------------------------------------
# Bot.on() decorator
# ---------------------------------------------------------------------------


class TestProtocolVersionErrors:
    def test_version_below_minimum_raises(self) -> None:
        """Protocol versions below 47 (1.8) raise ValueError — no fallback."""
        with pytest.raises(ValueError):
            ProtocolRegistry.get(10)  # below minimum supported (47)


class TestBotOnDecorator:

    def test_on_registers_handler(self) -> None:
        bot = Bot()
        received = []

        @bot.on("test.event")
        async def handler(event: Event) -> None:
            received.append(event)

        count = bot.event_bus.get_handler_count("test.event")
        assert count == 1

    def test_on_wildcard(self) -> None:
        bot = Bot()

        @bot.on("bot.*")
        async def catch_all(event: Event) -> None:
            pass

        assert bot.event_bus.get_handler_count() >= 1


# ---------------------------------------------------------------------------
# Bot lifecycle: connect / disconnect (mocked)
# ---------------------------------------------------------------------------


class TestBotLifecycle:
    """Test connect/disconnect using a mocked MinecraftConnection."""

    @pytest.mark.asyncio
    async def test_connect_publishes_event(self) -> None:
        """connect() should publish BOT_CONNECTED after login."""
        bot = Bot()
        received_events = []

        @bot.on(EventTypes.BOT_CONNECTED)
        async def on_connected(event: Event) -> None:
            received_events.append(event)

        # Mock the entire login sequence — patch module-level names in bot.py
        mock_conn = AsyncMock()
        mock_conn.connected = True
        mock_codec = MagicMock()
        mock_codec.registry = MagicMock()
        mock_codec.registry.get.return_value = None
        mock_orch = AsyncMock()

        with (
            patch("mindpy.bot.bot.MinecraftConnection", return_value=mock_conn),
            patch("mindpy.bot.bot.LoginOrchestrator", return_value=mock_orch),
            patch("mindpy.bot.bot.ProtocolRegistry") as mock_reg,
        ):
            mock_reg.get.return_value = mock_codec
            await bot.connect()
            # Give the event bus worker a tick to drain the queue
            await asyncio.sleep(0.05)

        assert bot.state.connected is True
        assert len(received_events) == 1
        assert received_events[0].data["host"] == "localhost"

    @pytest.mark.asyncio
    async def test_disconnect_publishes_event(self) -> None:
        """disconnect() should publish BOT_DISCONNECTED before stopping bus."""
        bot = Bot()
        # Manually simulate connected state
        bot.state.connected = True
        bot._running = True
        bot._connection = AsyncMock()
        await bot.event_bus.start()

        received_events = []

        @bot.on(EventTypes.BOT_DISCONNECTED)
        async def on_disc(event: Event) -> None:
            received_events.append(event)

        await bot.disconnect()

        assert bot.state.connected is False
        assert len(received_events) == 1

    @pytest.mark.asyncio
    async def test_double_connect_warns(self) -> None:
        """Calling connect() when already connected logs a warning."""
        bot = Bot()
        bot.state.connected = True
        # Should return early without raising
        await bot.connect()
        assert bot.state.connected is True  # unchanged

    @pytest.mark.asyncio
    async def test_disconnect_when_not_connected(self) -> None:
        """disconnect() when not connected should not raise."""
        bot = Bot()
        await bot.disconnect()  # no-op, no exception

    @pytest.mark.asyncio
    async def test_context_manager(self) -> None:
        """async with Bot() should connect on enter and disconnect on exit."""
        bot = Bot()

        with (
            patch.object(bot, "connect", new_callable=AsyncMock) as mock_connect,
            patch.object(bot, "disconnect", new_callable=AsyncMock) as mock_disconnect,
        ):
            async with bot as b:
                assert b is bot
                mock_connect.assert_called_once()
            mock_disconnect.assert_called_once()


# ---------------------------------------------------------------------------
# Bot.chat() (mocked connection)
# ---------------------------------------------------------------------------


class TestBotChat:
    @pytest.mark.asyncio
    async def test_chat_not_connected(self) -> None:
        """chat() when not connected should silently return."""
        bot = Bot()
        # Should not raise
        await bot.chat("hello")

    @pytest.mark.asyncio
    async def test_chat_truncates(self) -> None:
        """Messages over 256 chars get truncated before sending."""
        bot = Bot()
        bot.state.connected = True

        mock_conn = AsyncMock()
        bot._connection = mock_conn

        from unittest.mock import patch as _patch

        from mindpy.protocol.codec import ProtocolRegistry

        chat_cls = MagicMock()
        chat_cls.return_value = MagicMock()

        with _patch.object(ProtocolRegistry, "get") as mock_get:
            mock_codec = MagicMock()
            mock_get.return_value = mock_codec
            mock_codec.registry.get.return_value = chat_cls

            long_msg = "a" * 300
            await bot.chat(long_msg)

        # verify the packet was instantiated with ≤256 chars
        if chat_cls.called:
            sent_msg = chat_cls.call_args[1].get("message", "")
            assert len(sent_msg) <= 256


class TestBotHighLevelApi:
    @pytest.mark.asyncio
    async def test_spawn_position_sync_sends_confirm_and_movement_echo(self) -> None:
        bot = Bot(protocol_version=765)
        codec = ProtocolRegistry.get(765)
        position_cls = codec.registry.get(ConnectionState.PLAY, PacketDirection.CLIENTBOUND, 0x3E)
        assert position_cls is not None

        class FakeConnection:
            def __init__(self) -> None:
                self.handlers = {}
                self.sent = []

            def on_packet(self, packet_class):
                def decorator(handler):
                    self.handlers[packet_class] = handler
                    return handler

                return decorator

            async def send_packet(self, packet):
                self.sent.append(packet)

        conn = FakeConnection()
        bot._register_packet_handlers(conn)

        await conn.handlers[position_cls](
            position_cls(x=10.5, y=64.0, z=-2.25, yaw=90.0, pitch=5.0, teleport_id=42)
        )

        assert [type(packet).__name__ for packet in conn.sent] == [
            "TeleportConfirmPacket",
            "PlayerPositionAndLookServerboundPacket",
        ]
        assert conn.sent[0].teleport_id == 42
        assert conn.sent[1].packet_id == 0x18
        assert conn.sent[1].x == 10.5
        assert conn.sent[1].y == 64.0
        assert conn.sent[1].z == -2.25
        assert bot.get_position() == (10.5, 64.0, -2.25)

    @pytest.mark.asyncio
    async def test_walk_to_updates_state(self) -> None:
        bot = Bot()

        reached = await bot.walk_to(1, 65, 2)

        assert reached is True
        assert bot.get_position() == (1, 65, 2)

    @pytest.mark.asyncio
    async def test_place_block_requires_inventory_item(self) -> None:
        from mindpy.inventory import ItemStack

        bot = Bot()
        assert await bot.place_block(1, 64, 1, "minecraft:stone") is False

        bot.inventory.get_player_inventory().add_item(ItemStack("minecraft:stone", 1))

        assert await bot.place_block(1, 64, 1, "minecraft:stone") is True
        assert bot.blocks.get_block_state_id(bot._position_type(1, 64, 1)) == 1


class TestBotManager:
    def test_create_bot_generates_id_when_omitted(self) -> None:
        manager = BotManager()

        bot = manager.create_bot(username="ApiBot")

        assert bot.bot_id
        assert manager.get_bot(bot.bot_id) is bot


# ---------------------------------------------------------------------------
# EventBus integration
# ---------------------------------------------------------------------------


class TestEventBusIntegration:
    @pytest.mark.asyncio
    async def test_event_round_trip(self) -> None:
        """Events published to the bus reach subscribed handlers."""
        bus = EventBus()
        await bus.start()

        received = []

        async def handler(event: Event) -> None:
            received.append(event)

        bus.subscribe("test.ping", handler)
        await bus.publish(Event(event_type="test.ping", data={"val": 42}))
        await asyncio.sleep(0.05)  # let the worker drain

        await bus.stop()
        assert len(received) == 1
        assert received[0].data["val"] == 42

    @pytest.mark.asyncio
    async def test_wildcard_subscription(self) -> None:
        """Wildcard handlers receive all matching events."""
        bus = EventBus()
        await bus.start()

        received = []

        async def catch_all(event: Event) -> None:
            received.append(event)

        bus.subscribe("bot.*", catch_all)
        await bus.publish(Event(event_type="bot.connected"))
        await bus.publish(Event(event_type="bot.disconnected"))
        await bus.publish(Event(event_type="player.chat"))  # should NOT match
        await asyncio.sleep(0.05)

        await bus.stop()
        assert len(received) == 2

    @pytest.mark.asyncio
    async def test_subscription_token_cancel(self) -> None:
        """Cancelling a SubscriptionToken removes the handler."""
        bus = EventBus()
        await bus.start()

        received = []

        async def handler(event: Event) -> None:
            received.append(event)

        token = bus.subscribe("test.x", handler)
        await bus.publish(Event(event_type="test.x"))
        await asyncio.sleep(0.05)

        token.cancel()

        await bus.publish(Event(event_type="test.x"))
        await asyncio.sleep(0.05)

        await bus.stop()
        assert len(received) == 1  # only the first event
