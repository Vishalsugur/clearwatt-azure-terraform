# Backlog (copy these into a GitHub Projects board)

Work in two short sprints. One issue = one small pull request. Close issues only when the PR is merged and CI is green.

## Sprint 1 – Working pipeline in the cloud

| # | Issue | Done when |
|---|---|---|
| 1 | Run pipeline locally with fixture | `pytest` green, `python -m clearwatt run --fixture ...` works |
| 2 | Run locally with live data and backfill the last 3 months | `daily_summary.sql` shows real days (data not committed) |
| 3 | Activate Azure for Students and run `bootstrap_azure.sh` | State storage and OIDC app exist |
| 4 | Add GitHub secrets and variables | `plan.yml` runs on a test PR |
| 5 | First `terraform apply` through `deploy.yml` | All resources visible in the portal |
| 6 | First successful timer run in Azure | Files in `clean/` and `runs/` |

## Sprint 2 – Reliability and documentation

| # | Issue | Done when |
|---|---|---|
| 7 | Trigger a test failure (RUNBOOK section 5) and receive the alert email | Email received, screenshot in `docs/` |
| 8 | Run the health SQL on 5+ days of cloud runs | Screenshot of `health_runs.sql` output in README |
| 9 | Ask a classmate to review one PR and apply their feedback | PR with review comments merged |
| 10 | Fill in "Results" and "What I learned" in README | README complete |
| 11 | (Stretch) Load tomorrow's prices after the auction (`day_offset = 1`, 14:00 UTC) | Runs green for 3 days |
| 12 | (Stretch) Freshness alert (no success in 26 h) | Alert rule in Terraform |
