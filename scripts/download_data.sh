#!/usr/bin/env bash
# Copy the data lake to ./data so you can run the SQL files locally with DuckDB.
# Usage: ./scripts/download_data.sh <data-storage-account-name>
set -euo pipefail
ACCOUNT="${1:?give the data storage account name (terraform output data_storage_account)}"
for CONTAINER in clean rejected runs; do
  mkdir -p "data/${CONTAINER}"
  az storage blob download-batch --account-name "$ACCOUNT" --auth-mode key \
    --source "$CONTAINER" --destination "data/${CONTAINER}" --output none
done
echo "Downloaded to ./data. Try: python -m clearwatt query sql/health_runs.sql --data-dir data"
