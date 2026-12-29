# ClearWatt Runbook

What to do when something goes wrong. Keep this short and update it after every incident.
 
## 1. "ClearWatt run failed" alert email

1. Open **Application Insights** → *Failures* (or *Logs* → `requests | where success == false | order by timestamp desc`).
2. Read the exception message, then find the matching case below.
3. Check `runs/date=<today>/` in the data storage account: the failed run's JSON includes an `error` field.

| Error message | Likely cause | Fix |
|---|---|---|
| `IngestError: all sources failed: ...` | Both SMARD and Energy-Charts down, rate limited, or no data yet | The message lists the reason per source. Usually temporary: rerun the function later. Reruns are safe: they overwrite the same day |
| `... smard has no prices for DE-LU on <day>` | The day is not published yet (for example `day_offset = 1` before the noon auction) | Rerun after about 13:00 CET |
| `... answered 4xx` / `... differ in length` | A source changed its URL or answer format | Check `raw/`, fix `ingest.py`, add a test, deploy. Meanwhile the other source keeps the pipeline running |
| `LicenceError: data is not CC BY licensed` | Licence of the zone changed, or a zone without open licence was configured | Do not store the data. Check `bidding_zone` and the licence on energy-charts.info |
| `QualityError: only N of M intervals are valid` | Day not fully published yet (for example `day_offset = 1` before the auction results), or prices missing | Rerun later. If it repeats, look at `sql/rejected_reasons.sql` |
| `QualityError: reject rate ... above the limit` | Many prices missing or outside the clearing limits | Look at `rejected/`. If SDAC changed its harmonised clearing limits, update `price_min` / `price_max` in Terraform |
| `ConfigError: ...` | Missing or wrong app setting | Run **Deploy** again (Terraform sets all settings) |
| `AuthorizationPermissionMismatch` when writing blobs | Role assignment missing or not active yet | Check `azurerm_role_assignment.func_data_writer`. New role assignments can take a few minutes |

## 2. No alert, but no new data either

- Run `sql/health_freshness.sql`. If `hours_since` > 26, the timer did not run.
- Check that the Function App is running (not stopped) and that `CLEARWATT_SCHEDULE` is set.
- Check that the student subscription is still active (credits not used up, renewed yearly).

## 3. One source is down for a long time

- Change the order or remove it: `sources = "energy-charts"` or `"smard"` in Terraform (app setting `CLEARWATT_SOURCES`).

## 4. Missing days

- Load them again with `python -m clearwatt backfill --start ... --end ...` locally, or rerun the function. Loads are idempotent, so nothing is duplicated.

## 5. Test the alert on purpose

1. In the portal, set the app setting `CLEARWATT_PRICE_MAX` to `10` (every price becomes "out of range").
2. Run the function manually → the run fails with `QualityError` → the alert email arrives within about an hour.
3. Set `CLEARWATT_PRICE_MAX` back to `4000` (or run **Deploy** again, which restores it).

## 6. Deployment failed in GitHub Actions

| Step | Common cause | Fix |
|---|---|---|
| `terraform init` | State storage variables wrong | Check `TFSTATE_RESOURCE_GROUP` and `TFSTATE_STORAGE_ACCOUNT` |
| `azure/login` | OIDC subject does not match | The federated credential must match `repo:<user>/<repo>:ref:refs/heads/main` |
| `terraform apply` | Region not allowed for student subscriptions | Change `location` |
| `terraform apply` (budget) | Subscription type does not support budgets | Set `create_budget = false` |
| `functions-action` | Function App name or permissions | Re-run the job after `terraform apply` succeeds |

## 7. Costs

- Budget emails go to `ALERT_EMAIL`. If one arrives, check **Cost Management** for the resource group.
- To stop all costs: `cd infra && terraform destroy`.
