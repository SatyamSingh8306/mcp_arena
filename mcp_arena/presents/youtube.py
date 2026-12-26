"""YouTube MCP server — search videos and inspect channels via the YouTube Data API."""
from typing import Any, Dict, Literal, Optional
import os

import httpx

from mcp_arena.mcp.server import BaseMCPServer


class YoutubeMCPServer(BaseMCPServer):
    """MCP server for YouTube search and video/channel details.

    Auth uses ``api_key`` / ``YOUTUBE_API_KEY`` (a YouTube Data API v3 key).
    """

    _REQUIRED_EXTRAS = {"httpx": "youtube"}

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = "https://www.googleapis.com/youtube/v3",
        timeout: float = 30.0,
        host: str = "127.0.0.1",
        port: int = 8000,
        transport: Literal["stdio", "sse", "streamable-http"] = "stdio",
        debug: bool = False,
        auto_register_tools: bool = True,
        **base_kwargs,
    ):
        self.api_key = api_key or os.getenv("YOUTUBE_API_KEY")
        if not self.api_key:
            raise ValueError(
                "YouTube API key is required. Provide api_key or set YOUTUBE_API_KEY."
            )
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

        super().__init__(
            name="YouTube MCP Server",
            description="Search YouTube videos and inspect video/channel details.",
            host=host,
            port=port,
            transport=transport,
            debug=debug,
            auto_register_tools=auto_register_tools,
            **base_kwargs,
        )

    def _get(self, path: str, params: Dict[str, Any]) -> Any:
        try:
            response = httpx.get(
                f"{self.base_url}/{path.lstrip('/')}",
                params={**params, "key": self.api_key},
                timeout=self.timeout,
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            return {"error": f"YouTube API returned {exc.response.status_code}: {exc.response.text}"}
        except (httpx.HTTPError, ValueError) as exc:
            return {"error": f"YouTube request failed: {exc}"}

    @staticmethod
    def _snippet(item: Any) -> Dict[str, Any]:
        return item.get("snippet", {}) if isinstance(item, dict) else {}

    def _register_tools(self) -> None:
        @self.mcp_server.tool()
        def search_videos(query: str, max_results: int = 10) -> Any:
            """Search YouTube videos by query (max_results clamped to 1-50)."""
            max_results = max(1, min(max_results, 50))
            return self._get("search", {
                "part": "snippet",
                "type": "video",
                "q": query,
                "maxResults": max_results,
            })

        @self.mcp_server.tool()
        def get_video_details(video_id: str) -> Any:
            """Get details (title, description, stats) for one video."""
            return self._get("videos", {"part": "snippet,statistics", "id": video_id})

        @self.mcp_server.tool()
        def get_channel_videos(channel_id: str, max_results: int = 10) -> Any:
            """List recent videos from a channel (max_results clamped to 1-50)."""
            max_results = max(1, min(max_results, 50))
            return self._get("search", {
                "part": "snippet",
                "type": "video",
                "channelId": channel_id,
                "order": "date",
                "maxResults": max_results,
            })

        @self.mcp_server.tool()
        def get_channel_details(channel_id: str) -> Any:
            """Get a channel's profile and subscriber/video counts."""
            return self._get("channels", {
                "part": "snippet,statistics",
                "id": channel_id,
            })
