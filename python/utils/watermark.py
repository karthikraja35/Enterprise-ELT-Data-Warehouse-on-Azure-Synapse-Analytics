"""
utils/watermark.py
──────────────────
Watermark management for incremental ELT loads.
Reads/writes to the pipeline_control table in Azure SQL DB.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

import pyodbc

logger = logging.getLogger(__name__)


class WatermarkManager:
    """Manages watermark state for incremental pipeline runs."""

    def __init__(self, conn_str: str) -> None:
        """
        Args:
            conn_str: ODBC connection string for the Azure SQL control DB.
                      Use Key Vault reference in production:
                      ``os.environ['AZ_SQL_CONTROL_CONN_STR']``
        """
        self._conn_str = conn_str

    def _connect(self) -> pyodbc.Connection:
        return pyodbc.connect(self._conn_str, timeout=30)

    def get_watermark(self, table_id: int) -> Optional[datetime]:
        """
        Return the last successful watermark for *table_id*.

        Returns:
            A timezone-aware UTC datetime, or ``None`` if the table
            has never been loaded (first full load).
        """
        sql = """
            SELECT last_watermark
            FROM   dbo.pipeline_control
            WHERE  table_id = ?
        """
        with self._connect() as conn:
            row = conn.execute(sql, table_id).fetchone()

        if row is None:
            raise ValueError(f"table_id {table_id} not found in pipeline_control")

        wm = row[0]
        if wm is None:
            logger.info("table_id=%d — no previous watermark (first load)", table_id)
            return None

        # Ensure UTC-aware
        if wm.tzinfo is None:
            wm = wm.replace(tzinfo=timezone.utc)
        logger.info("table_id=%d — watermark=%s", table_id, wm.isoformat())
        return wm

    def update_watermark(
        self,
        table_id: int,
        new_watermark: datetime,
        rows_copied: int = 0,
    ) -> None:
        """
        Persist *new_watermark* after a successful pipeline run.

        Args:
            table_id:      Row id in dbo.pipeline_control.
            new_watermark: The high-water mark from the source (max timestamp).
            rows_copied:   Number of rows ingested in this run.
        """
        sql = """
            EXEC dbo.usp_update_watermark
                @table_id       = ?,
                @new_watermark  = ?,
                @rows_copied    = ?
        """
        with self._connect() as conn:
            conn.execute(sql, table_id, new_watermark, rows_copied)
            conn.commit()

        logger.info(
            "table_id=%d — watermark updated to %s (%d rows)",
            table_id,
            new_watermark.isoformat(),
            rows_copied,
        )

    def get_active_tables(self) -> list[dict]:
        """Return all active pipeline_control rows as dicts."""
        sql = """
            SELECT  table_id, source_system, source_schema, source_table,
                    sink_container, sink_path, load_type,
                    watermark_column, last_watermark
            FROM    dbo.pipeline_control
            WHERE   is_active = 1
            ORDER BY table_id
        """
        with self._connect() as conn:
            cursor = conn.execute(sql)
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]


# ── CLI helper ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse, os, json

    parser = argparse.ArgumentParser(description="Watermark CLI")
    parser.add_argument("action", choices=["get", "update", "list"])
    parser.add_argument("--table-id", type=int)
    parser.add_argument("--new-watermark", type=str, help="ISO 8601 datetime")
    parser.add_argument("--rows", type=int, default=0)
    args = parser.parse_args()

    conn = os.environ["AZ_SQL_CONTROL_CONN_STR"]
    mgr  = WatermarkManager(conn)

    if args.action == "get":
        wm = mgr.get_watermark(args.table_id)
        print(wm.isoformat() if wm else "None")

    elif args.action == "update":
        new_wm = datetime.fromisoformat(args.new_watermark)
        mgr.update_watermark(args.table_id, new_wm, args.rows)
        print("OK")

    elif args.action == "list":
        tables = mgr.get_active_tables()
        print(json.dumps(tables, default=str, indent=2))
