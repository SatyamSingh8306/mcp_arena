"""Tests for the telegram/discord/linear/tavily/weather/youtube/sqlite/git presets."""
import shutil
import sqlite3
import subprocess
from unittest.mock import Mock, patch

import httpx
import pytest


def _tool(server, name):
    return server.mcp_server._tool_manager._tools[name].fn


def _response(payload, status_code=200, text=""):
    response = Mock()
    response.status_code = status_code
    response.json.return_value = payload
    response.text = text
    response.raise_for_status.return_value = None
    return response


def _status_error_response(status_code=401, text="bad key"):
    response = _response({"error": "unauthorized"}, status_code=status_code, text=text)
    response.raise_for_status.side_effect = httpx.HTTPStatusError(
        text, request=Mock(), response=response
    )
    return response


# --------------------------------------------------------------------------- #
# Telegram
# --------------------------------------------------------------------------- #
def test_telegram_registers_tools_and_requires_token(monkeypatch):
    from mcp_arena.presents.telegram import TelegramMCPServer

    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    with pytest.raises(ValueError, match="TELEGRAM_BOT_TOKEN"):
        TelegramMCPServer()

    server = TelegramMCPServer(bot_token="123:abc")
    assert set(server.mcp_server._tool_manager._tools) == {
        "send_message", "get_updates", "get_chat", "get_me",
    }
    assert server.base_url == "https://api.telegram.org/bot123:abc"


def test_telegram_send_message_unwraps_result_and_clamps_updates():
    from mcp_arena.presents.telegram import TelegramMCPServer

    server = TelegramMCPServer(bot_token="123:abc")
    with patch("mcp_arena.presents.telegram.httpx.post",
               return_value=_response({"ok": True, "result": {"message_id": 3}})) as req:
        out = _tool(server, "send_message")("42", "hello")
    req.assert_called_once_with(
        "https://api.telegram.org/bot123:abc/sendMessage",
        json={"chat_id": "42", "text": "hello"}, timeout=30.0,
    )
    assert out == {"message_id": 3}

    with patch("mcp_arena.presents.telegram.httpx.post",
               return_value=_response({"ok": True, "result": []})) as req:
        _tool(server, "get_updates")(999)
    assert req.call_args.kwargs["json"] == {"limit": 100}


def test_telegram_http_errors_are_reported_not_raised():
    from mcp_arena.presents.telegram import TelegramMCPServer

    server = TelegramMCPServer(bot_token="123:abc")
    with patch("mcp_arena.presents.telegram.httpx.post", return_value=_status_error_response()):
        out = _tool(server, "get_me")()
    assert "Telegram API returned 401" in out["error"]


# --------------------------------------------------------------------------- #
# Discord
# --------------------------------------------------------------------------- #
def test_discord_registers_tools_and_requires_token(monkeypatch):
    from mcp_arena.presents.discord import DiscordMCPServer

    monkeypatch.delenv("DISCORD_BOT_TOKEN", raising=False)
    with pytest.raises(ValueError, match="DISCORD_BOT_TOKEN"):
        DiscordMCPServer()

    server = DiscordMCPServer(bot_token="tok")
    assert set(server.mcp_server._tool_manager._tools) == {
        "list_guilds", "list_channels", "get_channel_messages",
        "send_message", "get_current_user",
    }
    assert server._headers()["Authorization"] == "Bot tok"


def test_discord_send_message_wiring_and_limit_clamp():
    from mcp_arena.presents.discord import DiscordMCPServer

    server = DiscordMCPServer(bot_token="tok")
    with patch("mcp_arena.presents.discord.httpx.request",
               return_value=_response({"id": "9"})) as req:
        out = _tool(server, "send_message")("chan1", "hi there")
    args, kwargs = req.call_args.args, req.call_args.kwargs
    assert args[0] == "POST"
    assert args[1].endswith("/channels/chan1/messages")
    assert kwargs["json"] == {"content": "hi there"}
    assert out == {"id": "9"}

    with patch("mcp_arena.presents.discord.httpx.request",
               return_value=_response([])) as req:
        _tool(server, "get_channel_messages")("chan1", limit=9999)
    assert req.call_args.kwargs["params"] == {"limit": 100}


