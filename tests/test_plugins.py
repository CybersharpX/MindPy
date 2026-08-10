"""
Tests for plugin metadata, lifecycle, dependency ordering, and discovery.
"""

import sys
from pathlib import Path

import pytest

from mindpy.events import EventBus, EventTypes
from mindpy.plugins.manager import PluginManager
from mindpy.plugins.plugin import Plugin, PluginMetadata


class TrackingPlugin(Plugin):
    events: list[str] = []

    @property
    def metadata(self) -> PluginMetadata:
        return PluginMetadata(
            name="tracking",
            version="1.0.0",
            description="Records lifecycle callbacks",
            author="tests",
        )

    async def on_load(self) -> None:
        await super().on_load()
        self.events.append("load")

    async def on_enable(self) -> None:
        await super().on_enable()
        self.events.append("enable")

    async def on_disable(self) -> None:
        await super().on_disable()
        self.events.append("disable")

    async def on_unload(self) -> None:
        await super().on_unload()
        self.events.append("unload")


class DependentPlugin(Plugin):
    @property
    def metadata(self) -> PluginMetadata:
        return PluginMetadata(
            name="dependent",
            version="1.0.0",
            description="Depends on tracking",
            author="tests",
            dependencies=["tracking"],
        )


@pytest.fixture
async def event_bus() -> EventBus:
    bus = EventBus()
    yield bus
    await bus.stop()


class TestPluginLifecycle:
    async def test_load_enable_disable_unload_plugin_updates_state_and_publishes_events(
        self, event_bus: EventBus
    ) -> None:
        TrackingPlugin.events = []
        manager = PluginManager(event_bus)
        published = []
        event_bus.subscribe_wildcard(lambda event: published.append(event.event_type))

        plugin = await manager.load_plugin(TrackingPlugin)
        assert plugin is not None
        assert plugin.loaded is True
        assert manager.is_loaded("tracking") is True

        assert await manager.enable_plugin("tracking") is True
        assert plugin.enabled is True
        assert manager.is_enabled("tracking") is True

        assert await manager.disable_plugin("tracking") is True
        assert plugin.enabled is False

        assert await manager.unload_plugin("tracking") is True
        assert manager.is_loaded("tracking") is False
        assert TrackingPlugin.events == ["load", "enable", "disable", "unload"]
        assert EventTypes.PLUGIN_LOADED in published
        assert EventTypes.PLUGIN_UNLOADED in published

    async def test_missing_dependency_prevents_plugin_load(self, event_bus: EventBus) -> None:
        manager = PluginManager(event_bus)

        assert await manager.load_plugin(DependentPlugin) is None
        assert manager.is_loaded("dependent") is False

    def test_sort_by_dependencies_returns_dependencies_before_dependents(
        self, event_bus: EventBus
    ) -> None:
        manager = PluginManager(event_bus)

        sorted_classes = manager._sort_by_dependencies([DependentPlugin, TrackingPlugin])

        assert sorted_classes == [TrackingPlugin, DependentPlugin]


class TestPluginDiscovery:
    async def test_discover_imports_plugin_classes_from_registered_paths(
        self, tmp_path: Path, event_bus: EventBus
    ) -> None:
        plugin_dir = tmp_path / "sample"
        plugin_dir.mkdir()
        (plugin_dir / "plugin.py").write_text(
            """
from mindpy.plugins.plugin import Plugin, PluginMetadata

class SamplePlugin(Plugin):
    @property
    def metadata(self):
        return PluginMetadata("sample", "0.1.0", "sample plugin", "tests")
""",
            encoding="utf-8",
        )
        manager = PluginManager(event_bus)
        manager.add_plugin_path(tmp_path)

        try:
            discovered = await manager.discover()
        finally:
            sys.modules.pop("plugin", None)

        assert [plugin.metadata.name for plugin in (cls() for cls in discovered)] == ["sample"]
