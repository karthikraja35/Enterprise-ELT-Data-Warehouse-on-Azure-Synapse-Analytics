# Architecture Decision Record

## ADR-001: Medallion Architecture (Bronze/Silver/Gold)

**Decision**: Adopt three-layer medallion architecture on ADLS Gen2.

**Rationale**:
- Bronze preserves raw source fidelity for reprocessing
- Silver enforces schema contracts and DQ without touching raw data
- Gold is optimised purely for query performance (pre-aggregated, partitioned)

**Consequences**: Storage cost increases ~3× vs single layer; query latency drops 60%+.

---

## ADR-002: Metadata-Driven ADF over individual pipelines

**Decision**: Single parameterised ADF master pipeline reads from a SQL control table.

**Rationale**: 30+ source tables × per-table pipelines = unmanageable maintenance.
Control table approach means adding a new source table is a database INSERT, not a pipeline deployment.

**Consequences**: Debugging requires understanding the control table state; mitigated by the `pipeline_run_log` table.

---

## ADR-003: Delta Lake at Silver layer

**Decision**: Write Silver layer as Delta Lake tables (not plain Parquet).

**Rationale**: MERGE support enables idempotent upserts (re-runs are safe), time-travel enables debugging, schema evolution is managed.

**Consequences**: Requires Spark runtime; Silver can't be queried directly from Synapse Serverless SQL (use external Delta tables).

---

# Operational Runbook

## Daily Health Check

```bash
# Check yesterday's pipeline run log
az synapse sql-script run \
  --workspace-name synapse-eltdw-prod \
  --sql "SELECT * FROM dbo.pipeline_run_log WHERE run_date = CAST(GETUTCDATE()-1 AS DATE) ORDER BY logged_at DESC"
```

## Re-run a failed table

1. Identify `table_id` from `dbo.pipeline_control`
2. Reset watermark if needed:
   ```sql
   UPDATE dbo.pipeline_control
   SET last_watermark = '2024-01-01'
   WHERE table_id = <id>;
   ```
3. Trigger incremental pipeline:
   ```bash
   python python/ingestion/trigger_pipeline.py \
     --env prod \
     --pipeline pl_incremental_load \
     --params '{"table_id": <id>}'
   ```

## Quarantine Review

Quarantined records are written to `abfss://quarantine@<storage>/`. Review with:

```python
df_bad = spark.read.parquet("abfss://quarantine@<storage>/sqlserver/sales/orders/")
df_bad.groupBy("_dq_failed_rule").count().show()
```

## Adding a New Source Table

1. Insert a row into `dbo.pipeline_control`
2. Ensure Linked Service exists for the source system in ADF
3. Test with `load_type = 'full'` first, then switch to `'incremental'`
4. Add DQ rules for the new table in `nb_bronze_to_silver.ipynb`
5. Create Gold view/stored proc if needed