# --------------------------------------------------------------------------- #
# Linear
# --------------------------------------------------------------------------- #
def test_linear_registers_tools_and_requires_key(monkeypatch):
    from mcp_arena.presents.linear import LinearMCPServer

    monkeypatch.delenv("LINEAR_API_KEY", raising=False)
    with pytest.raises(ValueError, match="LINEAR_API_KEY"):
        LinearMCPServer()

    server = LinearMCPServer(api_key="lin_key")
    assert set(server.mcp_server._tool_manager._tools) == {
        "list_issues", "search_issues", "get_issue", "create_issue",
    }


def test_linear_search_issues_wiring_and_graphql_errors():
    from mcp_arena.presents.linear import LinearMCPServer

    server = LinearMCPServer(api_key="lin_key")
    payload = {"data": {"searchIssues": {"nodes": [{"id": "1", "title": "Crash"}]}}}
    with patch("mcp_arena.presents.linear.httpx.post", return_value=_response(payload)) as req:
        out = _tool(server, "search_issues")("crash", limit=999)
    body = req.call_args.kwargs["json"]
    assert "searchIssues" in body["query"]
    assert body["variables"] == {"first": 100, "term": "crash"}
    assert req.call_args.kwargs["headers"]["Authorization"] == "lin_key"
    assert out["searchIssues"]["nodes"][0]["title"] == "Crash"

    gql_error = _response({"errors": [{"message": "Bad query"}]})
    with patch("mcp_arena.presents.linear.httpx.post", return_value=gql_error):
        out = _tool(server, "get_issue")("ENG-1")
    assert "Linear GraphQL error" in out["error"]


# --------------------------------------------------------------------------- #
# Tavily
# --------------------------------------------------------------------------- #
def test_tavily_registers_tools_requires_key_and_formats_search():
    from mcp_arena.presents.tavily import TavilyMCPServer

    server = TavilyMCPServer(api_key="tvly-test")
    assert set(server.mcp_server._tool_manager._tools) == {"web_search", "extract_content"}

    payload = {
        "answer": "A summary.",
        "results": [{"title": "Doc", "url": "https://x.dev", "score": 0.9, "content": "Body text"}],
    }
    with patch("mcp_arena.presents.tavily.httpx.post", return_value=_response(payload)) as req:
        out = _tool(server, "web_search")("testing", max_results=999, topic="news")
    body = req.call_args.kwargs["json"]
    assert body == {"query": "testing", "max_results": 20, "topic": "news", "include_answer": True}
    assert req.call_args.kwargs["headers"]["Authorization"] == "Bearer tvly-test"
    assert "A summary." in out and "Doc" in out and "Body text" in out


# --------------------------------------------------------------------------- #
# Weather
# --------------------------------------------------------------------------- #
def test_weather_registers_tools_and_resolves_city_first():
    from mcp_arena.presents.weather import WeatherMCPServer

    server = WeatherMCPServer()
    assert set(server.mcp_server._tool_manager._tools) == {
        "search_cities", "get_current_weather", "get_forecast",
    }

    geo = _response({"results": [{"name": "London", "country": "UK",
                                  "latitude": 51.5, "longitude": -0.12}]})
    wx = _response({"current": {"temperature_2m": 12.0, "relative_humidity_2m": 70,
                                "weather_code": 61, "wind_speed_10m": 8.0,
                                "time": "2026-01-01T10:00"}})
    with patch("mcp_arena.presents.weather.httpx.get", side_effect=[geo, wx]) as req:
        out = _tool(server, "get_current_weather")("London")
    assert req.call_count == 2
    assert req.call_args_list[1].args[0].endswith("/forecast")
    assert "London, UK" in out and "Slight rain" in out and "12.0C" in out


def test_weather_unknown_city_is_reported_not_raised():
    from mcp_arena.presents.weather import WeatherMCPServer

    server = WeatherMCPServer()
    with patch("mcp_arena.presents.weather.httpx.get", return_value=_response({"results": []})):
        out = _tool(server, "get_forecast")("Nowhereville")
    assert "Weather error" in out and "Nowhereville" in out


