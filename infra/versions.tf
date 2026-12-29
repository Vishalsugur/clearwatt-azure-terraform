terraform {
  required_version = ">= 1.6.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = ">= 4.9.0, < 5.0.0"
    }
  }

  # Remote state in Azure Blob Storage. Values come from backend.hcl (see backend.hcl.example)
  # or from -backend-config flags in GitHub Actions. Run `terraform init -backend=false` to skip it.
  backend "azurerm" {}
}

provider "azurerm" {
  features {}

  # If null, the provider reads ARM_SUBSCRIPTION_ID from the environment (used in GitHub Actions).
  subscription_id = var.subscription_id
}
