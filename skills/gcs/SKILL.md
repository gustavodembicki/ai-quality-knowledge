---
name: gcs
description: Estimate Cloud Storage costs before running an operation, listing or scanning a bucket, or shipping a feature that stores data, using a configured price table for storage classes, Class A and B operations, retrieval, early deletion, egress, and soft delete. Use before gcloud storage or gsutil commands that read, write, list, copy, move, or delete objects, and when projecting monthly storage cost.
---

# Cloud Storage with cost visibility

Cloud Storage has no dry run: no command reports what an operation will cost. Compute the estimate with `scripts/gcs_estimate.py`, relative to this skill directory, before running the operation, and show it to the human or record it in the proof.

## Before an operation

1. Identify the bucket's storage class and location: `gcloud storage buckets describe gs://BUCKET --format=json`.
2. Count what the operation touches: objects written or listed (Class A), objects read (Class B), GiB read from Nearline, Coldline, or Archive (retrieval), GiB leaving the region (egress), and GiB deleted before the class minimum duration (early deletion).
3. Estimate, then run:

```bash
python3 scripts/gcs_estimate.py operation --storage-class COLDLINE \
  --class-b 20000 --retrieval-gib 50 --egress-gib 50 --egress-type internet
```

A warning appears when the total exceeds `warn_operation_cost_usd`; confirm with the human before running the operation then.

## Before listing or scanning a bucket

Listing is billed as Class A operations, one per page, so measuring a large bucket by listing it costs money. Get size and object count first from sources that do not list objects: the Cloud Monitoring metrics `storage.googleapis.com/storage/total_bytes` and `storage.googleapis.com/storage/object_count`, or Storage Insights inventory reports. List only when those are unavailable, and estimate the listing first:

```bash
python3 scripts/gcs_estimate.py listing --objects 25000000 --storage-class STANDARD
```

## Monthly projection for a feature

```bash
python3 scripts/gcs_estimate.py monthly --storage-class STANDARD --stored-gib 500 \
  --growth-gib-month 50 --months 12 --class-a-month 200000 --class-b-month 2000000 \
  --egress-gib-month 20 --egress-type inter_region --soft-delete-gib 25
```

State every assumption (volume, growth, access pattern, egress, soft-delete retention) next to the result in the contract and in the pull request's Impact section. The projection is a planning figure, not a guarantee.

## Limits of the estimate

Figures use list prices from `config.json`. They exclude free tiers, committed-use or negotiated discounts, taxes, inter-region replication, Autoclass management fees, and anything the inputs do not describe. Early deletion is prorated on 30-day months. Treat warnings about stale or unverified prices as making the totals indicative only.

## Proof for delivery

Include the estimator output (`--json` when attaching to a report) and the commands actually run in the proof table.

## Configuration

`config.json` (validated by `config.schema.json`) holds `currency`, `prices_as_of`, `prices_verified`, `price_source`, `max_price_age_days`, `listing_page_size`, `warn_operation_cost_usd`, per-class prices in `storage_classes`, and `egress_per_gib` by destination. Rates are per GiB-month, per 1,000 operations, and per GiB. The shipped prices are reference values marked `"prices_verified": false`; replace them with your region's prices and set `prices_verified` to `true`. The estimator warns until you do, and warns again once `prices_as_of` is older than `max_price_age_days`. Credentials come from the environment's `gcloud` authentication; never put secrets in the config.

The estimator is only one layer: keep server-side quotas, budgets, alerts, and IAM in place.