# --------------------------------------------------------------------------- #
# YouTube
# --------------------------------------------------------------------------- #
def test_youtube_registers_tools_and_passes_key():
    from mcp_arena.presents.youtube import YoutubeMCPServer

    server = YoutubeMCPServer(api_key="yt-key")
    assert set(server.mcp_server._tool_manager._tools) == {
        "search_videos", "get_video_details", "get_channel_videos", "get_channel_details",
    }

    with patch("mcp_arena.presents.youtube.httpx.get",
               return_value=_response({"items": []})) as req:
        _tool(server, "search_videos")("python mcp", max_results=999)
    params = req.call_args.kwargs["params"]
    assert params["key"] == "yt-key"
    assert params["q"] == "python mcp"
    assert params["maxResults"] == 50


# --------------------------------------------------------------------------- #
# SQLite (real temp database)
# --------------------------------------------------------------------------- #
@pytest.fixture()
def sqlite_db(tmp_path):
    path = tmp_path / "test.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)")
    conn.execute("INSERT INTO users VALUES (1, 'Ada'), (2, 'Grace')")
    conn.commit()
    conn.close()
    return str(path)


def test_sqlite_read_only_queries_and_guards(sqlite_db):
    from mcp_arena.presents.sqlite import SQLiteMCPServer

    server = SQLiteMCPServer(db_path=sqlite_db)
    assert set(server.mcp_server._tool_manager._tools) == {
        "list_tables", "describe_table", "run_query", "execute_statement",
    }

    tables = _tool(server, "list_tables")()
    assert [t["name"] for t in tables["tables"]] == ["users"]

    cols = _tool(server, "describe_table")("users")["columns"]
    assert [c["name"] for c in cols] == ["id", "name"]

    out = _tool(server, "run_query")("SELECT name FROM users ORDER BY id")
    assert [r["name"] for r in out["rows"]] == ["Ada", "Grace"]

    blocked = _tool(server, "run_query")("DELETE FROM users")
    assert "Read-only mode" in blocked["error"]
    blocked_write = _tool(server, "execute_statement")("DELETE FROM users")
    assert "Read-only mode" in blocked_write["error"]


def test_sqlite_writable_mode_executes_writes(sqlite_db):
    from mcp_arena.presents.sqlite import SQLiteMCPServer

    server = SQLiteMCPServer(db_path=sqlite_db, read_only=False)
    out = _tool(server, "execute_statement")("INSERT INTO users VALUES (3, 'Linus')")
    assert out["status"] == "success"
    rows = _tool(server, "run_query")("SELECT COUNT(*) AS n FROM users")["rows"]
    assert rows[0]["n"] == 3


# --------------------------------------------------------------------------- #
# Git (real temp repository)
# --------------------------------------------------------------------------- #
@pytest.fixture()
def git_repo(tmp_path):
    if shutil.which("git") is None:
        pytest.skip("git not on PATH")
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), *args],
                       check=True, capture_output=True, text=True)
    git("init", "-q")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    (tmp_path / "hello.txt").write_text("hello\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "initial commit")
    return str(tmp_path)


def test_git_read_only_tools(git_repo):
    from mcp_arena.presents.git import GitMCPServer

    server = GitMCPServer(repo_path=git_repo)
    assert set(server.mcp_server._tool_manager._tools) == {
        "git_status", "git_log", "git_diff", "list_branches", "git_show",
    }

    log = _tool(server, "git_log")(limit=999)
    assert "initial commit" in log["output"]

    status = _tool(server, "git_status")()
    assert status["returncode"] == 0

    branches = _tool(server, "list_branches")()
    assert branches["output"]


def test_git_unknown_repo_reports_error(tmp_path):
    from mcp_arena.presents.git import GitMCPServer

    # Nonexistent path: `git -C <path>` fails deterministically (a merely
    # non-repo path would walk up to any ancestor repository).
    server = GitMCPServer(repo_path=str(tmp_path / "does-not-exist"))
    out = _tool(server, "git_status")()
    assert "error" in out
