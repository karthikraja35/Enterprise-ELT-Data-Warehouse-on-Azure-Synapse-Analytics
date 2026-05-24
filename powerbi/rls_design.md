# Power BI Row-Level Security (RLS) Design

## Overview

The Power BI semantic model connected to Azure Synapse Analytics Gold layer enforces **dynamic Row-Level Security** so each business stakeholder sees only the data they are authorised to view.

---

## Role Matrix

| Role Name | Filter Applied | Audience |
|---|---|---|
| `Region_APAC` | `region_code = 'APAC'` | APAC sales team |
| `Region_EMEA` | `region_code = 'EMEA'` | EMEA sales team |
| `Region_AMER` | `region_code = 'AMER'` | AMER sales team |
| `Finance_Global` | No region filter | Finance & C-suite |
| `Product_Manager` | Own `product_id` list only | Product managers |

---

## Dynamic Security Filter (DAX)

All regional roles use a single dynamic DAX expression on the `dim_user_region` security table:

```dax
[user_email] = USERPRINCIPALNAME()
```

This table (`gold.rls_user_region`) maps each Azure AD UPN to one or more `region_code` values and is refreshed nightly from Azure AD group membership.

---

## Semantic Model DAX Measures

```dax
-- Net Revenue
Net Revenue =
CALCULATE(
    SUMX(
        fact_orders,
        fact_orders[order_amount] - fact_orders[discount_amount]
    ),
    fact_orders[status] <> "cancelled"
)

-- MoM Revenue Growth %
MoM Growth % =
VAR current_month = [Net Revenue]
VAR prev_month    = CALCULATE([Net Revenue], DATEADD('dim_date'[date], -1, MONTH))
RETURN
    DIVIDE(current_month - prev_month, prev_month, BLANK())

-- Customer Lifetime Value
CLV =
CALCULATE(
    SUMX(fact_orders, fact_orders[net_amount]),
    ALLEXCEPT(dim_customer, dim_customer[customer_id])
)
```

---

## Deployment Checklist

- [ ] Publish `.pbix` to Power BI Premium workspace
- [ ] Enable **DirectQuery** mode against Synapse dedicated SQL pool
- [ ] Create roles in Power BI service matching the matrix above
- [ ] Assign Azure AD groups to each Power BI role
- [ ] Schedule dataset refresh: daily at 06:00 UTC (after Gold layer load)
- [ ] Enable **Query caching** for Gold aggregation views
- [ ] Test RLS with "View As Role" for each role

---

## Performance Recommendations

- Use **Import mode** for `dim_date`, `dim_product`, `dim_customer` (stable dimensions)
- Use **DirectQuery** for `fact_orders` (large, frequently updated)
- Pre-aggregate in Gold views using `vw_sales_summary_monthly` to minimise DirectQuery latency
- Enable **Aggregations** on `fact_orders[net_amount]` summed by month + region
