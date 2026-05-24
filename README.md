# 🏗️ Enterprise ELT Data Warehouse on Azure Synapse Analytics

![Azure](https://img.shields.io/badge/Azure-Synapse%20Analytics-0072C6?logo=microsoftazure)
![ADF](https://img.shields.io/badge/Azure-Data%20Factory-0078D4?logo=microsoftazure)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python)
![PowerBI](https://img.shields.io/badge/Power%20BI-Semantic%20Model-F2C811?logo=powerbi)
![License](https://img.shields.io/badge/License-MIT-green)

A **production-grade, scalable ELT pipeline** built on Azure Synapse Analytics using the Medallion Architecture (Bronze → Silver → Gold). Ingests 30+ source tables from heterogeneous sources, transforms raw data using Synapse Spark and T-SQL, and delivers analytics via a Power BI semantic model with Row-Level Security.

---

## 📐 Architecture Overview

```
┌──────────────────────────────────────────────────────────────────────────┐
│                        DATA SOURCES                                      │
│   On-Prem SQL Server │ REST APIs │ Azure Blob Storage                   │
└────────────────────────────┬─────────────────────────────────────────────┘
                             │  Azure Data Factory (ADF)
                             │  Parameterized · Metadata-Driven · Watermark
                             ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                   AZURE DATA LAKE STORAGE Gen2 (ADLS)                   │
│  ┌─────────────┐    ┌──────────────┐    ┌────────────────────────────┐  │
│  │   BRONZE    │───▶│    SILVER    │───▶│           GOLD             │  │
│  │  Raw Ingest │    │  Cleansed &  │    │  Analytics-Ready · Agg.    │  │
│  │  Parquet /  │    │  Conformed   │    │  Views · Partitioned       │  │
│  │  JSON / CSV │    │  Delta Lake  │    │  Synapse SQL Pool          │  │
│  └─────────────┘    └──────────────┘    └────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────────────┘
                             │  Synapse Spark + T-SQL Stored Procs
                             ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                         POWER BI                                         │
│   Semantic Model · DAX Measures · Row-Level Security (RLS)              │
│   Self-Service BI for Business Stakeholders                             │
└──────────────────────────────────────────────────────────────────────────┘
```

---

## ✨ Key Features

| Feature | Detail |
|---|---|
| **Metadata-Driven Pipelines** | Single ADF pipeline drives 30+ tables via a control table |
| **Incremental Loads** | Watermark-based change detection — no full reloads |
| **Medallion Architecture** | Bronze → Silver → Gold with Delta Lake at Silver |
| **Synapse Spark** | PySpark notebooks for heavy transformation & schema evolution |
| **T-SQL Stored Procedures** | Gold layer aggregations, SCD Type 2, dim/fact population |
| **Power BI RLS** | Dynamic row-level security by department/region |
| **CI/CD** | GitHub Actions for ADF ARM template deployment |
| **IaC** | Terraform for all Azure infrastructure provisioning |

---

## 📁 Project Structure

```
enterprise-elt-azure-synapse/
├── adf/                          # Azure Data Factory artefacts
│   ├── pipelines/                # ADF pipeline JSON definitions
│   ├── datasets/                 # Dataset definitions (source + sink)
│   ├── linked_services/          # Linked service templates
│   └── triggers/                 # Schedule & tumbling window triggers
├── synapse/
│   ├── notebooks/                # PySpark transformation notebooks
│   ├── sql/
│   │   ├── stored_procedures/    # T-SQL Gold layer procs
│   │   └── views/                # Synapse SQL views
│   └── spark_pools/              # Spark pool config
├── python/
│   ├── ingestion/                # ADF trigger & API ingestion helpers
│   ├── transformation/           # PySpark reusable modules
│   ├── utils/                    # Watermark, logging, schema registry
│   └── tests/                    # Unit + integration tests
├── powerbi/                      # Power BI dataset schema & RLS docs
├── infrastructure/
│   └── terraform/                # IaC for full Azure resource group
├── config/                       # Environment-specific configs
├── data/
│   └── sample_schemas/           # Source table schemas (for dev/test)
├── docs/                         # Architecture diagrams & runbooks
├── .github/
│   └── workflows/                # CI/CD pipelines
└── README.md
```

---

## 🚀 Quick Start

### Prerequisites

- Azure subscription with Contributor access
- Python 3.10+
- Azure CLI (`az --version`)
- Terraform >= 1.5
- Power BI Desktop (for `.pbix` files)

### 1. Clone the repo

```bash
git clone https://github.com/<your-org>/enterprise-elt-azure-synapse.git
cd enterprise-elt-azure-synapse
```

### 2. Set up Python environment

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Configure environment variables

```bash
cp config/env.example.json config/env.dev.json
# Fill in your Azure credentials, storage account, Synapse workspace details
```

### 4. Provision infrastructure

```bash
cd infrastructure/terraform
terraform init
terraform plan -var-file="dev.tfvars"
terraform apply -var-file="dev.tfvars"
```

### 5. Deploy ADF pipelines

```bash
# Via GitHub Actions (recommended) — push to main triggers deployment
# Or manually:
az datafactory pipeline create \
  --factory-name <adf-name> \
  --resource-group <rg-name> \
  --name "pl_master_ingest" \
  --pipeline @adf/pipelines/pl_master_ingest.json
```

### 6. Run the ELT pipeline

```bash
python python/ingestion/trigger_pipeline.py --env dev --pipeline pl_master_ingest
```

---

## 📊 Pipeline Design

### Metadata-Driven Control Table

All 30+ source tables are registered in an Azure SQL DB control table:

```sql
-- config/control_table_schema.sql
CREATE TABLE dbo.pipeline_control (
    table_id          INT IDENTITY PRIMARY KEY,
    source_system     VARCHAR(50),      -- 'sqlserver' | 'rest_api' | 'blob'
    source_schema     VARCHAR(50),
    source_table      VARCHAR(100),
    sink_container    VARCHAR(50),
    sink_path         VARCHAR(200),
    load_type         VARCHAR(20),      -- 'full' | 'incremental'
    watermark_column  VARCHAR(100),
    last_watermark    DATETIME2,
    is_active         BIT DEFAULT 1,
    created_at        DATETIME2 DEFAULT GETUTCDATE()
);
```

### Watermark-Based Incremental Load

```python
# python/utils/watermark.py
def get_watermark(table_id: int, conn_str: str) -> datetime:
    """Fetch last successful watermark for a given table."""
    ...

def update_watermark(table_id: int, new_wm: datetime, conn_str: str) -> None:
    """Persist new watermark after successful pipeline run."""
    ...
```

---

## 🔒 Security

- **Managed Identity** used for all ADF → ADLS / Synapse connections (no keys stored)
- **Azure Key Vault** for all secrets (connection strings, API keys)
- **Power BI RLS** filters data by `[UserPrincipalName]` mapped to department/region
- **Private Endpoints** on ADLS Gen2 and Synapse workspace
- **RBAC** enforced at storage container level per medallion layer

---

## 📈 Performance

| Metric | Before | After |
|---|---|---|
| Reporting query time | ~8 min | ~3.2 min (**60% reduction**) |
| Daily ingestion time | ~4 hrs | ~55 min |
| Tables covered | 12 | **30+** |
| Manual interventions/week | ~6 | 0 |

---

## 🧪 Testing

```bash
# Unit tests
pytest python/tests/unit/ -v

# Integration tests (requires Azure connection)
pytest python/tests/integration/ -v --env dev
```

---

## 🔄 CI/CD

GitHub Actions workflows in `.github/workflows/`:

| Workflow | Trigger | Action |
|---|---|---|
| `ci.yml` | PR to `main` | Lint, unit tests, ADF validate |
| `deploy-adf.yml` | Push to `main` | Deploy ADF ARM templates |
| `deploy-synapse.yml` | Push to `main` | Publish Synapse notebooks & SQL |

---

## 📚 Documentation

- [`docs/architecture.md`](docs/architecture.md) — detailed architecture decisions
- [`docs/runbook.md`](docs/runbook.md) — operational runbook & troubleshooting
- [`docs/data_dictionary.md`](docs/data_dictionary.md) — Gold layer table catalog
- [`powerbi/rls_design.md`](powerbi/rls_design.md) — RLS role matrix

---

## 🤝 Contributing

1. Fork the repo
2. Create a feature branch: `git checkout -b feature/your-feature`
3. Commit with conventional commits: `feat:`, `fix:`, `docs:`
4. Open a PR against `main`

---

## 📄 License

MIT © 2024
