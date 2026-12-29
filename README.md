# ClearWatt – Day-Ahead Power Price Pipeline on Azure

A daily pipeline that loads German day-ahead electricity prices, checks their quality and stores them in Azure so they can be analysed with SQL. **All cloud infrastructure is defined in Terraform and deployed with GitHub Actions.**

The name comes from the **clearing price**: the price that the day-ahead auction sets for every quarter hour of the next day.

> **Status:** code complete, 30 tests passing, tested locally with 90 days of real prices. Azure deployment in progress.

## Why

Every day the European day-ahead auction sets one electricity price per quarter hour for the next day. ClearWatt answers simple questions about these prices reliably every day, such as:

- What were the base, peak and off-peak prices this month?
- How many hours had negative prices, and when is the cheapest 3-hour window of the day?
- Did today's run succeed, and was the day complete?

The focus is on **platform basics**: infrastructure as code, automated deployment, data quality, monitoring and a clear runbook.

## Architecture

```mermaid
flowchart LR
    API[SMARD.de<br/>day-ahead prices] -->|daily timer| FN[Azure Function<br/>Python]
    API2[Energy-Charts API<br/>fallback] -.->|if SMARD fails| FN
    FN --> RAW[(raw<br/>JSON)]
    FN -->|quality checks| CLEAN[(clean<br/>Parquet)]
    FN --> REJ[(rejected<br/>Parquet)]
    FN --> RUNS[(runs<br/>run log)]
    CLEAN & REJ & RUNS --> SQL[DuckDB SQL<br/>analysis + health]
    FN --> AI[Application Insights] --> ALERT[Email alert<br/>on failure]
    subgraph Terraform
      FN
      RAW
      CLEAN
      REJ
      RUNS
      AI
      ALERT
    end
    GH[GitHub Actions<br/>test, plan, apply, deploy] --> Terraform
```

| Layer | What it does |
|---|---|
| **Ingest** (`clearwatt/ingest.py`) | Two sources, no API key needed: **SMARD.de** (Bundesnetzagentur, the original publisher) and the **Energy-Charts API** (Fraunhofer ISE) as fallback. Retries network errors, server errors and rate limits (429, honouring `Retry-After`) with backoff. A source that cannot be reached is skipped for 30 minutes (circuit breaker), and the source used is recorded in every row and run log |
| **Transform** (`clearwatt/transform.py`) | One row per market time unit (15 minutes since October 2025, hourly before). UTC and local time, delivery day defined in local time |
| **Quality** (`clearwatt/quality.py`) | Licence check (only CC BY data is stored), schema, missing prices, price within the SDAC clearing limits, duplicates, and **completeness** of the day (92, 96 or 100 quarter hours, depending on daylight saving time). Bad rows go to `rejected` with a reason. The run **fails on purpose** if the day is incomplete or too many rows are bad, so the alert fires |
| **Storage** (`clearwatt/storage.py`) | Azure Blob Storage, partitioned by delivery day (`date=YYYY-MM-DD/DE-LU.parquet`). Reruns overwrite the same file, so loads are **idempotent**. The Function writes with its **managed identity**, so there are no keys in the code |
| **Run log** (`clearwatt/pipeline.py`) | Every run, also failed ones, writes a summary (status, duration, rows, reject rate, completeness, daily min/avg/max) to `runs/` |
| **SQL** (`sql/`) | Daily summary, monthly base/peak/off-peak, hourly profile, negative prices, cheapest 3-hour window, rejected reasons and a **health dashboard** (runs, duration, reject %, completeness, freshness) |

## Terraform: what it creates

| Resource | Purpose |
|---|---|
| Resource group | Holds everything |
| Storage account + 4 containers | Data lake: `raw`, `clean`, `rejected`, `runs` |
| Storage account (functions) | Internal storage for the Functions runtime |
| Linux Function App on Consumption plan (Y1) | Runs the Python job on a timer |
| Role assignment | Gives the Function's managed identity write access to the data lake |
| Log Analytics + Application Insights | Logs of every run (daily log cap 0.1 GB) |
| Action group + metric alert | Email when a run fails |
| Resource-group budget | Email if costs ever appear (optional) |

`terraform apply` builds it, and `terraform destroy` removes it.

## CI/CD (GitHub Actions)

