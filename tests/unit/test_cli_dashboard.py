"""Unit tests for CLI dashboard & ui commands."""

import pytest
from nova.cli.main import build_parser


def test_dashboard_and_ui_cli_commands_registered() -> None:
    """TC-27.5.01: Verify 'nova dashboard' and 'nova ui' subcommands are recognized."""
    parser = build_parser()

    # Test 'dashboard'
    args_dash = parser.parse_args(["dashboard", "--host", "0.0.0.0", "--port", "8080", "--no-browser"])
    assert args_dash.command == "dashboard"
    assert args_dash.host == "0.0.0.0"
    assert args_dash.port == 8080
    assert args_dash.no_browser is True

    # Test 'ui' alias
    args_ui = parser.parse_args(["ui", "--port", "9000", "--provider", "mock"])
    assert args_ui.command == "ui"
    assert args_ui.port == 9000
    assert args_ui.provider == "mock"
    assert args_ui.no_browser is False
