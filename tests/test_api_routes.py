"""
Integration-style tests for FastAPI routes using the real BotManager.
"""

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest


@pytest.fixture
def client() -> tuple[Any, Any]:
    fast_api = pytest.importorskip("fastapi").FastAPI
    test_client = pytest.importorskip("fastapi.testclient").TestClient
    from mindpy.api.routes import setup_routes
    from mindpy.bot.manager import BotManager

    app = fast_api()
    manager = BotManager()
    setup_routes(app, manager)
    return test_client(app), manager


def test_root_and_health_endpoints_report_service_status(client) -> None:
    http, _manager = client

    assert http.get("/").json()["status"] == "running"
    assert http.get("/health").json() == {"status": "healthy"}


def test_create_list_get_and_delete_bot(client) -> None:
    http, manager = client

    created = http.post("/bots", json={"username": "ApiBot", "host": "localhost"}).json()

    assert created["username"] == "ApiBot"
    assert created["connected"] is False
    assert http.get("/bots").json() == [created]
    assert http.get(f"/bots/{created['bot_id']}").json() == created
    assert manager.get_bot(created["bot_id"]) is not None
    assert http.delete(f"/bots/{created['bot_id']}").json() == {"status": "deleted"}
    assert http.get(f"/bots/{created['bot_id']}").status_code == 404


def test_state_inventory_chat_and_move_routes_use_bot_public_api(client) -> None:
    from mindpy.inventory import ItemStack

    http, manager = client
    bot = manager.create_bot(bot_id="bot-1", username="ApiBot")
    bot.state.x, bot.state.y, bot.state.z = 1.0, 65.0, 2.0
    bot.state.health = 12.5
    bot.state.hunger = 17
    bot.inventory.get_player_inventory().set_slot(0, ItemStack("minecraft:stone", 3))

    with (
        patch.object(bot, "chat", new=AsyncMock()) as chat,
        patch.object(bot, "walk_to", new=AsyncMock(return_value=True)) as walk_to,
    ):
        assert http.get("/bots/bot-1/position").json() == {"x": 1.0, "y": 65.0, "z": 2.0}
        assert http.get("/bots/bot-1/health").json() == {"health": 12.5, "max_health": 20.0}
        assert http.get("/bots/bot-1/hunger").json() == {"hunger": 17, "max_hunger": 20.0}
        assert http.get("/bots/bot-1/inventory").json()["items"] == [
            {
                "slot": 0,
                "item_id": "minecraft:stone",
                "count": 3,
                "display_name": "minecraft:stone",
                "nbt": {},
            }
        ]
        assert http.post("/bots/bot-1/chat", json={"message": "hi"}).json() == {"status": "sent"}
        assert http.post("/bots/bot-1/move", json={"x": 4, "y": 70, "z": 5}).json() == {
            "status": "moved"
        }

    chat.assert_awaited_once_with("hi")
    walk_to.assert_awaited_once_with(4.0, 70.0, 5.0)


def test_missing_bot_routes_return_404(client) -> None:
    http, _manager = client

    assert http.get("/bots/missing").status_code == 404
    assert http.post("/bots/missing/chat", json={"message": "hi"}).status_code == 404
    assert http.post("/bots/missing/move", json={"x": 0, "y": 0, "z": 0}).status_code == 404
