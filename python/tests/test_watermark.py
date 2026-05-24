"""
tests/unit/test_watermark.py
────────────────────────────
Unit tests for WatermarkManager using mocked pyodbc connections.
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from python.utils.watermark import WatermarkManager


DUMMY_CONN_STR = "Driver={ODBC Driver 18 for SQL Server};Server=test;Database=ctrl;Uid=u;Pwd=p"


@pytest.fixture()
def mgr():
    return WatermarkManager(DUMMY_CONN_STR)


class TestGetWatermark:
    def test_returns_utc_aware_datetime(self, mgr):
        naive_dt = datetime(2024, 3, 15, 10, 0, 0)
        mock_row = (naive_dt,)

        with patch("python.utils.watermark.pyodbc.connect") as mock_conn:
            mock_cursor = MagicMock()
            mock_cursor.fetchone.return_value = mock_row
            mock_conn.return_value.__enter__.return_value.execute.return_value = mock_cursor

            result = mgr.get_watermark(table_id=1)

        assert result.tzinfo is not None
        assert result.tzinfo == timezone.utc
        assert result.year == 2024

    def test_returns_none_for_first_load(self, mgr):
        with patch("python.utils.watermark.pyodbc.connect") as mock_conn:
            mock_cursor = MagicMock()
            mock_cursor.fetchone.return_value = (None,)
            mock_conn.return_value.__enter__.return_value.execute.return_value = mock_cursor

            result = mgr.get_watermark(table_id=99)

        assert result is None

    def test_raises_for_missing_table_id(self, mgr):
        with patch("python.utils.watermark.pyodbc.connect") as mock_conn:
            mock_cursor = MagicMock()
            mock_cursor.fetchone.return_value = None
            mock_conn.return_value.__enter__.return_value.execute.return_value = mock_cursor

            with pytest.raises(ValueError, match="not found"):
                mgr.get_watermark(table_id=9999)


class TestUpdateWatermark:
    def test_calls_stored_proc_with_correct_args(self, mgr):
        new_wm = datetime(2024, 3, 16, 12, 0, 0, tzinfo=timezone.utc)

        with patch("python.utils.watermark.pyodbc.connect") as mock_conn:
            mock_cx = MagicMock()
            mock_conn.return_value.__enter__.return_value = mock_cx

            mgr.update_watermark(table_id=3, new_watermark=new_wm, rows_copied=500)

            mock_cx.execute.assert_called_once()
            call_args = mock_cx.execute.call_args[0]
            assert "usp_update_watermark" in call_args[0]
            assert call_args[1] == 3
            assert call_args[2] == new_wm
            assert call_args[3] == 500
            mock_cx.commit.assert_called_once()


class TestGetActiveTables:
    def test_returns_list_of_dicts(self, mgr):
        cols = ["table_id", "source_system", "source_schema", "source_table",
                "sink_container", "sink_path", "load_type", "watermark_column", "last_watermark"]
        rows = [
            (1, "sqlserver", "sales", "orders", "bronze", "sqlserver/sales/orders", "incremental", "updated_at", None),
            (2, "rest_api",  "crm",   "contacts", "bronze", "api/crm/contacts",     "incremental", "modified_date", None),
        ]

        with patch("python.utils.watermark.pyodbc.connect") as mock_conn:
            mock_cursor = MagicMock()
            mock_cursor.description = [(c,) for c in cols]
            mock_cursor.fetchall.return_value = rows
            mock_conn.return_value.__enter__.return_value.execute.return_value = mock_cursor

            result = mgr.get_active_tables()

        assert len(result) == 2
        assert result[0]["source_table"] == "orders"
        assert result[1]["source_system"] == "rest_api"
