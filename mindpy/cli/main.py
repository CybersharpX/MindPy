"""
Main CLI entry point for MindPy.

Provides command-line interface for controlling bots.
"""

import asyncio
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from mindpy.bot import Bot
from mindpy.config import Config
from mindpy.events import EventBus
from mindpy.logging import get_logger, setup_logging
from mindpy.plugins import PluginManager

app = typer.Typer(help="MindPy - Python AI framework for Minecraft bots")
console = Console()
logger = get_logger(__name__)


@app.command()
def run(
    host: str = typer.Option("localhost", help="Server host"),
    port: int = typer.Option(25565, help="Server port"),
    username: str = typer.Option("MindPyBot", help="Bot username"),
    config: str | None = typer.Option(None, help="Config file path"),
    log_level: str = typer.Option(
        "INFO",
        help="Log level; use TRACE for packet-level protocol details",
    ),
):
    """
    Run a MindPy bot.
    """
    # Setup logging
    setup_logging(level=log_level)

    # Load config if provided
    cfg = Config(config) if config else Config()

    # Create and run bot
    async def _run():
        bot = Bot(host=host, port=port, username=username, config=cfg)

        console.print("[bold green]Starting MindPy bot[/bold green]")
        console.print(f"Host: {host}:{port}")
        console.print(f"Username: {username}")

        try:
            await bot.connect()
            await bot.run()
        except KeyboardInterrupt:
            console.print("\n[yellow]Shutting down...[/yellow]")
        finally:
            await bot.disconnect()

    asyncio.run(_run())


@app.command()
def connect(
    host: str = typer.Argument(..., help="Server host"),
    port: int = typer.Argument(25565, help="Server port"),
    username: str = typer.Argument(..., help="Bot username"),
):
    """
    Connect to a Minecraft server.
    """

    async def _connect():
        bot = Bot(host=host, port=port, username=username)

        console.print(f"Connecting to {host}:{port} as {username}...")

        try:
            await bot.connect()
            console.print("[bold green]Connected successfully![/bold green]")
            await bot.disconnect()
        except Exception as e:
            console.print(f"[bold red]Connection failed: {e}[/bold red]")

    asyncio.run(_connect())


@app.command()
def plugins(
    path: str = typer.Option("examples/plugins", "--path", "-p", help="Plugin search path"),
    list_plugins: bool = typer.Option(False, "--list", "-l", help="List plugins"),
    enable: str | None = typer.Option(None, "--enable", "-e", help="Enable plugin"),
    disable: str | None = typer.Option(None, "--disable", "-d", help="Disable plugin"),
):
    """
    Manage plugins.
    """

    async def _plugins() -> None:
        manager = PluginManager(EventBus())
        plugin_path = Path(path)
        manager.add_plugin_path(plugin_path)
        await manager.load_all()

        if list_plugins or (enable is None and disable is None):
            table = Table(title=f"Plugins in {plugin_path}")
            table.add_column("Name", style="cyan")
            table.add_column("Version", style="green")
            table.add_column("Enabled", style="yellow")
            table.add_column("Description")
            for plugin in manager.get_all_plugins():
                metadata = plugin.metadata
                table.add_row(
                    metadata.name,
                    metadata.version,
                    str(plugin.enabled),
                    metadata.description,
                )
            console.print(table)

        if enable:
            ok = await manager.enable_plugin(enable)
            console.print(f"{'Enabled' if ok else 'Could not enable'} plugin: {enable}")

        if disable:
            ok = await manager.disable_plugin(disable)
            console.print(f"{'Disabled' if ok else 'Could not disable'} plugin: {disable}")

    asyncio.run(_plugins())


@app.command()
def config(
    show: bool = typer.Option(False, "--show", "-s", help="Show config"),
    set_config: str | None = typer.Option(None, "--set", help="Set config key=value"),
    config_file: str | None = typer.Option(None, help="Config file path"),
):
    """
    Manage configuration.
    """
    cfg = Config(config_file) if config_file else Config()

    if show:
        console.print("[bold]Current configuration:[/bold]")
        table = Table()
        table.add_column("Key", style="cyan")
        table.add_column("Value", style="green")

        for key, value in cfg.to_dict().items():
            table.add_row(key, str(value))

        console.print(table)

    if set_config:
        if "=" not in set_config:
            console.print("[bold red]Invalid format. Use key=value[/bold red]")
            return

        key, value = set_config.split("=", 1)
        cfg.set(key, value)
        cfg.save()
        console.print(f"Set {key} = {value}")


