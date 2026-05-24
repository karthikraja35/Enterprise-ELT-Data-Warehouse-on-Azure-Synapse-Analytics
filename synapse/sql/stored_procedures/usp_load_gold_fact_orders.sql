-- ============================================================
-- Stored Procedure: usp_load_gold_fact_orders
-- Layer:           Silver → Gold
-- Description:     Aggregates and loads the fact_orders Gold table
--                  from the Silver Delta external table.
--                  Implements SCD Type 1 upsert pattern.
-- ============================================================
CREATE OR ALTER PROCEDURE dbo.usp_load_gold_fact_orders
    @run_date       DATE    = NULL,
    @full_reload    BIT     = 0
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF @run_date IS NULL SET @run_date = CAST(GETUTCDATE() AS DATE);

    DECLARE @rows_inserted  INT = 0;
    DECLARE @rows_updated   INT = 0;
    DECLARE @start_time     DATETIME2 = GETUTCDATE();

    -- ── STEP 1: Stage incoming Silver data ────────────────────────────────
    DROP TABLE IF EXISTS #stg_orders;

    SELECT
        o.order_id,
        o.customer_id,
        o.product_id,
        CAST(o.order_date AS DATE)              AS order_date,
        o.order_amount,
        o.discount_amount,
        o.order_amount - o.discount_amount      AS net_amount,
        o.status,
        o.channel,
        o.region_code,
        GETUTCDATE()                            AS _loaded_at
    INTO #stg_orders
    FROM silver.vw_orders o            -- external table over ADLS Silver Delta
    WHERE (@full_reload = 1 OR CAST(o._run_date AS DATE) = @run_date)
      AND o.order_id IS NOT NULL
      AND o.order_amount > 0;

    -- ── STEP 2: UPSERT into Gold fact table ───────────────────────────────
    BEGIN TRANSACTION;

        MERGE gold.fact_orders        AS tgt
        USING #stg_orders             AS src
        ON tgt.order_id = src.order_id
        WHEN MATCHED AND (
                tgt.order_amount  <> src.order_amount
             OR tgt.status        <> src.status
             OR tgt.net_amount    <> src.net_amount
        ) THEN UPDATE SET
            tgt.order_amount    = src.order_amount,
            tgt.discount_amount = src.discount_amount,
            tgt.net_amount      = src.net_amount,
            tgt.status          = src.status,
            tgt._loaded_at      = src._loaded_at
        WHEN NOT MATCHED BY TARGET THEN INSERT (
            order_id, customer_id, product_id, order_date,
            order_amount, discount_amount, net_amount,
            status, channel, region_code, _loaded_at
        ) VALUES (
            src.order_id, src.customer_id, src.product_id, src.order_date,
            src.order_amount, src.discount_amount, src.net_amount,
            src.status, src.channel, src.region_code, src._loaded_at
        );

        SET @rows_inserted = @@ROWCOUNT;

    COMMIT TRANSACTION;

    -- ── STEP 3: Log run metrics ───────────────────────────────────────────
    INSERT INTO dbo.pipeline_run_log (
        proc_name, run_date, rows_inserted, rows_updated,
        duration_seconds, status, logged_at
    )
    VALUES (
        'usp_load_gold_fact_orders',
        @run_date,
        @rows_inserted,
        @rows_updated,
        DATEDIFF(SECOND, @start_time, GETUTCDATE()),
        'SUCCESS',
        GETUTCDATE()
    );

    SELECT
        @rows_inserted  AS rows_inserted,
        @rows_updated   AS rows_updated,
        DATEDIFF(SECOND, @start_time, GETUTCDATE()) AS duration_seconds;
END;
GO


-- ============================================================
-- Stored Procedure: usp_update_watermark
-- Description:     Updates the watermark in the control table
--                  after a successful incremental load.
-- ============================================================
CREATE OR ALTER PROCEDURE dbo.usp_update_watermark
    @table_id       INT,
    @new_watermark  DATETIME2,
    @rows_copied    INT = 0
AS
BEGIN
    SET NOCOUNT ON;

    UPDATE dbo.pipeline_control
    SET
        last_watermark = @new_watermark,
        last_run_at    = GETUTCDATE(),
        last_row_count = @rows_copied
    WHERE table_id = @table_id;

    IF @@ROWCOUNT = 0
        THROW 50001, 'table_id not found in pipeline_control', 1;
END;
GO
