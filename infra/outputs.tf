output "resource_group_name" {
  value = azurerm_resource_group.this.name
}

output "function_app_name" {
  value = azurerm_linux_function_app.this.name
}

output "data_storage_account" {
  value = azurerm_storage_account.data.name
}

output "data_blob_endpoint" {
  value = azurerm_storage_account.data.primary_blob_endpoint
}

output "application_insights_name" {
  value = azurerm_application_insights.this.name
}
