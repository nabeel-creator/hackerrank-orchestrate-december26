"""SQLite connection pool for read-only dataset access."""

import sqlite3
from pathlib import Path
from typing import Any


DB_FILES = {
    "ads": "ads.sqlite",
    "case_scopes": "case_scopes.sqlite",
    "delivery_report": "delivery_report.sqlite",
    "outcome_reports": "outcome_reports.sqlite",
    "secondary_reports": "secondary_reports.sqlite",
    "ad_limits": "ad_limits.sqlite",
    "ab_tests": "ab_tests.sqlite",
    "video_segment_metrics": "video_segment_metrics.sqlite",
}


class DatabaseError(RuntimeError):
    """Raised when a required SQLite database or table cannot be accessed."""


class DatabasePool:
    """Manages reusable read-only SQLite connections to the competition databases."""

    def __init__(self, dataset_dir: Path) -> None:
        self.dataset_dir = Path(dataset_dir)
        self._conns: dict[str, sqlite3.Connection] = {}

    def get_connection(self, db_name: str) -> sqlite3.Connection:
        """Return a cached read-only SQLite connection for db_name."""
        if db_name not in DB_FILES:
            raise DatabaseError(f"Unknown database key: {db_name}")
        if db_name not in self._conns:
            db_path = self.dataset_dir / DB_FILES[db_name]
            if not db_path.exists():
                raise DatabaseError(f"Database file not found: {db_path}")
            uri = f"file:{db_path.as_posix()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            self._conns[db_name] = conn
        return self._conns[db_name]

    def query(self, db_name: str, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        """Execute a parameterized SELECT query and return rows as dicts."""
        conn = self.get_connection(db_name)
        try:
            cur = conn.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]
        except sqlite3.Error as exc:
            raise DatabaseError(f"SQLite error in {db_name}: {exc}") from exc

    def close(self) -> None:
        """Close all open SQLite connections."""
        for conn in self._conns.values():
            conn.close()
        self._conns.clear()
