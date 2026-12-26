"""Tavily MCP server — web search and page extraction built for LLM agents."""
from typing import Any, Dict, List, Literal, Optional
import os

import httpx

from mcp_arena.mcp.server import BaseMCPServer


class TavilyMCPServer(BaseMCPServer):
    """MCP server for Tavily web search and content extraction.

    Auth uses ``api_key`` / ``TAVILY_API_KEY``. Unlike the generic browser /
    scraping presets, Tavily returns clean, ranked snippets (and an optional
    synthesized answer) tuned for feeding into a model.
    """

    _REQUIRED_EXTRAS = {"httpx": "tavily"}

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = "https://api.tavily.com",
        timeout: float = 60.0,
        host: str = "127.0.0.1",
        port: int = 8000,
        transport: Literal["stdio", "sse", "streamable-http"] = "stdio",
        debug: bool = False,
        auto_register_tools: bool = True,
        **base_kwargs,
    ):
        self.api_key = api_key or os.getenv("TAVILY_API_KEY")
        if not self.api_key:
            raise ValueError(
                "Tavily API key is required. Provide api_key or set TAVILY_API_KEY."
            )
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

        super().__init__(
            name="Tavily MCP Server",
            description="Web search and page extraction via Tavily, tuned for LLM agents.",
            host=host,
            port=port,
            transport=transport,
            debug=debug,
            auto_register_tools=auto_register_tools,
            **base_kwargs,
        )

    def _post(self, path: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """POST to Tavily, returning a JSON dict (never raising)."""
        try:
            response = httpx.post(
                f"{self.base_url}/{path.lstrip('/')}",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=self.timeout,
            )
            response.raise_for_status()
            body = response.json()
            return body if isinstance(body, dict) else {"raw": body}
        except httpx.HTTPStatusError as exc:
            return {"error": f"Tavily API returned {exc.response.status_code}: {exc.response.text}"}
        except (httpx.HTTPError, ValueError) as exc:
            return {"error": f"Tavily request failed: {exc}"}

    @staticmethod
    def _format_search(payload: Dict[str, Any], query: str) -> str:
        if payload.get("error"):
            return f"Tavily error: {payload['error']}"
        lines = [f"# Tavily results for '{query}'"]
        answer = payload.get("answer")
        if answer:
            lines += ["", f"Summary: {answer}"]
        results = payload.get("results") or []
        if not results:
            lines.append("\nNo results found.")
        for index, result in enumerate(results, 1):
            if not isinstance(result, dict):
                continue
            lines.append("")
            lines.append(f"{index}. {result.get('title', 'Untitled')}")
            if result.get("url"):
                lines.append(f"URL: {result['url']}")
            score = result.get("score")
            if score is not None:
                lines.append(f"Relevance: {score}")
            content = " ".join(str(result.get("content") or "").split())
            if len(content) > 500:
                content = content[:497] + "..."
            if content:
                lines.append(content)
        return "\n".join(lines).strip()

    def _register_tools(self) -> None:
        @self.mcp_server.tool()
        def web_search(
            query: str,
            max_results: int = 5,
            topic: str = "general",
            include_answer: bool = True,
        ) -> str:
            """Search the web with Tavily. ``topic`` is "general" or "news"."""
            max_results = max(1, min(max_results, 20))
            payload = self._post("search", {
                "query": query,
                "max_results": max_results,
                "topic": topic if topic in ("general", "news") else "general",
                "include_answer": include_answer,
            })
            return self._format_search(payload, query)

        @self.mcp_server.tool()
        def extract_content(urls: List[str]) -> Any:
            """Extract clean text content from one or more URLs (max 10)."""
            return self._post("extract", {"urls": list(urls[:10])})