@app.command()
def chat(
    host: str = typer.Option("localhost", help="Server host"),
    port: int = typer.Option(25565, help="Server port"),
    username: str = typer.Option("MindPyBot", help="Bot username"),
):
    """
    Run a chat-enabled bot.
    """

    async def _chat():
        bot = Bot(host=host, port=port, username=username)

        console.print("[bold green]Starting chat bot[/bold green]")

        try:
            await bot.connect()
            console.print("Type messages to send to chat (Ctrl+C to exit)")

            while True:
                message = console.input("[bold cyan]Chat:[/bold cyan] ")
                if message:
                    await bot.chat(message)

        except KeyboardInterrupt:
            console.print("\n[yellow]Shutting down...[/yellow]")
        finally:
            await bot.disconnect()

    asyncio.run(_chat())


@app.command()
def shell(
    host: str = typer.Option("localhost", help="Server host"),
    port: int = typer.Option(25565, help="Server port"),
    username: str = typer.Option("MindPyBot", help="Bot username"),
):
    """
    Run an interactive shell for controlling the bot.
    """

    async def _shell():
        bot = Bot(host=host, port=port, username=username)

        console.print("[bold green]Starting MindPy shell[/bold green]")
        console.print("Type 'help' for available commands")

        try:
            await bot.connect()

            while True:
                command = console.input("[bold cyan]mindpy>[/bold cyan] ")

                if command == "help":
                    console.print("Available commands:")
                    console.print("  help    - Show this help")
                    console.print("  status  - Show bot status")
                    console.print("  exit    - Exit shell")
                elif command == "status":
                    console.print(f"Connected: {bot.is_connected()}")
                    console.print(f"Position: {bot.get_position()}")
                    console.print(f"Health: {bot.get_health()}")
                    console.print(f"Hunger: {bot.get_hunger()}")
                elif command == "exit":
                    break
                else:
                    console.print(f"Unknown command: {command}")

        except KeyboardInterrupt:
            console.print("\n[yellow]Shutting down...[/yellow]")
        finally:
            await bot.disconnect()

    asyncio.run(_shell())


@app.command()
def benchmark(duration: int = typer.Option(60, help="Benchmark duration in seconds")):
    """
    Run performance benchmarks.
    """
    import time

    from mindpy.events import Event, EventBus
    from mindpy.protocol.types import VarInt

    async def _benchmark() -> None:
        console.print(f"[bold green]Running benchmarks for {duration}s[/bold green]")
        deadline = time.perf_counter() + duration
        varint_iterations = 0
        while time.perf_counter() < deadline:
            for value in (0, 1, 127, 128, 255, 65535, 2147483647, -1):
                encoded = VarInt.encode(value)
                VarInt.decode(encoded)
                varint_iterations += 1
            await asyncio.sleep(0)

        bus = EventBus()
        event_count = 0

        async def _handler(_event):
            nonlocal event_count
            event_count += 1

        bus.subscribe("benchmark.event", _handler)
        event_start = time.perf_counter()
        for _ in range(1000):
            await bus.publish(Event("benchmark.event", {}, "benchmark"))
        event_elapsed = max(time.perf_counter() - event_start, 1e-9)

        table = Table(title="Benchmark Results")
        table.add_column("Metric")
        table.add_column("Value", justify="right")
        table.add_row("VarInt round-trips", str(varint_iterations))
        table.add_row("Event dispatch/sec", f"{event_count / event_elapsed:,.0f}")
        console.print(table)

    asyncio.run(_benchmark())


@app.command()
def version():
    """Show MindPy version."""
    from mindpy import __version__

    console.print(f"MindPy version: {__version__}")


def cli():
    """Main CLI entry point."""
    app()


if __name__ == "__main__":
    cli()
