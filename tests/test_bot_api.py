"""
Tests for the enhanced Bot API methods.

Tests high-level API methods like chat, movement, block interaction,
tool management, combat, resource gathering, and behaviors.
"""

import asyncio
import contextlib
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from mindpy.bot.bot import Bot
from mindpy.events import Event, EventTypes
from mindpy.inventory.inventory import ItemStack
from mindpy.navigation.movement import Position
from mindpy.world.entities import Entity, EntityType


class TestBotChatAPI:
    """Test chat-related API methods."""

    @pytest.mark.asyncio
    async def test_whisper(self) -> None:
        """whisper() should send a /tell command."""
        bot = Bot()
        bot.state.connected = True
        bot._connection = AsyncMock()

        with patch.object(bot, "chat", new_callable=AsyncMock) as mock_chat:
            await bot.whisper("Player", "Hello")
            mock_chat.assert_called_once_with("/tell Player Hello")

    @pytest.mark.asyncio
    async def test_command(self) -> None:
        """command() should send a command with / prefix."""
        bot = Bot()
        bot.state.connected = True
        bot._connection = AsyncMock()

        with patch.object(bot, "chat", new_callable=AsyncMock) as mock_chat:
            await bot.command("time set day")
            mock_chat.assert_called_once_with("/time set day")


class TestBotMovementAPI:
    """Test movement-related API methods."""

    @pytest.mark.asyncio
    async def test_look(self) -> None:
        """look() should set rotation."""
        bot = Bot()
        bot.state.connected = True
        bot._connection = AsyncMock()

        with patch.object(bot, "move_to", new_callable=AsyncMock) as mock_move:
            await bot.look(90.0, 45.0)
            mock_move.assert_called_once()

    @pytest.mark.asyncio
    async def test_jump(self) -> None:
        """jump() should trigger jump action."""
        bot = Bot()
        with patch.object(bot.movement, "jump", new_callable=AsyncMock) as mock_jump:
            await bot.jump()
            mock_jump.assert_called_once()

    @pytest.mark.asyncio
    async def test_sneak(self) -> None:
        """sneak() should toggle sneaking."""
        bot = Bot()
        await bot.sneak(True)
        # Just ensure it doesn't raise

    @pytest.mark.asyncio
    async def test_sprint(self) -> None:
        """sprint() should toggle sprinting."""
        bot = Bot()
        with patch.object(bot.movement, "sprint", new_callable=AsyncMock) as mock_sprint:
            await bot.sprint(True)
            mock_sprint.assert_called_once_with(True)

    @pytest.mark.asyncio
    async def test_stop(self) -> None:
        """stop() should stop movement."""
        bot = Bot()
        with patch.object(bot.movement, "stop", new_callable=AsyncMock) as mock_stop:
            await bot.stop()
            mock_stop.assert_called_once()

    @pytest.mark.asyncio
    async def test_swing_hand(self) -> None:
        """swing_hand() should trigger hand animation."""
        bot = Bot()
        await bot.swing_hand()
        # Just ensure it doesn't raise

    @pytest.mark.asyncio
    async def test_goto_with_pathfinding(self) -> None:
        """goto() should use pathfinding to navigate."""
        bot = Bot()
        bot.state.x = 0.0
        bot.state.y = 64.0
        bot.state.z = 0.0

        with (
            patch.object(bot.pathfinder, "find_path", new_callable=AsyncMock) as mock_find,
            patch.object(bot, "walk_to", new_callable=AsyncMock) as mock_walk,
        ):
            mock_find.return_value = [Position(0, 64, 0), Position(10, 64, 10)]
            mock_walk.return_value = True

            result = await bot.goto(10.0, 64.0, 10.0)

            assert result is True
            mock_find.assert_called_once()
            mock_walk.assert_called()