| Workflow | When | What |
|---|---|---|
| `ci.yml` | Every push and pull request | `ruff`, `pytest`, `terraform fmt -check`, `terraform validate` |
| `plan.yml` | Pull requests that change `infra/` | `terraform plan`, with the plan shown in the job summary |
| `deploy.yml` | Merge to `main` | Tests → `terraform apply` → deploy the Function code |

GitHub logs in to Azure with **OIDC** (federated credentials), so no Azure password or key is stored in GitHub.

## Run it locally (no Azure needed)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q

# End to end with synthetic sample data:
python -m clearwatt run --data-dir data --fixture tests/fixtures/price_sample.json

# Real data, no key needed:
python -m clearwatt run --data-dir data                                  # today
python -m clearwatt backfill --start 2026-10-01 --end 2026-12-28 --data-dir data

python -m clearwatt query sql/daily_summary.sql --data-dir data
python -m clearwatt query sql/base_peak.sql --data-dir data
python -m clearwatt query sql/health_runs.sql --data-dir data
```

## Deploy to Azure (free with Azure for Students)

1. **Account:** activate [Azure for Students](https://azure.microsoft.com/free/students/) with your university email (no credit card).
2. **Tools:** install the Azure CLI and Terraform, then run `az login`.
3. **One-time bootstrap:** creates the Terraform state storage and the OIDC login for GitHub.
   ```bash
   ./scripts/bootstrap_azure.sh <github-user>/clearwatt <suffix>
   ```
4. **GitHub settings:** add the secrets and variables that the script prints.
5. **Push to `main`:** `deploy.yml` creates the infrastructure and deploys the Function. The job runs daily at 06:00 UTC and loads that day's prices.
6. **Analyse:** `./scripts/download_data.sh <data-storage-account>`, then run the SQL files.

**Optional, run Terraform from your laptop:**
```bash
cd infra
cp backend.hcl.example backend.hcl            # fill in the state storage account
cp terraform.tfvars.example terraform.tfvars  # fill in your values
terraform init -backend-config=backend.hcl
terraform plan
terraform apply
```

## Keeping it free

- Consumption plan, one run per day, LRS storage and a 0.1 GB/day log cap.
- Azure for Students credits are used first. If they run out, Azure switches the subscription off; it does not charge you.
- Budget alert by email. Run `terraform destroy` when you don't need it.
- If your subscription type does not support budgets, set `create_budget = false`.

## Data licence

Day-ahead prices for DE-LU: **Bundesnetzagentur | SMARD.de**, licence **CC BY 4.0** (smard.de/en/datennutzung), read from SMARD.de or from the **Energy-Charts API (Fraunhofer ISE, energy-charts.info)**, which republishes the same data. The pipeline checks the licence of every answer and refuses to store data that is not CC BY, because Energy-Charts marks some other bidding zones as private use only. `data/` is git-ignored, and `tests/fixtures/price_sample.json` contains **synthetic** values only.

## Results

**Local backfill, 1 October to 29 December 2026 (DE-LU):**

| Metric | Value |
|---|---|
| Days loaded | 90 of 90 |
| Rows | 8,644 quarter-hour prices (96 per day, 100 on 25 October when the clocks changed) |
| Reject rate / completeness | 0% / 100% |
| Check against published figures | November average of 237.20 €/MWh matches the published monthly average (23.72 ct/kWh) |
| Base price per month | October 169.27, November 237.20, December 194.52 €/MWh |
| Peak premium (peak minus base) | Grew from 22.03 €/MWh in October to 51.18 €/MWh in December |
| Negative prices | Only in October: 7 quarter hours (1.75 hours) on 2 days |
| Tests | 30 (pytest) |

**Azure (fill in after a few days of cloud runs):**

| Metric | Value |
|---|---|
| Days running in Azure | _…_ |
| Average run time | _…_ |
| Failed runs / alerts received | _…_ |

## Possible next steps

- Switch to tomorrow's prices (`day_offset = 1`, timer at 14:00 UTC, after the noon auction)
- More data (gas prices or wind and solar forecasts, also on SMARD) to explain price changes
- Run the same layers on Databricks (Delta tables) for comparison
- Freshness alert ("no successful run for 26 hours")

## What I learned

_Write 3–5 honest sentences here after building it, for example what surprised you about Terraform state, OIDC, Azure Functions or daylight saving time._
