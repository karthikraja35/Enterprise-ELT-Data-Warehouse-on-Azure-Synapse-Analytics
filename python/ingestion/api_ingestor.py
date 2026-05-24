"""
ingestion/api_ingestor.py
─────────────────────────
Generic REST API → ADLS Gen2 Bronze ingestor.
Handles pagination, auth, and writing newline-delimited JSON to ADLS.

Supported auth methods:
  - bearer_token  (OAuth2 client_credentials flow)
  - api_key       (header-based)
  - basic         (username/password)
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Any, Generator, Iterator
from urllib.parse import urlencode

import requests
from azure.identity import DefaultAzureCredential
from azure.storage.filedatalake import DataLakeServiceClient

logger = logging.getLogger(__name__)


class ApiIngestor:
    """Pull data from a paginated REST API and land it in ADLS Gen2 Bronze."""

    def __init__(
        self,
        storage_account: str,
        bronze_container: str = "bronze",
    ) -> None:
        credential = DefaultAzureCredential()
        self._dls = DataLakeServiceClient(
            account_url=f"https://{storage_account}.dfs.core.windows.net",
            credential=credential,
        )
        self._container = bronze_container

    # ── Auth helpers ─────────────────────────────────────────────────────

    @staticmethod
    def _get_bearer_token(token_url: str, client_id: str, client_secret: str, scope: str) -> str:
        resp = requests.post(token_url, data={
            "grant_type":    "client_credentials",
            "client_id":     client_id,
            "client_secret": client_secret,
            "scope":         scope,
        }, timeout=30)
        resp.raise_for_status()
        return resp.json()["access_token"]

    # ── Pagination strategies ─────────────────────────────────────────────

    def _paginate_offset(
        self,
        session: requests.Session,
        base_url: str,
        params: dict,
        page_size: int,
        data_key: str,
    ) -> Generator[list[dict], None, None]:
        """Offset/limit pagination."""
        offset = 0
        while True:
            params.update({"limit": page_size, "offset": offset})
            resp = session.get(base_url, params=params, timeout=60)
            resp.raise_for_status()
            page = resp.json().get(data_key, [])
            if not page:
                break
            yield page
            if len(page) < page_size:
                break
            offset += page_size

    def _paginate_cursor(
        self,
        session: requests.Session,
        base_url: str,
        params: dict,
        cursor_key: str,
        data_key: str,
    ) -> Generator[list[dict], None, None]:
        """Cursor-based pagination."""
        cursor = None
        while True:
            if cursor:
                params[cursor_key] = cursor
            resp = session.get(base_url, params=params, timeout=60)
            resp.raise_for_status()
            body = resp.json()
            page = body.get(data_key, [])
            if not page:
                break
            yield page
            cursor = body.get("next_cursor") or body.get("nextPageToken")
            if not cursor:
                break

    # ── Main method ───────────────────────────────────────────────────────

    def ingest(
        self,
        source_name: str,
        endpoint: str,
        auth_config: dict,
        params: dict | None = None,
        pagination: str = "offset",    # "offset" | "cursor" | "none"
        page_size: int = 500,
        data_key: str = "data",
        adls_path_prefix: str | None = None,
    ) -> dict:
        """
        Fetch all pages from *endpoint* and write NDJSON to Bronze.

        Args:
            source_name:     Short name used in the ADLS path (e.g. 'crm').
            endpoint:        Full API URL.
            auth_config:     Dict with keys: type, plus type-specific fields.
            params:          Extra query parameters.
            pagination:      Pagination strategy.
            page_size:       Records per page (for offset pagination).
            data_key:        JSON key that holds the records array.
            adls_path_prefix: Override default Bronze path.

        Returns:
            Run metrics dict.
        """
        session = requests.Session()
        session.headers.update({"Accept": "application/json"})

        # ── Configure auth
        auth_type = auth_config.get("type", "none")
        if auth_type == "bearer_token":
            token = self._get_bearer_token(
                auth_config["token_url"],
                auth_config["client_id"],
                auth_config["client_secret"],
                auth_config.get("scope", ""),
            )
            session.headers["Authorization"] = f"Bearer {token}"
        elif auth_type == "api_key":
            session.headers[auth_config["header_name"]] = auth_config["api_key"]
        elif auth_type == "basic":
            session.auth = (auth_config["username"], auth_config["password"])

        # ── Paginate
        params = params or {}
        pages: Iterator
        if pagination == "offset":
            pages = self._paginate_offset(session, endpoint, params, page_size, data_key)
        elif pagination == "cursor":
            pages = self._paginate_cursor(session, endpoint, params, auth_config.get("cursor_key", "cursor"), data_key)
        else:
            resp = session.get(endpoint, params=params, timeout=60)
            resp.raise_for_status()
            pages = iter([resp.json().get(data_key, [])])

        # ── Write to ADLS
        now = datetime.now(timezone.utc)
        adls_path = adls_path_prefix or (
            f"api/{source_name}/{now.strftime('%Y/%m/%d')}/{source_name}_{now.strftime('%H%M%S')}.ndjson"
        )
        fs = self._dls.get_file_system_client(self._container)
        file_client = fs.get_file_client(adls_path)
        file_client.create_file()

        total_rows = 0
        for page in pages:
            chunk = "\n".join(json.dumps(r) for r in page) + "\n"
            file_client.append_data(chunk.encode(), offset=total_rows * 0, length=len(chunk.encode()))
            total_rows += len(page)
            logger.info("Written %d rows so far…", total_rows)

        file_client.flush_data(total_rows)  # type: ignore[arg-type]

        metrics = {
            "source": source_name,
            "endpoint": endpoint,
            "adls_path": f"abfss://{self._container}@.../{adls_path}",
            "total_rows": total_rows,
            "run_time": now.isoformat(),
            "status": "SUCCESS",
        }
        logger.info("Ingest complete: %s", metrics)
        return metrics
