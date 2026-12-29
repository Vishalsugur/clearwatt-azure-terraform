locals {
  name            = "clearwatt"
  data_containers = toset(["raw", "clean", "rejected", "runs"])
}

resource "azurerm_resource_group" "this" {
  name     = "rg-${local.name}-${var.name_suffix}"
  location = var.location
  tags     = var.tags
}

# ---------------------------------------------------------------------------
# Data lake: one storage account with a container per pipeline stage
# ---------------------------------------------------------------------------
resource "azurerm_storage_account" "data" {
  # Storage account names allow 24 characters, so the prefix is shorter than the project name.
  name                            = "stwattdata${var.name_suffix}"
  resource_group_name             = azurerm_resource_group.this.name
  location                        = azurerm_resource_group.this.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
  tags                            = var.tags
}

resource "azurerm_storage_container" "data" {
  for_each              = local.data_containers
  name                  = each.key
  storage_account_id    = azurerm_storage_account.data.id
  container_access_type = "private"
}

# ---------------------------------------------------------------------------
# Monitoring: Log Analytics + Application Insights (logs of every run)
# ---------------------------------------------------------------------------
resource "azurerm_log_analytics_workspace" "this" {
  name                = "log-${local.name}-${var.name_suffix}"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  sku                 = "PerGB2018"
  retention_in_days   = 30
  daily_quota_gb      = 0.1 # hard cap so logging can never become expensive
  tags                = var.tags
}

resource "azurerm_application_insights" "this" {
  name                = "appi-${local.name}-${var.name_suffix}"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  workspace_id        = azurerm_log_analytics_workspace.this.id
  application_type    = "web"
  tags                = var.tags
}

# ---------------------------------------------------------------------------
# Compute: Python Azure Function on the Consumption plan (pay per execution)
# ---------------------------------------------------------------------------
resource "azurerm_storage_account" "func" {
  # Internal storage the Functions runtime needs (separate from the data lake).
  name                            = "stwattfunc${var.name_suffix}"
  resource_group_name             = azurerm_resource_group.this.name
  location                        = azurerm_resource_group.this.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
  tags                            = var.tags
}

resource "azurerm_service_plan" "this" {
  name                = "asp-${local.name}-${var.name_suffix}"
  resource_group_name = azurerm_resource_group.this.name
  location            = azurerm_resource_group.this.location
  os_type             = "Linux"
  sku_name            = "Y1" # Consumption plan
  tags                = var.tags
}

resource "azurerm_linux_function_app" "this" {
  name                       = "func-${local.name}-${var.name_suffix}"
  resource_group_name        = azurerm_resource_group.this.name
  location                   = azurerm_resource_group.this.location
  service_plan_id            = azurerm_service_plan.this.id
  storage_account_name       = azurerm_storage_account.func.name
  storage_account_access_key = azurerm_storage_account.func.primary_access_key
  https_only                 = true
  tags                       = var.tags

  identity {
    type = "SystemAssigned"
  }

  site_config {
    application_insights_connection_string = azurerm_application_insights.this.connection_string

    application_stack {
      python_version = var.python_version
    }
  }

  app_settings = {
    CLEARWATT_SCHEDULE     = var.schedule
    CLEARWATT_BIDDING_ZONE = var.bidding_zone
    CLEARWATT_DAY_OFFSET   = tostring(var.day_offset)
    CLEARWATT_PRICE_MIN    = tostring(var.price_min)
    CLEARWATT_PRICE_MAX    = tostring(var.price_max)
    CLEARWATT_SOURCES      = var.sources
    DATA_ACCOUNT_URL       = azurerm_storage_account.data.primary_blob_endpoint
  }

  lifecycle {
    # The code package is deployed by GitHub Actions, not by Terraform.
    ignore_changes = [app_settings["WEBSITE_RUN_FROM_PACKAGE"]]
  }
}

# The Function writes to the data lake with its managed identity (no keys in code).
resource "azurerm_role_assignment" "func_data_writer" {
  scope                = azurerm_storage_account.data.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_linux_function_app.this.identity[0].principal_id
}

# ---------------------------------------------------------------------------
# Alerting: email when a run fails
# ---------------------------------------------------------------------------
resource "azurerm_monitor_action_group" "email" {
  name                = "ag-${local.name}-${var.name_suffix}"
  resource_group_name = azurerm_resource_group.this.name
  short_name          = "clearwatt"
  tags                = var.tags

  email_receiver {
    name                    = "owner"
    email_address           = var.alert_email
    use_common_alert_schema = true
  }
}

resource "azurerm_monitor_metric_alert" "run_failed" {
  name                = "alert-${local.name}-run-failed"
  resource_group_name = azurerm_resource_group.this.name
  scopes              = [azurerm_application_insights.this.id]
  description         = "A ClearWatt pipeline run failed. See RUNBOOK.md."
  severity            = 2
  frequency           = "PT1H"
  window_size         = "PT1H"
  tags                = var.tags

  criteria {
    metric_namespace = "microsoft.insights/components"
    metric_name      = "requests/failed"
    aggregation      = "Count"
    operator         = "GreaterThan"
    threshold        = 0
  }

  action {
    action_group_id = azurerm_monitor_action_group.email.id
  }
}

# ---------------------------------------------------------------------------
# Cost guardrail: budget warning by email
# ---------------------------------------------------------------------------
resource "azurerm_consumption_budget_resource_group" "this" {
  count             = var.create_budget ? 1 : 0
  name              = "budget-${local.name}"
  resource_group_id = azurerm_resource_group.this.id
  amount            = var.monthly_budget
  time_grain        = "Monthly"

  time_period {
    start_date = var.budget_start_date
  }

  notification {
    enabled        = true
    threshold      = 50
    operator       = "GreaterThan"
    contact_emails = [var.alert_email]
  }
}
