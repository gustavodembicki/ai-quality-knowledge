#!/usr/bin/env python3
"""Estimate Cloud Storage costs before running an operation, a listing, or a feature.

Cloud Storage has no dry run, so every figure here is computed from the price table in the
config. Estimates are list-price approximations: they exclude free tiers, discounts, taxes,
and charges the inputs do not describe.
"""

import argparse
import datetime
import json
import math
import sys
from pathlib import Path


DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "config.json"
CLASS_FIELDS = (
    "storage_gib_month",
    "class_a_per_1000",
    "class_b_per_1000",
    "retrieval_per_gib",
    "minimum_storage_days",
)
DAYS_PER_MONTH = 30


class ConfigError(ValueError):
    pass


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_config(config):
    problems = []
    for key in ("currency", "prices_as_of", "price_source"):
        if not isinstance(config.get(key), str):
            problems.append(f"{key} must be a string")
    if isinstance(config.get("prices_as_of"), str):
        try:
            datetime.date.fromisoformat(config["prices_as_of"])
        except ValueError:
            problems.append("prices_as_of must be YYYY-MM-DD")
    if not isinstance(config.get("prices_verified"), bool):
        problems.append("prices_verified must be a boolean")
    for key in ("max_price_age_days", "listing_page_size"):
        value = config.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            problems.append(f"{key} must be an integer >= 1")
    if not number(config.get("warn_operation_cost_usd")) or config["warn_operation_cost_usd"] < 0:
        problems.append("warn_operation_cost_usd must be a number >= 0")
    classes = config.get("storage_classes")
    if not isinstance(classes, dict) or not classes:
        problems.append("storage_classes must be a non-empty object")
    else:
        for name, prices in classes.items():
            for field in CLASS_FIELDS:
                value = prices.get(field) if isinstance(prices, dict) else None
                if not number(value) or value < 0:
                    problems.append(f"storage_classes.{name}.{field} must be a number >= 0")
    egress = config.get("egress_per_gib")
    if not isinstance(egress, dict) or not all(number(v) and v >= 0 for v in egress.values()):
        problems.append("egress_per_gib must map names to numbers >= 0")
    if problems:
        raise ConfigError("invalid config: " + "; ".join(problems))
    return config


def load_config(path):
    try:
        config = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ConfigError(f"cannot read config {path}: {error}") from error
    return validate_config(config)


def price_warnings(config, today=None):
    today = today or datetime.date.today()
    warnings = []
    age = (today - datetime.date.fromisoformat(config["prices_as_of"])).days
    if age > config["max_price_age_days"]:
        warnings.append(
            f"prices are {age} days old, older than max_price_age_days; "
            f"refresh them from {config['price_source']}"
        )
    if not config["prices_verified"]:
        warnings.append(
            "prices are reference values not verified for this account or region; "
            "set prices_verified after confirming them"
        )
    return warnings


def class_prices(config, storage_class):
    prices = config["storage_classes"].get(storage_class)
    if prices is None:
        known = ", ".join(sorted(config["storage_classes"]))
        raise ConfigError(f"unknown storage class {storage_class}; configured: {known}")
    return prices


def egress_price(config, egress_type, egress_gib):
    if not egress_gib:
        return 0.0
    price = config["egress_per_gib"].get(egress_type)
    if price is None:
        known = ", ".join(sorted(config["egress_per_gib"]))
        raise ConfigError(f"unknown egress type {egress_type}; configured: {known}")
    return price


def finish(config, items, extra=None):
    total = sum(items.values())
    result = {
        "currency": config["currency"],
        "items": {key: round(value, 6) for key, value in items.items()},
        "total": round(total, 6),
        "warnings": price_warnings(config),
    }
    result.update(extra or {})
    return result


def estimate_operation(
    config,
    *,
    storage_class,
    class_a=0,
    class_b=0,
    retrieval_gib=0.0,
    egress_gib=0.0,
    egress_type="same_region",
    delete_gib=0.0,
    age_days=0,
):
    prices = class_prices(config, storage_class)
    remaining_days = max(0, prices["minimum_storage_days"] - age_days)
    items = {
        "class_a_operations": class_a / 1000 * prices["class_a_per_1000"],
        "class_b_operations": class_b / 1000 * prices["class_b_per_1000"],
        "retrieval": retrieval_gib * prices["retrieval_per_gib"],
        "egress": egress_gib * egress_price(config, egress_type, egress_gib),
        "early_deletion": delete_gib * prices["storage_gib_month"] * remaining_days / DAYS_PER_MONTH,
    }
    result = finish(config, items, {"storage_class": storage_class})
    if result["total"] > config["warn_operation_cost_usd"]:
        result["warnings"].append(
            f"estimated cost {result['total']} exceeds warn_operation_cost_usd "
            f"({config['warn_operation_cost_usd']}); confirm before running"
        )
    return result


def estimate_listing(config, *, objects, storage_class):
    prices = class_prices(config, storage_class)
    pages = math.ceil(objects / config["listing_page_size"]) if objects else 0
    items = {"list_operations": pages / 1000 * prices["class_a_per_1000"]}
    return finish(config, items, {"storage_class": storage_class, "pages": pages})


