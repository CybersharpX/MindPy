"""
Additional configuration tests for file formats, env overrides, and persistence.
"""

import json
from pathlib import Path

import pytest

from mindpy.config import Config


def test_load_json_and_toml_files_preserves_nested_values(tmp_path: Path) -> None:
    json_path = tmp_path / "mindpy.json"
    toml_path = tmp_path / "mindpy.toml"
    json_path.write_text(json.dumps({"bot": {"username": "JsonBot"}}), encoding="utf-8")
    toml_path.write_text("[bot]\nusername = 'TomlBot'\nport = 25566\n", encoding="utf-8")

    json_config = Config(json_path)
    toml_config = Config(toml_path)

    assert json_config.get("bot.username") == "JsonBot"
    assert toml_config.get("bot.username") == "TomlBot"
    assert toml_config.get("bot.port") == 25566


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("true", True),
        ("false", False),
        ("none", None),
        ("42", 42),
        ("3.5", 3.5),
        ("localhost", "localhost"),
    ],
)
def test_get_prefers_parsed_environment_override(monkeypatch, raw: str, expected) -> None:
    monkeypatch.setenv("BOT_PORT", raw)
    config = Config()
    config.set("bot.port", 25565)

    assert config.get("bot.port") == expected
    assert config.get("bot.port", env_override=False) == 25565


def test_contains_treats_falsy_config_values_as_present() -> None:
    config = Config()
    config.set("features.enabled", False)
    config.set("limits.zero", 0)

    assert "features.enabled" in config
    assert "limits.zero" in config
    assert "missing.value" not in config


def test_save_round_trips_yaml_json_and_toml(tmp_path: Path) -> None:
    config = Config()
    config.set("bot.username", "PersistedBot")
    paths = [
        tmp_path / "config.yaml",
        tmp_path / "config.json",
        tmp_path / "config.toml",
    ]

    for path in paths:
        config.save(path)
        loaded = Config(path)
        assert loaded.get("bot.username") == "PersistedBot"


def test_load_and_save_reject_unsupported_formats(tmp_path: Path) -> None:
    path = tmp_path / "config.ini"
    path.write_text("[bot]\nusername=Nope\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Unsupported configuration format"):
        Config(path)

    with pytest.raises(ValueError, match="Unsupported configuration format"):
        Config().save(path)
