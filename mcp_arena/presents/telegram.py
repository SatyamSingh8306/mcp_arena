"""Telegram MCP server — talk to chats through a Telegram bot."""
from typing import Any, Dict, Literal, Optional
import os

import httpx

from mcp_arena.mcp.server import BaseMCPServer


class TelegramMCPServer(BaseMCPServer):
    """MCP server for sending messages and reading updates via a Telegram bot.

    Auth uses ``bot_token`` / ``TELEGRAM_BOT_TOKEN`` (from @BotFather).
    """

    _REQUIRED_EXTRAS = {"httpx": "telegram"}

    def __init__(
        self,
        bot_token: Optional[str] = None,
        timeout: float = 30.0,
        host: str = "127.0.0.1",
        port: int = 8000,
        transport: Literal["stdio", "sse", "streamable-http"] = "stdio",
        debug: bool = False,
        auto_register_tools: bool = True,
        **base_kwargs,
    ):
        self.bot_token = bot_token or os.getenv("TELEGRAM_BOT_TOKEN")
        if not self.bot_token:
            raise ValueError(
                "Telegram bot token is required. Provide bot_token or set TELEGRAM_BOT_TOKEN."
            )
        self.base_url = f"https://api.telegram.org/bot{self.bot_token}"
        self.timeout = timeout

        super().__init__(
            name="Telegram MCP Server",
            description="Send messages and read updates through a Telegram bot.",
            host=host,
            port=port,
            transport=transport,
            debug=debug,
            auto_register_tools=auto_register_tools,
            **base_kwargs,
        )

    def _request(self, method: str, payload: Optional[Dict[str, Any]] = None) -> Any:
        try:
            response = httpx.post(
                f"{self.base_url}/{method.lstrip('/')}",
                json=payload or {},
                timeout=self.timeout,
            )
            response.raise_for_status()
            body = response.json()
            # Telegram wraps results in {"ok": true, "result": ...}.
            if isinstance(body, dict) and body.get("ok") is False:
                return {"error": f"Telegram API error: {body.get('description', body)}"}
            return body.get("result", body) if isinstance(body, dict) else body
        except httpx.HTTPStatusError as exc:
            return {"error": f"Telegram API returned {exc.response.status_code}: {exc.response.text}"}
        except (httpx.HTTPError, ValueError) as exc:
            return {"error": f"Telegram request failed: {exc}"}

    def _register_tools(self) -> None:
        @self.mcp_server.tool()
        def get_me() -> Any:
            """Get information about the bot itself."""
            return self._request("getMe")

        @self.mcp_server.tool()
        def send_message(chat_id: str, text: str) -> Any:
            """Send a text message to a chat (user, group, or channel ID)."""
            return self._request("sendMessage", {"chat_id": chat_id, "text": text})

        @self.mcp_server.tool()
        def get_chat(chat_id: str) -> Any:
            """Get up-to-date information about a chat."""
            return self._request("getChat", {"chat_id": chat_id})

        @self.mcp_server.tool()
        def get_updates(limit: int = 20) -> Any:
            """Get recent incoming updates (messages sent to the bot)."""
            limit = max(1, min(limit, 100))
            return self._request("getUpdates", {"limit": limit})
