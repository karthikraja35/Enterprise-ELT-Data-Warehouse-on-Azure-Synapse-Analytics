-- ============================================================
-- Control Database Schema
-- Run once on the Azure SQL control database
-- ============================================================

-- Pipeline control table (drives metadata-driven ADF pipelines)
CREATE TABLE dbo.pipeline_control (
    table_id          INT           IDENTITY(1,1)  PRIMARY KEY,
    source_system     VARCHAR(50)   NOT NULL,   -- 'sqlserver' | 'rest_api' | 'blob'
    source_schema     VARCHAR(50)   NOT NULL,
    source_table      VARCHAR(100)  NOT NULL,
    sink_container    VARCHAR(50)   NOT NULL,   -- 'bronze'
    sink_path         VARCHAR(200)  NOT NULL,   -- relative path inside container
    load_type         VARCHAR(20)   NOT NULL    CHECK (load_type IN ('full','incremental')),
    watermark_column  VARCHAR(100)  NULL,       -- required for incremental
    last_watermark    DATETIME2(7)  NULL,
    last_run_at       DATETIME2(7)  NULL,
    last_row_count    INT           NULL,
    is_active         BIT           NOT NULL    DEFAULT 1,
    created_at        DATETIME2(7)  NOT NULL    DEFAULT GETUTCDATE(),
    updated_at        DATETIME2(7)  NOT NULL    DEFAULT GETUTCDATE()
);

-- Pipeline run audit log
CREATE TABLE dbo.pipeline_run_log (
    log_id            INT           IDENTITY(1,1)  PRIMARY KEY,
    proc_name         VARCHAR(200)  NOT NULL,
    run_date          DATE          NOT NULL,
    rows_inserted     INT           NULL,
    rows_updated      INT           NULL,
    duration_seconds  INT           NULL,
    status            VARCHAR(20)   NOT NULL,
    error_message     NVARCHAR(MAX) NULL,
    logged_at         DATETIME2(7)  NOT NULL    DEFAULT GETUTCDATE()
);

-- Sample rows (edit to match your source systems)
INSERT INTO dbo.pipeline_control (source_system, source_schema, source_table, sink_container, sink_path, load_type, watermark_column)
VALUES
    ('sqlserver', 'sales',   'orders',        'bronze', 'sqlserver/sales/orders',        'incremental', 'updated_at'),
    ('sqlserver', 'sales',   'order_items',   'bronze', 'sqlserver/sales/order_items',   'incremental', 'updated_at'),
    ('sqlserver', 'crm',     'customers',     'bronze', 'sqlserver/crm/customers',       'incremental', 'modified_date'),
    ('sqlserver', 'crm',     'contacts',      'bronze', 'sqlserver/crm/contacts',        'incremental', 'modified_date'),
    ('sqlserver', 'finance', 'invoices',      'bronze', 'sqlserver/finance/invoices',    'incremental', 'invoice_date'),
    ('rest_api',  'hrm',     'employees',     'bronze', 'api/hrm/employees',             'full',        NULL),
    ('blob',      'uploads', 'product_feed',  'bronze', 'blob/uploads/product_feed',     'full',        NULL);
