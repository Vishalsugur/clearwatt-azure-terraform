#!/usr/bin/env bash
# One-time setup, run on your laptop after `az login`:
#   1. a storage account for Terraform state
#   2. an app registration that GitHub Actions uses to log in to Azure without a password (OIDC)
#
# Usage: ./scripts/bootstrap_azure.sh <github-user>/<repo> <name-suffix> [location]
# Example: ./scripts/bootstrap_azure.sh Vishalsugur/clearwatt vs01 westeurope
set -euo pipefail

REPO="${1:?give <github-user>/<repo>}"
SUFFIX="${2:?give a short suffix, e.g. vs01}"
LOCATION="${3:-westeurope}"

SUB_ID="$(az account show --query id -o tsv)"
TENANT_ID="$(az account show --query tenantId -o tsv)"
STATE_RG="rg-clearwatt-tfstate"
STATE_SA="sttfstate${SUFFIX}"

echo "==> Register the Azure services this project uses (new subscriptions start without them)"
for NS in Microsoft.Storage Microsoft.Web Microsoft.Insights Microsoft.OperationalInsights Microsoft.AlertsManagement Microsoft.Consumption; do
  az provider register --namespace "$NS" --output none
done
az provider register --namespace Microsoft.Storage --wait --output none

echo "==> Terraform state storage: ${STATE_SA}"
az group create --name "$STATE_RG" --location "$LOCATION" --output none
az storage account create --name "$STATE_SA" --resource-group "$STATE_RG" --location "$LOCATION" \
  --sku Standard_LRS --min-tls-version TLS1_2 --allow-blob-public-access false --output none
az storage container create --name tfstate --account-name "$STATE_SA" --auth-mode key --output none

echo "==> App registration for GitHub Actions (OIDC, no stored password)"
APP_ID="$(az ad app create --display-name "github-clearwatt-${SUFFIX}" --query appId -o tsv)"
az ad sp create --id "$APP_ID" --output none || true
SP_OBJECT_ID="$(az ad sp show --id "$APP_ID" --query id -o tsv)"

# Contributor creates resources; User Access Administrator lets Terraform grant the
# Function access to the data lake (azurerm_role_assignment).
for ROLE in "Contributor" "User Access Administrator"; do
  az role assignment create --assignee-object-id "$SP_OBJECT_ID" --assignee-principal-type ServicePrincipal \
    --role "$ROLE" --scope "/subscriptions/${SUB_ID}" --output none
done

create_federated_credential () {
  az ad app federated-credential create --id "$APP_ID" --parameters "{
    \"name\": \"$1\",
    \"issuer\": \"https://token.actions.githubusercontent.com\",
    \"subject\": \"$2\",
    \"audiences\": [\"api://AzureADTokenExchange\"]
  }" --output none
}
create_federated_credential "github-main" "repo:${REPO}:ref:refs/heads/main"
create_federated_credential "github-pull-request" "repo:${REPO}:pull_request"

cat <<SUMMARY

Done. Add these in GitHub -> Settings -> Secrets and variables -> Actions:

  Secrets
    AZURE_CLIENT_ID        ${APP_ID}
    AZURE_TENANT_ID        ${TENANT_ID}
    AZURE_SUBSCRIPTION_ID  ${SUB_ID}
    ALERT_EMAIL            <your email>

  Variables
    NAME_SUFFIX              ${SUFFIX}
    TFSTATE_RESOURCE_GROUP   ${STATE_RG}
    TFSTATE_STORAGE_ACCOUNT  ${STATE_SA}
    AZURE_LOCATION           ${LOCATION}

For local Terraform runs, create infra/backend.hcl from infra/backend.hcl.example with:
    storage_account_name = "${STATE_SA}"
SUMMARY
