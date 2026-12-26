"""Git MCP server — inspect a local repository with read-only git commands.

Every tool wraps a read-only ``git`` invocation (status, log, diff, branches,
show) run against ``repo_path`` via subprocess — no third-party git library
and no writes to the repository.
"""
from typing import Any, Dict, Literal, Optional
import os
import shutil
import subprocess

from mcp_arena.mcp.server import BaseMCPServer


class GitMCPServer(BaseMCPServer):
    """Read-only inspection of a local git repository.

    ``repo_path`` comes from the constructor, ``GIT_REPO_PATH``, or the
    current working directory. Requires ``git`` on PATH (checked lazily, at
    call time, so importing/constructing the server never fails).
    """

    _REQUIRED_EXTRAS: Dict[str, str] = {}

    def __init__(
        self,
        repo_path: Optional[str] = None,
        timeout: float = 30.0,
        host: str = "127.0.0.1",
        port: int = 8000,
        transport: Literal["stdio", "sse", "streamable-http"] = "stdio",
        debug: bool = False,
        auto_register_tools: bool = True,
        **base_kwargs,
    ):
        self.repo_path = repo_path or os.getenv("GIT_REPO_PATH") or "."
        self.timeout = timeout

        super().__init__(
            name="Git MCP Server",
            description="Inspect a local git repository (status, log, diff, branches).",
            host=host,
            port=port,
            transport=transport,
            debug=debug,
            auto_register_tools=auto_register_tools,
            **base_kwargs,
        )

    def _run_git(self, *args: str) -> Dict[str, Any]:
        if shutil.which("git") is None:
            return {"error": "`git` was not found on PATH."}
        try:
            result = subprocess.run(
                ["git", "-C", self.repo_path, *args],
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"error": f"git command failed: {exc}"}
        if result.returncode != 0:
            return {"error": (result.stderr or result.stdout or "git command failed").strip()}
        return {"output": result.stdout.strip(), "returncode": 0}

    def _register_tools(self) -> None:
        @self.mcp_server.tool()
        def git_status() -> Dict[str, Any]:
            """Show working-tree status (short format)."""
            return self._run_git("status", "--short", "--branch")

        @self.mcp_server.tool()
        def git_log(limit: int = 20) -> Dict[str, Any]:
            """Show recent commits, newest first (limit clamped to 1-100)."""
            limit = max(1, min(limit, 100))
            return self._run_git(
                "log", f"--max-count={limit}", "--oneline", "--decorate"
            )

        @self.mcp_server.tool()
        def git_diff(staged: bool = False, ref: str = "") -> Dict[str, Any]:
            """Show unstaged changes, or staged changes when staged=True."""
            args = ["diff"]
            if staged:
                args.append("--cached")
            if ref:
                args.append(ref)
            return self._run_git(*args)

        @self.mcp_server.tool()
        def list_branches() -> Dict[str, Any]:
            """List local branches, marking the current one."""
            return self._run_git("branch", "-a")

        @self.mcp_server.tool()
        def git_show(revision: str = "HEAD") -> Dict[str, Any]:
            """Show a commit/revision and its diff (defaults to HEAD)."""
            return self._run_git("show", "--stat", revision)
