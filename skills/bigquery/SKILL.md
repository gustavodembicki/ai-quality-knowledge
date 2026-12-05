---
name: bigquery
description: Run BigQuery queries and estimate their cost through a guard that dry-runs first, blocks queries above a configured byte threshold, enforces maximum_bytes_billed, flags full scans of partitioned or clustered tables, and refuses unauthorized DML or DDL. Use for any bq query, BigQuery DML or DDL, or a BigQuery cost estimate.
---

# BigQuery with a cost guard

> **Windows: not supported yet.** The guard is verified on Linux and macOS only.
>
> TODO(windows): adapt this skill for Windows. On Windows the `bq` CLI is `bq.cmd`, run through `cmd.exe`, which may misread SQL characters such as `<`, `>`, `&`, or `|` (suspected, not yet reproduced). The tests in `tests/test_bq_guard.py` are skipped on Windows because their fake `bq` is a POSIX script; give them a Windows-runnable fake and remove the skip.

## Rule

Never call `bq query` directly. Run every query through `scripts/bq_guard.py`, relative to this skill directory:

```bash
python3 scripts/bq_guard.py --project PROJECT --location LOCATION --sql "SELECT ..."
python3 scripts/bq_guard.py --estimate-only --sql-file query.sql
```

The guard dry-runs the query, prints a `bq_guard report:` line with the estimated bytes (and the cost under on-demand pricing), and executes only when the estimate is within `max_bytes_per_query`. It always passes `--maximum_bytes_billed`, so BigQuery itself refuses a query that would bill more, even if the estimate was wrong.

## Before writing the query

- Read the schema and table options of every table involved: `bq show --format=json PROJECT:DATASET.TABLE` (metadata reads are free). Note the partitioning column, clustering columns, and `requirePartitionFilter`.
- For joins, take relationships from `INFORMATION_SCHEMA.TABLE_CONSTRAINTS` and `INFORMATION_SCHEMA.KEY_COLUMN_USAGE` (constraints are declared but not enforced), or from the document named in `relationships_reference`. If neither defines the relationship, ask instead of guessing join keys.
- Filter on the partitioning column and, where possible, on clustering columns; select only the columns needed.

## Reading the result

| Exit | Meaning | Action |
|---|---|---|
| 0 | Within threshold; executed, or estimated with `--estimate-only` | Continue |
| 3 | Estimate exceeds `max_bytes_per_query` | Narrow the query, or return to the human to approve a higher threshold |
| 4 | DML, DDL, or scripting without `--allow-mutation` | Use `--allow-mutation` only when the approved contract authorizes that change |
| 2 / 5 | Config or `bq` failure | Fix the cause; never bypass the guard |

Warnings are not failures, but report them: a full-scan warning names the partition or clustering columns to filter on; a 0-byte estimate is not reliable (row-level security, cached or metadata-only queries); stale or unverified prices make the currency figure indicative only.

The estimate is an upper bound: it does not reflect clustering pruning, the monthly free tier, or capacity reservations.

## Cost projection for a feature

For a query that a feature will run repeatedly, add `--estimate-only --monthly-runs N` and put the resulting monthly cost and its assumptions in the contract and in the pull request's Impact section.

## Proof for delivery

Include the `bq_guard report:` line and any warnings in the proof table: estimated bytes, cap, and cost or `capacity`.

## Configuration

`config.json` (validated by `config.schema.json`) holds `pricing_model` (`on_demand` or `capacity`), `price_per_tib_usd`, `prices_as_of`, `prices_verified`, `price_source`, `max_price_age_days`, `max_bytes_per_query`, `full_scan_warning_ratio`, `job_labels` (applied to every job for cost attribution), and `relationships_reference`. Check it with `python3 scripts/bq_guard.py --check-config`. Credentials come from the environment's `gcloud` or `bq` authentication; never put secrets in the config.

The shipped prices are reference values marked `"prices_verified": false`. The guard warns until you replace them with your region's prices and set `prices_verified` to `true`, and warns again once `prices_as_of` is older than `max_price_age_days`.

The guard complements, and does not replace, server-side controls: custom query quotas per user and project, billing budgets and alerts, and IAM.
