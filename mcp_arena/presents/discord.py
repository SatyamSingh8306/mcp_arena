"""Discord MCP server — read and post to Discord servers with a bot token."""
from typing import Any, Dict, Literal, Optional
import os

import httpx

from mcp_arena.mcp.server import BaseMCPServer


class DiscordMCPServer(BaseMCPServer):
    """MCP server for Discord guilds, channels, and messages.

    Auth uses ``bot_token`` / ``DISCORD_BOT_TOKEN`` from the Discord
    developer portal. The bot must be invited to the guilds it acts on.
    """

    _REQUIRED_EXTRAS = {"httpx": "discord"}

    def __init__(
        self,
        bot_token: Optional[str] = None,
        base_url: str = "https://discord.com/api/v10",
        timeout: float = 30.0,
        host: str = "127.0.0.1",
        port: int = 8000,
        transport: Literal["stdio", "sse", "streamable-http"] = "stdio",
        debug: bool = False,
        auto_register_tools: bool = True,
        **base_kwargs,
    ):
        self.bot_token = bot_token or os.getenv("DISCORD_BOT_TOKEN")
        if not self.bot_token:
            raise ValueError(
                "Discord bot token is required. Provide bot_token or set DISCORD_BOT_TOKEN."
            )
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

        super().__init__(
            name="Discord MCP Server",
            description="Read and post to Discord guilds and channels with a bot token.",
            host=host,
            port=port,
            transport=transport,
            debug=debug,
            auto_register_tools=auto_register_tools,
            **base_kwargs,
        )

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bot {self.bot_token}",
            "Content-Type": "application/json",
        }

    def _request(
        self,
        path: str,
        method: str = "GET",
        payload: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> Any:
        try:
            response = httpx.request(
                method,
                f"{self.base_url}/{path.lstrip('/')}",
                headers=self._headers(),
                json=payload,
                params=params,
                timeout=self.timeout,
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            return {"error": f"Discord API returned {exc.response.status_code}: {exc.response.text}"}
        except (httpx.HTTPError, ValueError) as exc:
            return {"error": f"Discord request failed: {exc}"}

    def _register_tools(self) -> None:
        @self.mcp_server.tool()
        def get_current_user() -> Any:
            """Get the bot's own Discord user profile."""
            return self._request("users/@me")

        @self.mcp_server.tool()
        def list_guilds() -> Any:
            """List the Discord servers (guilds) the bot belongs to."""
            return self._request("users/@me/guilds")

        @self.mcp_server.tool()
        def list_channels(guild_id: str) -> Any:
            """List channels in a guild."""
            return self._request(f"guilds/{guild_id}/channels")

        @self.mcp_server.tool()
        def get_channel_messages(channel_id: str, limit: int = 20) -> Any:
            """Get the most recent messages in a channel (limit clamped to 1-100)."""
            limit = max(1, min(limit, 100))
            return self._request(
                f"channels/{channel_id}/messages", params={"limit": limit}
            )

        @self.mcp_server.tool()
        def send_message(channel_id: str, content: str) -> Any:
            """Send a message to a channel."""
            return self._request(
                f"channels/{channel_id}/messages",
                method="POST",
                payload={"content": content},
            )
