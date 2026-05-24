-- ============================================================
-- Gold Layer Views — Synapse Analytics Dedicated SQL Pool
-- Optimised for Power BI DirectQuery & Import
-- ============================================================

-- ── 1. Sales Summary by Region & Month ───────────────────────────────────
CREATE OR ALTER VIEW gold.vw_sales_summary_monthly AS
SELECT
    YEAR(order_date)                        AS year,
    MONTH(order_date)                       AS month,
    DATEFROMPARTS(YEAR(order_date), MONTH(order_date), 1) AS month_start,
    region_code,
    channel,
    COUNT(DISTINCT order_id)                AS total_orders,
    COUNT(DISTINCT customer_id)             AS unique_customers,
    SUM(order_amount)                       AS gross_revenue,
    SUM(discount_amount)                    AS total_discounts,
    SUM(net_amount)                         AS net_revenue,
    AVG(net_amount)                         AS avg_order_value,
    SUM(SUM(net_amount)) OVER (
        PARTITION BY region_code, YEAR(order_date)
        ORDER BY MONTH(order_date)
        ROWS UNBOUNDED PRECEDING
    )                                       AS ytd_net_revenue
FROM gold.fact_orders
WHERE status NOT IN ('cancelled', 'returned')
GROUP BY
    YEAR(order_date),
    MONTH(order_date),
    region_code,
    channel;
GO

-- ── 2. Customer 360 ───────────────────────────────────────────────────────
CREATE OR ALTER VIEW gold.vw_customer_360 AS
SELECT
    c.customer_id,
    c.customer_name,
    c.email,
    c.segment,
    c.region_code,
    c.account_manager,
    COUNT(DISTINCT o.order_id)              AS lifetime_orders,
    MIN(o.order_date)                       AS first_order_date,
    MAX(o.order_date)                       AS last_order_date,
    SUM(o.net_amount)                       AS lifetime_value,
    AVG(o.net_amount)                       AS avg_order_value,
    DATEDIFF(DAY, MAX(o.order_date), GETUTCDATE()) AS days_since_last_order,
    CASE
        WHEN SUM(o.net_amount) > 100000 THEN 'Platinum'
        WHEN SUM(o.net_amount) > 50000  THEN 'Gold'
        WHEN SUM(o.net_amount) > 10000  THEN 'Silver'
        ELSE 'Bronze'
    END                                     AS customer_tier
FROM gold.dim_customer c
LEFT JOIN gold.fact_orders o
    ON c.customer_id = o.customer_id
   AND o.status NOT IN ('cancelled', 'returned')
GROUP BY
    c.customer_id, c.customer_name, c.email,
    c.segment, c.region_code, c.account_manager;
GO

-- ── 3. Product Performance ────────────────────────────────────────────────
CREATE OR ALTER VIEW gold.vw_product_performance AS
SELECT
    p.product_id,
    p.product_name,
    p.category,
    p.subcategory,
    p.unit_cost,
    SUM(o.net_amount)                       AS total_revenue,
    COUNT(o.order_id)                       AS total_units_sold,
    SUM(o.net_amount) - SUM(p.unit_cost * 1) AS gross_profit,
    ROUND(
        100.0 * (SUM(o.net_amount) - SUM(p.unit_cost)) / NULLIF(SUM(o.net_amount), 0),
        2
    )                                       AS margin_pct,
    RANK() OVER (PARTITION BY p.category ORDER BY SUM(o.net_amount) DESC) AS revenue_rank_in_category
FROM gold.dim_product p
LEFT JOIN gold.fact_orders o ON p.product_id = o.product_id
GROUP BY
    p.product_id, p.product_name, p.category,
    p.subcategory, p.unit_cost;
GO
