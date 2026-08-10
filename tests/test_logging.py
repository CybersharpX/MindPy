"""
Tests for MindPy logging setup.
"""

import logging

from loguru import logger

from mindpy.logging import get_logger, setup_logging


class TestLogging:
    def test_setup_logging_routes_loguru_and_stdlib_to_console(self, capsys):
        """Configured terminal logging renders Loguru and stdlib records."""
        setup_logging(level="DEBUG", show_time=False, show_path=False)

        get_logger("mindpy.test").info("loguru message")
        logging.getLogger("stdlib.test").warning("stdlib message")

        captured = capsys.readouterr()
        output = captured.err

        assert "INFO" in output
        assert "WARNING" in output
        assert "loguru message" in output
        assert "stdlib message" in output

        logger.remove()

    def test_setup_logging_accepts_trace_level_for_packet_logging(self, capsys):
        """TRACE is a valid opt-in level even though stdlib has no TRACE name."""
        setup_logging(level="TRACE", show_time=False, show_path=False)

        get_logger("mindpy.test").trace("packet detail")
        logging.getLogger("stdlib.test").debug("stdlib debug")

        captured = capsys.readouterr()
        output = captured.err

        assert "TRACE" in output
        assert "packet detail" in output
        assert "stdlib debug" in output

        logger.remove()