class TestBotEntityAPI:
    """Test entity-related API methods."""

    def test_get_entity(self) -> None:
        """get_entity() should return entity by ID."""
        bot = Bot()
        mock_entity = MagicMock()
        bot.entities.get_entity = MagicMock(return_value=mock_entity)

        result = bot.get_entity("test_id")
        assert result == mock_entity

    def test_find_entities_by_name(self) -> None:
        """find_entities_by_name() should filter by name."""
        bot = Bot()
        mock_entity = MagicMock()
        mock_entity.name = "Steve"
        bot.entities._entities = {"id1": mock_entity}

        results = bot.find_entities_by_name("Steve")
        assert len(results) == 1
        assert results[0] == mock_entity

    def test_find_entities_by_type(self) -> None:
        """find_entities_by_type() should filter by type."""
        bot = Bot()
        bot.entities.get_entities_by_type = MagicMock(return_value=[])

        bot.find_entities_by_type("zombie")

    def test_get_nearby_entities(self) -> None:
        """get_nearby_entities() should return entities within radius."""
        bot = Bot()
        bot.state.x = 0.0
        bot.state.y = 64.0
        bot.state.z = 0.0
        bot.entities.find_entities_in_radius = MagicMock(return_value=[])

        results = bot.get_nearby_entities(20.0)
        assert isinstance(results, list)


class TestBotBlockInteraction:
    """Test block interaction methods."""

    @pytest.mark.asyncio
    async def test_break_block(self) -> None:
        """break_block() should alias to dig()."""
        bot = Bot()
        with patch.object(bot, "dig", new_callable=AsyncMock) as mock_dig:
            mock_dig.return_value = True
            result = await bot.break_block(1.0, 64.0, 1.0)
            assert result is True
            mock_dig.assert_called_once_with(1.0, 64.0, 1.0)

    @pytest.mark.asyncio
    async def test_place(self) -> None:
        """place() should alias to place_block()."""
        bot = Bot()
        with patch.object(bot, "place_block", new_callable=AsyncMock) as mock_place:
            mock_place.return_value = True
            result = await bot.place(1.0, 64.0, 1.0, "stone")
            assert result is True
            mock_place.assert_called_once_with(1.0, 64.0, 1.0, "stone")

    @pytest.mark.asyncio
    async def test_use(self) -> None:
        """use() should trigger block interaction."""
        bot = Bot()
        await bot.use(1.0, 64.0, 1.0)


class TestBotToolManagement:
    """Test tool and equipment management."""

    @pytest.mark.asyncio
    async def test_equip_best_tool(self) -> None:
        """equip_best_tool() should select best tool for block."""
        bot = Bot()
        bot.inventory.get_player_inventory = MagicMock()
        bot.inventory.set_held_item = MagicMock()
        bot.miner.select_best_tool = MagicMock(return_value=None)

        await bot.equip_best_tool("stone")

    @pytest.mark.asyncio
    async def test_equip_best_weapon(self) -> None:
        """equip_best_weapon() should select best weapon."""
        bot = Bot()
        bot.inventory.get_player_inventory = MagicMock()
        bot.inventory.set_held_item = MagicMock()

        await bot.equip_best_weapon()


class TestBotCombatAPI:
    """Test combat-related API methods."""

    @pytest.mark.asyncio
    async def test_defend(self) -> None:
        """defend() should enter defensive stance."""
        bot = Bot()
        await bot.defend()
        # Just ensure it doesn't raise

    @pytest.mark.asyncio
    async def test_flee(self) -> None:
        """flee() should move away from current location."""
        bot = Bot()
        bot.state.x = 0.0
        bot.state.y = 64.0
        bot.state.z = 0.0

        with patch.object(bot, "goto", new_callable=AsyncMock) as mock_goto:
            mock_goto.return_value = True
            result = await bot.flee((0, -1))
            assert result is True


class TestBotResourceGathering:
    """Test resource gathering methods."""

    @pytest.mark.asyncio
    async def test_mine(self) -> None:
        """mine() should find and mine blocks."""
        bot = Bot()
        bot.state.x = 0.0
        bot.state.y = 64.0
        bot.state.z = 0.0
        bot.blocks.find_blocks_by_type = MagicMock(return_value=[])
        bot.equip_best_tool = AsyncMock()
        bot.look_at = AsyncMock()
        bot.dig = AsyncMock(return_value=True)

        result = await bot.mine("stone", amount=1)
        assert isinstance(result, int)

    @pytest.mark.asyncio
    async def test_collect(self) -> None:
        """collect() should find and collect items."""
        bot = Bot()
        bot.state.x = 0.0
        bot.state.y = 64.0
        bot.state.z = 0.0
        bot.entities.find_entities_in_radius = MagicMock(return_value=[])
        bot.goto = AsyncMock(return_value=True)

        result = await bot.collect("diamond", amount=1)
        assert isinstance(result, int)

    @pytest.mark.asyncio
    async def test_harvest(self) -> None:
        """harvest() should alias to mine."""
        bot = Bot()
        with patch.object(bot, "mine", new_callable=AsyncMock) as mock_mine:
            mock_mine.return_value = 5
            result = await bot.harvest("wheat", amount=5)
            assert result == 5


