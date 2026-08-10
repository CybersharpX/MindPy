"""
Structured logging implementation for MindPy.
"""

import logging
from pathlib import Path
from typing import Any

from loguru import logger
from rich.console import Console
from rich.text import Text
from rich.traceback import Traceback

_LEVEL_STYLES: dict[str, tuple[str, str]] = {
    "TRACE": ("·", "dim"),
    "DEBUG": ("○", "cyan"),
    "INFO": ("●", "bright_blue"),
    "SUCCESS": ("✓", "green"),
    "WARNING": ("▲", "yellow"),
    "ERROR": ("✕", "red"),
    "CRITICAL": ("◆", "bold white on red"),
}


def _stdlib_level(level: str) -> int:
    """Map Loguru level names to stdlib-compatible numeric levels."""
    normalized = level.upper()
    if normalized == "TRACE":
        return logging.NOTSET
    if normalized == "SUCCESS":
        return logging.INFO
    return logging.getLevelNamesMapping().get(normalized, logging.INFO)


class _RichLogSink:
    """Render Loguru records as compact, high-signal Rich console rows."""

    def __init__(self, console: Console, show_time: bool = True, show_path: bool = True) -> None:
        self._console = console
        self._show_time = show_time
        self._show_path = show_path

    def __call__(self, message: Any) -> None:
        record = message.record
        level_name = record["level"].name
        icon, level_style = _LEVEL_STYLES.get(level_name, ("•", "white"))
        module_name = record["extra"].get("name") or record["name"]
        location = f"{module_name}:{record['function']}:{record['line']}"

        row = Text()
        if self._show_time:
            row.append(record["time"].strftime("%H:%M:%S"), style="dim")
            row.append(" │ ", style="dim")

        row.append(icon, style=level_style)
        row.append(" ")
        row.append(f"{level_name:<8}", style=level_style)
        row.append(" │ ", style="dim")

        if self._show_path:
            row.append(location, style="dim cyan")
            row.append(" │ ", style="dim")

        row.append(str(record["message"]), style="white")
        self._console.print(row)

        if record["exception"] is not None:
            exc_type, exc_value, traceback = record["exception"]
            self._console.print(
                Traceback.from_exception(
                    exc_type,
                    exc_value,
                    traceback,
                    show_locals=True,
                    suppress=[],
                )
            )


class _LoguruInterceptHandler(logging.Handler):
    """Route stdlib logging records through Loguru's configured sinks."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            level: str | int = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        logger.opt(depth=6, exception=record.exc_info).log(level, record.getMessage())


def setup_logging(
    level: str = "INFO",
    log_file: str | None = None,
    rotation: str = "10 MB",
    retention: str = "30 days",
    console: bool = True,
    json_logs: bool = False,
    format_string: str | None = None,
    show_time: bool = True,
    show_path: bool = True,
) -> None:
    """
    Configure structured logging for MindPy.

    Args:
        level: Log level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_file: Optional path to log file
        rotation: Log file rotation setting
        retention: Log file retention setting
        console: Whether to enable console logging
        json_logs: Whether to output JSON logs
        format_string: Custom format string
        show_time: Whether console logs include a timestamp column
        show_path: Whether console logs include module/function/line context
    """
    # Remove default handler
    logger.remove()

    # Default format
    if format_string is None:
        format_string = (
            "{time:YYYY-MM-DD HH:mm:ss} | "
            "{level: <8} | "
            "{name}:{function}:{line} - "
            "{message}"
        )

    # Add console handler with rich output
    if console:
        rich_sink = _RichLogSink(
            Console(stderr=True, highlight=False),
            show_time=show_time,
            show_path=show_path,
        )
        logger.add(
            rich_sink,
            level=level,
            format="{message}",
            backtrace=True,
            diagnose=True,
            colorize=False,
        )

    # Add file handler if specified
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)

        if json_logs:
            logger.add(
                log_file,
                level=level,
                rotation=rotation,
                retention=retention,
                format="{message}",
                serialize=True,
            )
        else:
            logger.add(
                log_file, level=level, rotation=rotation, retention=retention, format=format_string
            )

    # Set default level
    logger.level(level)
    logging.basicConfig(
        handlers=[_LoguruInterceptHandler()],
        level=_stdlib_level(level),
        force=True,
    )


def get_logger(name: str):
    """
    Get a logger instance for a specific module.

    Args:
        name: Logger name (typically __name__)

    Returns:
        Logger instance
    """
    return logger.bind(name=name)
