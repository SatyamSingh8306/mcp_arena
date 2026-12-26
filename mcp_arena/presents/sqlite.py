"""SQLite MCP server — inspect and query a local SQLite database (stdlib only).

Read-only by default: queries must start with SELECT, WITH, or PRAGMA.
Pass ``read_only=False`` to also allow writes via ``execute_statement``.
"""
from typing import Any, Dict, List, Literal, Optional
import os
import sqlite3

from mcp_arena.mcp.server import BaseMCPServer

_READ_ONLY_PREFIXES = ("select", "with", "pragma")


class SQLiteMCPServer(BaseMCPServer):
    """MCP server for a local SQLite database file.

    The database path comes from ``db_path``, ``SQLITE_DB_PATH``, or
    defaults to ``database.db`` in the working directory.
    """

    _REQUIRED_EXTRAS: Dict[str, str] = {}

    def __init__(
        self,
        db_path: Optional[str] = None,
        read_only: bool = True,
        max_rows: int = 500,
        host: str = "127.0.0.1",
        port: int = 8000,
        transport: Literal["stdio", "sse", "streamable-http"] = "stdio",
        debug: bool = False,
        auto_register_tools: bool = True,
        **base_kwargs,
    ):
        self.db_path = db_path or os.getenv("SQLITE_DB_PATH") or "database.db"
        self.read_only = read_only
        self.max_rows = max(1, min(max_rows, 5000))

        super().__init__(
            name="SQLite MCP Server",
            description="Inspect and query a local SQLite database.",
            host=host,
            port=port,
            transport=transport,
            debug=debug,
            auto_register_tools=auto_register_tools,
            **base_kwargs,
        )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def _is_read_only_query(sql: str) -> bool:
        cleaned = sql.strip().lstrip("(").strip().lower()
        return any(cleaned.startswith(prefix) for prefix in _READ_ONLY_PREFIXES)

    def _register_tools(self) -> None:
        @self.mcp_server.tool()
        def list_tables() -> Dict[str, Any]:
            """List all tables in the database, with their CREATE statements."""
            try:
                with self._connect() as conn:
                    rows = conn.execute(
                        "SELECT name, sql FROM sqlite_master "
                        "WHERE type IN ('table', 'view') ORDER BY name"
                    ).fetchall()
                return {"tables": [
                    {"name": row["name"], "sql": row["sql"]} for row in rows
                ]}
            except sqlite3.Error as exc:
                return {"error": f"SQLite error: {exc}"}

        @self.mcp_server.tool()
        def describe_table(table_name: str) -> Dict[str, Any]:
            """Show column definitions for one table (PRAGMA table_info)."""
            safe = table_name.replace('"', '""')
            try:
                with self._connect() as conn:
                    rows = conn.execute(f'PRAGMA table_info("{safe}")').fetchall()
                if not rows:
                    return {"error": f"No table named '{table_name}'."}
                return {"table": table_name, "columns": [dict(row) for row in rows]}
            except sqlite3.Error as exc:
                return {"error": f"SQLite error: {exc}"}

        @self.mcp_server.tool()
        def run_query(sql: str) -> Dict[str, Any]:
            """Run a read-only SQL query (SELECT/WITH/PRAGMA); rows capped at max_rows."""
            if self.read_only and not self._is_read_only_query(sql):
                return {
                    "error": "Read-only mode: only SELECT, WITH, and PRAGMA queries "
                    "are allowed. Construct the server with read_only=False to write."
                }
            try:
                with self._connect() as conn:
                    cursor = conn.execute(sql)
                    rows = cursor.fetchmany(self.max_rows + 1) if cursor.description else []
                    columns = [d[0] for d in cursor.description] if cursor.description else []
                truncated = len(rows) > self.max_rows
                return {
                    "columns": columns,
                    "rows": [dict(row) for row in rows[: self.max_rows]],
                    "rowcount": len(rows[: self.max_rows]),
                    "truncated": truncated,
                }
            except sqlite3.Error as exc:
                return {"error": f"SQLite error: {exc}"}

        @self.mcp_server.tool()
        def execute_statement(sql: str) -> Dict[str, Any]:
            """Execute a write statement (INSERT/UPDATE/DELETE/...).

            Only available when the server was constructed with read_only=False.
            """
            if self.read_only:
                return {
                    "error": "Read-only mode: construct the server with "
                    "read_only=False to execute write statements."
                }
            try:
                with self._connect() as conn:
                    cursor = conn.execute(sql)
                    conn.commit()
                return {"status": "success", "rowcount": cursor.rowcount}
            except sqlite3.Error as exc:
                return {"error": f"SQLite error: {exc}"}