class TestBotHighLevelBehaviors:
    """Test high-level behavior methods."""

    @pytest.mark.asyncio
    async def test_explore(self) -> None:
        """explore() should move randomly in area."""
        bot = Bot()
        bot.state.connected = True
        bot.state.x = 0.0
        bot.state.y = 64.0
        bot.state.z = 0.0

        with patch.object(bot, "goto", new_callable=AsyncMock) as mock_goto:
            mock_goto.return_value = True

            # Explore for very short duration
            await bot.explore(duration=0.1, radius=5)

            # Should have attempted to move somewhere
            assert mock_goto.called

    @pytest.mark.asyncio
    async def test_guard(self) -> None:
        """guard() should watch for hostiles."""
        bot = Bot()
        bot.state.connected = True
        bot.state.x = 0.0
        bot.state.y = 64.0
        bot.state.z = 0.0
        bot.entities.get_hostile_entities = MagicMock(return_value=[])
        bot.attack = AsyncMock()
        bot.goto = AsyncMock(return_value=True)

        # Guard for very short duration
        task = asyncio.create_task(bot.guard(radius=10))
        await asyncio.sleep(0.1)
        task.cancel()

        with contextlib.suppress(asyncio.CancelledError):
            await task

    @pytest.mark.asyncio
    async def test_farm(self) -> None:
        """farm() should harvest crops."""
        bot = Bot()
        bot.state.connected = True
        bot.harvest = AsyncMock(return_value=0)

        # Farm for very short duration
        task = asyncio.create_task(bot.farm("wheat", area_radius=5))
        await asyncio.sleep(0.1)
        task.cancel()

        with contextlib.suppress(asyncio.CancelledError):
            await task

    @pytest.mark.asyncio
    async def test_build(self) -> None:
        """build() should place blocks at positions."""
        bot = Bot()
        bot.goto = AsyncMock(return_value=True)
        bot.place = AsyncMock(return_value=True)

        positions = [(1, 64, 1), (2, 64, 2), (3, 64, 3)]
        result = await bot.build("stone", positions)

        assert result >= 0


class TestBotTasksAndConcurrency:
    """Test task and concurrency management."""

    @pytest.mark.asyncio
    async def test_create_task(self) -> None:
        """create_task() should create asyncio task."""
        bot = Bot()

        async def dummy():
            await asyncio.sleep(0.1)

        task = bot.create_task(dummy())
        assert isinstance(task, asyncio.Task)
        task.cancel()

    @pytest.mark.asyncio
    async def test_wait_for(self) -> None:
        """wait_for() should wait for coroutine with timeout."""
        bot = Bot()

        async def fast():
            return "done"

        result = await bot.wait_for(fast(), timeout=1.0)
        assert result == "done"


class TestBotEventAPI:
    """Test event API enhancements."""

    def test_off_unsubscribes_handler(self) -> None:
        """off() should unsubscribe a handler."""
        bot = Bot()

        async def handler(event: Event) -> None:
            pass

        bot.event_bus.subscribe = MagicMock()
        bot.event_bus.unsubscribe = MagicMock()

        bot.on("test.event")(handler)
        bot.off("test.event", handler)

        bot.event_bus.unsubscribe.assert_called_once()

    @pytest.mark.asyncio
    async def test_on_supports_programmatic_alias_registration(self) -> None:
        bot = Bot()
        received = []

        async def handler(event: Event) -> None:
            received.append(event)

        bot.on("chat", handler)
        await bot.event_bus.publish(Event(event_type=EventTypes.CHAT_MESSAGE, data={"raw": "hi"}))

        assert len(received) == 1