def estimate_monthly(
    config,
    *,
    storage_class,
    stored_gib,
    growth_gib_month=0.0,
    months=12,
    class_a_month=0,
    class_b_month=0,
    retrieval_gib_month=0.0,
    egress_gib_month=0.0,
    egress_type="same_region",
    soft_delete_gib=0.0,
):
    prices = class_prices(config, storage_class)
    egress_rate = egress_price(config, egress_type, egress_gib_month)
    rows = []
    for month in range(1, months + 1):
        average_gib = stored_gib + growth_gib_month * (month - 0.5)
        row = {
            "storage": average_gib * prices["storage_gib_month"],
            "soft_delete_storage": soft_delete_gib * prices["storage_gib_month"],
            "class_a_operations": class_a_month / 1000 * prices["class_a_per_1000"],
            "class_b_operations": class_b_month / 1000 * prices["class_b_per_1000"],
            "retrieval": retrieval_gib_month * prices["retrieval_per_gib"],
            "egress": egress_gib_month * egress_rate,
        }
        rows.append({"month": month, **{k: round(v, 6) for k, v in row.items()},
                     "total": round(sum(row.values()), 6)})
    total = sum(row["total"] for row in rows)
    return {
        "currency": config["currency"],
        "storage_class": storage_class,
        "assumptions": {
            "stored_gib": stored_gib,
            "growth_gib_month": growth_gib_month,
            "class_a_month": class_a_month,
            "class_b_month": class_b_month,
            "retrieval_gib_month": retrieval_gib_month,
            "egress_gib_month": egress_gib_month,
            "egress_type": egress_type,
            "soft_delete_gib": soft_delete_gib,
        },
        "months": rows,
        "total": round(total, 6),
        "average_month": round(total / months, 6) if months else 0.0,
        "warnings": price_warnings(config),
    }


def render_text(result):
    lines = []
    if "months" in result:
        lines.append(f"Monthly projection ({result['currency']}, {result['storage_class']}):")
        for row in result["months"]:
            lines.append(f"  month {row['month']:>2}: {row['total']:.4f}")
        lines.append(f"  total: {result['total']:.4f}  average/month: {result['average_month']:.4f}")
    else:
        lines.append(f"Estimate ({result['currency']}, {result['storage_class']}):")
        if "pages" in result:
            lines.append(f"  list pages: {result['pages']}")
        for key, value in result["items"].items():
            lines.append(f"  {key}: {value:.6f}")
        lines.append(f"  total: {result['total']:.6f}")
    lines.extend(f"warning: {warning}" for warning in result["warnings"])
    return "\n".join(lines)


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    commands = parser.add_subparsers(dest="command", required=True)

    operation = commands.add_parser("operation", help="Estimate one operation or batch.")
    operation.add_argument("--storage-class", default="STANDARD")
    operation.add_argument("--class-a", type=int, default=0, help="Class A operations (writes, lists).")
    operation.add_argument("--class-b", type=int, default=0, help="Class B operations (reads, gets).")
    operation.add_argument("--retrieval-gib", type=float, default=0.0)
    operation.add_argument("--egress-gib", type=float, default=0.0)
    operation.add_argument("--egress-type", default="same_region")
    operation.add_argument("--delete-gib", type=float, default=0.0)
    operation.add_argument("--age-days", type=int, default=0, help="Age of the deleted data.")

    listing = commands.add_parser("listing", help="Estimate the cost of listing objects.")
    listing.add_argument("--objects", type=int, required=True)
    listing.add_argument("--storage-class", default="STANDARD")

    monthly = commands.add_parser("monthly", help="Project the monthly cost of a feature.")
    monthly.add_argument("--storage-class", default="STANDARD")
    monthly.add_argument("--stored-gib", type=float, required=True)
    monthly.add_argument("--growth-gib-month", type=float, default=0.0)
    monthly.add_argument("--months", type=int, default=12)
    monthly.add_argument("--class-a-month", type=int, default=0)
    monthly.add_argument("--class-b-month", type=int, default=0)
    monthly.add_argument("--retrieval-gib-month", type=float, default=0.0)
    monthly.add_argument("--egress-gib-month", type=float, default=0.0)
    monthly.add_argument("--egress-type", default="same_region")
    monthly.add_argument("--soft-delete-gib", type=float, default=0.0)
    return parser.parse_args(argv)


def main(argv=None):
    arguments = parse_arguments(argv)
    try:
        config = load_config(arguments.config)
        if arguments.command == "operation":
            result = estimate_operation(
                config,
                storage_class=arguments.storage_class,
                class_a=arguments.class_a,
                class_b=arguments.class_b,
                retrieval_gib=arguments.retrieval_gib,
                egress_gib=arguments.egress_gib,
                egress_type=arguments.egress_type,
                delete_gib=arguments.delete_gib,
                age_days=arguments.age_days,
            )
        elif arguments.command == "listing":
            result = estimate_listing(
                config, objects=arguments.objects, storage_class=arguments.storage_class
            )
        else:
            result = estimate_monthly(
                config,
                storage_class=arguments.storage_class,
                stored_gib=arguments.stored_gib,
                growth_gib_month=arguments.growth_gib_month,
                months=arguments.months,
                class_a_month=arguments.class_a_month,
                class_b_month=arguments.class_b_month,
                retrieval_gib_month=arguments.retrieval_gib_month,
                egress_gib_month=arguments.egress_gib_month,
                egress_type=arguments.egress_type,
                soft_delete_gib=arguments.soft_delete_gib,
            )
    except ConfigError as error:
        print(f"gcs_estimate error: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2) if arguments.json else render_text(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
