"""The `coach` command."""

import json
import os
import shutil
import sys
from pathlib import Path

import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters
from typer.testing import CliRunner

from coach.cli import main
from coach.config import Settings
from coach.mcp_server.server import READ_TOOLS


@pytest.fixture
def environment(settings: Settings) -> dict[str, str]:
    """Points the command at the test's own folders."""
    return {
        "COACH_DATA_DIR": str(settings.data_dir),
        "COACH_LANGUAGES_DIR": str(settings.languages_dir),
    }


def test_the_api_schema_can_be_printed():
    result = CliRunner().invoke(main, ["openapi"])
    assert "/api/learners/{learner_id}/questions" in json.loads(result.stdout)["paths"]


def test_the_mcp_server_needs_a_learner(environment: dict[str, str]):
    result = CliRunner().invoke(main, ["mcp"], env=environment)
    assert result.exit_code == 2
    assert "Open the app and choose a language first" in result.output


@pytest.mark.anyio
async def test_an_outside_app_can_use_the_mcp_server(
    installed_data: Path, settings: Settings, environment: dict[str, str]
):
    """Starts the real command and talks to it over stdio, as Claude Desktop does."""
    shutil.copytree(installed_data, settings.data_dir)
    command = shutil.which("coach", path=str(Path(sys.executable).parent))
    assert command
    process = StdioServerParameters(command=command, args=["mcp"], env=os.environ | environment)
    async with Client(process) as client:
        assert {tool.name for tool in (await client.list_tools()).tools} == READ_TOOLS
        profile = await client.call_tool("coach_get_profile", {"language": "eo"})
    assert profile.structured_content and profile.structured_content["name"] == "Ana"