class TestBotContainerAPI:
    """Test container interaction methods."""

    @pytest.mark.asyncio
    async def test_open_container(self) -> None:
        """open_container() should open a container."""
        bot = Bot()
        bot.chests.open_chest = AsyncMock(return_value=True)

        result = await bot.open_container(1.0, 64.0, 1.0)
        assert result is True

    @pytest.mark.asyncio
    async def test_close_container(self) -> None:
        """close_container() should close the current container."""
        bot = Bot()
        bot.chests.close_chest = AsyncMock(return_value=True)

        result = await bot.close_container()
        assert result is True

    @pytest.mark.asyncio
    async def test_open_container_context_manager(self) -> None:
        bot = Bot()

        async with bot.open_container((1, 64, 1)) as container:
            assert bot.chests.is_chest_open()
            assert container.inventory is not None

        assert not bot.chests.is_chest_open()


class TestBotProperties:
    """Test property-based accessors."""

    def test_position_property(self) -> None:
        """position property should return tuple."""
        bot = Bot()
        bot.state.x = 1.0
        bot.state.y = 2.0
        bot.state.z = 3.0

        assert bot.position == (1.0, 2.0, 3.0)

    def test_health_property(self) -> None:
        """health property should return health."""
        bot = Bot()
        bot.state.health = 15.0

        assert bot.health == 15.0

    def test_food_property(self) -> None:
        """food property should return hunger."""
        bot = Bot()
        bot.state.hunger = 18

        assert bot.food == 18

    def test_saturation_property(self) -> None:
        """saturation property should return saturation."""
        bot = Bot()
        bot.state.saturation = 3.0

        assert bot.saturation == 3.0

    def test_experience_property(self) -> None:
        """experience property should return experience."""
        bot = Bot()
        bot.state.experience = 100

        assert bot.experience == 100

    def test_level_property(self) -> None:
        """level property should return level."""
        bot = Bot()
        bot.state.level = 5

        assert bot.level == 5

    def test_game_mode_property(self) -> None:
        """game_mode property should return game mode."""
        bot = Bot()
        bot.state.game_mode = 1

        assert bot.game_mode == 1

    def test_dimension_property(self) -> None:
        """dimension property should return dimension."""
        bot = Bot()
        bot.state.dimension = "minecraft:overworld"

        assert bot.dimension == "minecraft:overworld"

    def test_rotation_property(self) -> None:
        """rotation property should return yaw, pitch."""
        bot = Bot()
        bot.state.yaw = 90.0
        bot.state.pitch = 45.0

        assert bot.rotation == (90.0, 45.0)

    def test_velocity_property(self) -> None:
        """velocity property should return velocity."""
        bot = Bot()

        assert bot.velocity == (0.0, 0.0, 0.0)

    def test_player_world_and_inventory_facades(self) -> None:
        bot = Bot()
        bot.state.x = 4
        bot.state.y = 65
        bot.state.z = -2
        bot.chunks.load_chunk(0, -1)
        bot.world.set_block((4, 64, -2), "stone")
        bot.inventory.get_player_inventory().add_item(ItemStack("minecraft:diamond", 3))

        assert bot.player.position == Position(4, 65, -2)
        assert bot.world.get_block((4, 64, -2)).name == "minecraft:stone"
        assert bot.inventory.contains("diamond", 3)
        assert bot.inventory.find("minecraft:diamond").name == "diamond"

    def test_entity_mapping_queries(self) -> None:
        bot = Bot()
        entity = Entity("z1", EntityType.ZOMBIE, Position(1, 64, 1), name="Zed")
        bot.entities.add_entity(entity)

        assert bot.entities["z1"] is entity
        assert bot.entities.find_by_type("zombie") == [entity]
        assert bot.entities.find_by_name("Zed") == [entity]

    @pytest.mark.asyncio
    async def test_bot_connect_class_factory(self) -> None:
        with patch.object(Bot, "_connect", new_callable=AsyncMock) as mock_connect:
            bot = await Bot.connect(host="example.org", username="FactoryBot")

        assert isinstance(bot, Bot)
        assert bot.host == "example.org"
        assert bot.username == "FactoryBot"
        mock_connect.assert_called_once()

    def test_use_installs_plugin(self) -> None:
        bot = Bot()

        class Plugin:
            def setup(self, installed_bot):
                installed_bot.extra_capability = lambda: "ready"

        plugin = Plugin()

        assert bot.use(plugin) is plugin
        assert bot.extra_capability() == "ready"
