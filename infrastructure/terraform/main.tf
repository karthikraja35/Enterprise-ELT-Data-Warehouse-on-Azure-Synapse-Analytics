##############################################################
# infrastructure/terraform/main.tf
# Provisions the full Azure resource group for the ELT project
##############################################################

terraform {
  required_version = ">= 1.5"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.90"
    }
  }
  backend "azurerm" {
    resource_group_name  = "rg-tf-state"
    storage_account_name = "satfstate"
    container_name       = "tfstate"
    key                  = "elt-dw/terraform.tfstate"
  }
}

provider "azurerm" {
  features {}
}

locals {
  prefix = "${var.project}-${var.env}"
  tags   = {
    project     = var.project
    environment = var.env
    managed_by  = "terraform"
  }
}

# ── Resource Group ────────────────────────────────────────────────────────────
resource "azurerm_resource_group" "main" {
  name     = "rg-${local.prefix}"
  location = var.location
  tags     = local.tags
}

# ── ADLS Gen2 ─────────────────────────────────────────────────────────────────
resource "azurerm_storage_account" "adls" {
  name                     = "sa${var.project}${var.env}"
  resource_group_name      = azurerm_resource_group.main.name
  location                 = azurerm_resource_group.main.location
  account_tier             = "Standard"
  account_replication_type = "LRS"
  is_hns_enabled           = true          # Hierarchical namespace = ADLS Gen2
  min_tls_version          = "TLS1_2"
  tags                     = local.tags
}

resource "azurerm_storage_data_lake_gen2_filesystem" "bronze" {
  name               = "bronze"
  storage_account_id = azurerm_storage_account.adls.id
}

resource "azurerm_storage_data_lake_gen2_filesystem" "silver" {
  name               = "silver"
  storage_account_id = azurerm_storage_account.adls.id
}

resource "azurerm_storage_data_lake_gen2_filesystem" "gold" {
  name               = "gold"
  storage_account_id = azurerm_storage_account.adls.id
}

resource "azurerm_storage_data_lake_gen2_filesystem" "quarantine" {
  name               = "quarantine"
  storage_account_id = azurerm_storage_account.adls.id
}

# ── Azure SQL DB (Control + Gold dims) ───────────────────────────────────────
resource "azurerm_mssql_server" "ctrl" {
  name                         = "sql-${local.prefix}"
  resource_group_name          = azurerm_resource_group.main.name
  location                     = azurerm_resource_group.main.location
  version                      = "12.0"
  administrator_login          = var.sql_admin_login
  administrator_login_password = var.sql_admin_password
  minimum_tls_version          = "1.2"
  tags                         = local.tags
}

resource "azurerm_mssql_database" "control" {
  name           = "db-control-${var.env}"
  server_id      = azurerm_mssql_server.ctrl.id
  collation      = "SQL_Latin1_General_CP1_CI_AS"
  sku_name       = "S1"
  max_size_gb    = 10
  tags           = local.tags
}

# ── Azure Data Factory ────────────────────────────────────────────────────────
resource "azurerm_data_factory" "adf" {
  name                = "adf-${local.prefix}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.tags

  identity { type = "SystemAssigned" }

  github_configuration {
    account_name    = var.github_org
    branch_name     = "main"
    git_url         = "https://github.com"
    repository_name = var.github_repo
    root_folder     = "/adf"
  }
}

# ── Synapse Workspace ─────────────────────────────────────────────────────────
resource "azurerm_synapse_workspace" "main" {
  name                                 = "synapse-${local.prefix}"
  resource_group_name                  = azurerm_resource_group.main.name
  location                             = azurerm_resource_group.main.location
  storage_data_lake_gen2_filesystem_id = azurerm_storage_data_lake_gen2_filesystem.gold.id
  sql_administrator_login              = var.sql_admin_login
  sql_administrator_login_password     = var.sql_admin_password
  tags                                 = local.tags

  identity { type = "SystemAssigned" }
}

resource "azurerm_synapse_spark_pool" "main" {
  name                 = "sparkpool${var.env}"
  synapse_workspace_id = azurerm_synapse_workspace.main.id
  node_size_family     = "MemoryOptimized"
  node_size            = "Medium"

  auto_scale {
    max_node_count = 10
    min_node_count = 3
  }

  auto_pause { delay_in_minutes = 15 }

  spark_version = "3.4"
  tags          = local.tags
}

# ── Key Vault ─────────────────────────────────────────────────────────────────
resource "azurerm_key_vault" "main" {
  name                = "kv-${local.prefix}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tenant_id           = data.azurerm_client_config.current.tenant_id
  sku_name            = "standard"
  tags                = local.tags
}

data "azurerm_client_config" "current" {}

# Grant ADF Managed Identity access to Key Vault secrets
resource "azurerm_key_vault_access_policy" "adf" {
  key_vault_id = azurerm_key_vault.main.id
  tenant_id    = data.azurerm_client_config.current.tenant_id
  object_id    = azurerm_data_factory.adf.identity[0].principal_id

  secret_permissions = ["Get", "List"]
}

# ── Outputs ───────────────────────────────────────────────────────────────────
output "adls_account_name"     { value = azurerm_storage_account.adls.name }
output "synapse_workspace_name" { value = azurerm_synapse_workspace.main.name }
output "adf_name"              { value = azurerm_data_factory.adf.name }
output "key_vault_uri"         { value = azurerm_key_vault.main.vault_uri }
output "sql_server_fqdn"       { value = azurerm_mssql_server.ctrl.fully_qualified_domain_name }
