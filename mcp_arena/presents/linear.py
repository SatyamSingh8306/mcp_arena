"""Linear MCP server — issues and projects in Linear, via its GraphQL API."""
from typing import Any, Dict, Literal, Optional
import os

import httpx

from mcp_arena.mcp.server import BaseMCPServer

_ISSUE_FIELDS = "id identifier title description url priority state { name } assignee { name } team { key name } createdAt updatedAt"


class LinearMCPServer(BaseMCPServer):
    """MCP server for Linear issues.

    Auth uses ``api_key`` / ``LINEAR_API_KEY`` (a personal API key from
    Linear settings). Tools: list/search/get/create issues.
    """

    _REQUIRED_EXTRAS = {"httpx": "linear"}

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = "https://api.linear.app/graphql",
        timeout: float = 30.0,
        host: str = "127.0.0.1",
        port: int = 8000,
        transport: Literal["stdio", "sse", "streamable-http"] = "stdio",
        debug: bool = False,
        auto_register_tools: bool = True,
        **base_kwargs,
    ):
        self.api_key = api_key or os.getenv("LINEAR_API_KEY")
        if not self.api_key:
            raise ValueError(
                "Linear API key is required. Provide api_key or set LINEAR_API_KEY."
            )
        self.base_url = base_url
        self.timeout = timeout

        super().__init__(
            name="Linear MCP Server",
            description="Search, inspect, and create Linear issues.",
            host=host,
            port=port,
            transport=transport,
            debug=debug,
            auto_register_tools=auto_register_tools,
            **base_kwargs,
        )

    def _graphql(self, query: str, variables: Optional[Dict[str, Any]] = None) -> Any:
        """POST a GraphQL query, returning the `data` payload (never raising)."""
        try:
            response = httpx.post(
                self.base_url,
                headers={"Authorization": self.api_key, "Content-Type": "application/json"},
                json={"query": query, "variables": variables or {}},
                timeout=self.timeout,
            )
            response.raise_for_status()
            body = response.json()
        except httpx.HTTPStatusError as exc:
            return {"error": f"Linear API returned {exc.response.status_code}: {exc.response.text}"}
        except (httpx.HTTPError, ValueError) as exc:
            return {"error": f"Linear request failed: {exc}"}
        if isinstance(body, dict) and body.get("errors"):
            messages = "; ".join(
                str(e.get("message", e)) for e in body["errors"] if isinstance(e, dict)
            )
            return {"error": f"Linear GraphQL error: {messages}"}
        return body.get("data", body) if isinstance(body, dict) else body

    def _register_tools(self) -> None:
        @self.mcp_server.tool()
        def list_issues(limit: int = 25, team_id: Optional[str] = None) -> Any:
            """List recent Linear issues, optionally scoped to a team (limit 1-100)."""
            limit = max(1, min(limit, 100))
            variables: Dict[str, Any] = {"first": limit}
            filter_arg = ""
            if team_id:
                variables["teamId"] = team_id
                filter_arg = "(filter: { team: { id: { eq: $teamId } } })"
            query = (
                f"query($first: Int!, $teamId: String) {{ issues{filter_arg} "
                f"(first: $first) {{ nodes {{ {_ISSUE_FIELDS} }} }} }}"
            )
            return self._graphql(query, variables)

        @self.mcp_server.tool()
        def search_issues(query: str, limit: int = 25) -> Any:
            """Search Linear issues by title/description text (limit 1-100)."""
            limit = max(1, min(limit, 100))
            variables = {"first": limit, "term": query}
            graphql = (
                "query($first: Int!, $term: String) { "
                "searchIssues(term: $term, first: $first) { "
                f"nodes {{ {_ISSUE_FIELDS} }} }} }}"
            )
            return self._graphql(graphql, variables)

        @self.mcp_server.tool()
        def get_issue(issue_id: str) -> Any:
            """Get one Linear issue by ID or identifier (e.g. ENG-123)."""
            graphql = (
                "query($id: String!) { issue(id: $id) { "
                f"{_ISSUE_FIELDS} }} }}"
            )
            return self._graphql(graphql, {"id": issue_id})

        @self.mcp_server.tool()
        def create_issue(
            title: str,
            team_id: str,
            description: str = "",
            assignee_id: Optional[str] = None,
        ) -> Any:
            """Create a Linear issue in a team."""
            variables: Dict[str, Any] = {
                "title": title,
                "teamId": team_id,
                "description": description,
            }
            if assignee_id:
                variables["assigneeId"] = assignee_id
            graphql = (
                "mutation($title: String!, $teamId: String!, $description: String, "
                "$assigneeId: String) { issueCreate(input: { title: $title, "
                "teamId: $teamId, description: $description, assigneeId: $assigneeId "
                f"}}) {{ success issue {{ {_ISSUE_FIELDS} }} }} }}"
            )
            return self._graphql(graphql, variables)
