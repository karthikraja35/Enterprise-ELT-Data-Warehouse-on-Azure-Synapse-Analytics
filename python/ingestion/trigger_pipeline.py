"""
ingestion/trigger_pipeline.py
─────────────────────────────
Programmatically trigger an ADF pipeline run and poll until completion.
Uses Azure SDK with DefaultAzureCredential (Managed Identity in production,
az login locally).

Usage:
    python trigger_pipeline.py --env dev --pipeline pl_master_ingest
    python trigger_pipeline.py --env prod --pipeline pl_incremental_load \
        --params '{"source_table": "orders", "table_id": 3}'
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from pathlib import Path

from azure.identity import DefaultAzureCredential
from azure.mgmt.datafactory import DataFactoryManagementClient
from azure.mgmt.datafactory.models import RunFilterParameters
from datetime import datetime, timezone

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)


def load_config(env: str) -> dict:
    config_path = Path(__file__).parent.parent.parent / "config" / f"env.{env}.json"
    if not config_path.exists():
        raise FileNotFoundError(
            f"Config not found: {config_path}\n"
            f"Copy config/env.example.json → config/env.{env}.json and fill in values."
        )
    return json.loads(config_path.read_text())


def trigger_pipeline(
    env: str,
    pipeline_name: str,
    params: dict | None = None,
    poll_interval: int = 20,
    timeout_minutes: int = 180,
) -> str:
    """
    Trigger *pipeline_name* in the ADF workspace configured for *env*.

    Returns:
        The final run status string (e.g. 'Succeeded', 'Failed').
    """
    cfg = load_config(env)
    credential = DefaultAzureCredential()

    client = DataFactoryManagementClient(credential, cfg["subscription_id"])

    logger.info("Triggering pipeline '%s' in factory '%s' [env=%s]", pipeline_name, cfg["adf_name"], env)

    run_response = client.pipelines.create_run(
        resource_group_name=cfg["resource_group"],
        factory_name=cfg["adf_name"],
        pipeline_name=pipeline_name,
        parameters=params or {},
    )
    run_id = run_response.run_id
    logger.info("Pipeline run_id: %s", run_id)

    # ── Poll for completion ────────────────────────────────────────────────
    deadline = time.time() + timeout_minutes * 60
    terminal = {"Succeeded", "Failed", "Cancelled"}

    while time.time() < deadline:
        run = client.pipeline_runs.get(
            resource_group_name=cfg["resource_group"],
            factory_name=cfg["adf_name"],
            run_id=run_id,
        )
        status = run.status
        logger.info("Status: %s | Duration: %ss", status, run.duration_in_ms // 1000 if run.duration_in_ms else "–")

        if status in terminal:
            if status == "Failed":
                logger.error("Pipeline FAILED. Message: %s", run.message)
            else:
                logger.info("Pipeline %s in %ss", status, run.duration_in_ms // 1000)
            return status

        time.sleep(poll_interval)

    raise TimeoutError(f"Pipeline did not complete within {timeout_minutes} minutes")


def main() -> None:
    parser = argparse.ArgumentParser(description="Trigger an ADF pipeline run")
    parser.add_argument("--env",      required=True, help="dev | staging | prod")
    parser.add_argument("--pipeline", required=True, help="ADF pipeline name")
    parser.add_argument("--params",   default="{}", help="JSON string of pipeline parameters")
    parser.add_argument("--timeout",  type=int, default=180, help="Timeout in minutes")
    args = parser.parse_args()

    params = json.loads(args.params)
    status = trigger_pipeline(
        env=args.env,
        pipeline_name=args.pipeline,
        params=params,
        timeout_minutes=args.timeout,
    )

    exit(0 if status == "Succeeded" else 1)


if __name__ == "__main__":
    main()
