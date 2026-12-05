#!/usr/bin/env python3
"""Run a BigQuery query behind a cost guard.

Flow: validate the config, refuse unauthorized mutations, dry-run the query, inspect the
referenced tables for partitioning and clustering, compare the estimate with the configured
threshold, and only then execute with --maximum_bytes_billed so BigQuery itself enforces the cap.

Exit codes: 0 success, 2 usage or config error, 3 over the byte threshold,
4 mutation without --allow-mutation, 5 bq failure.
"""

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "config.json"
TIB = 1024**4
GIB = 1024**3
PRICING_MODELS = ("on_demand", "capacity")
MUTATING_KEYWORDS = {
    "ALTER", "BEGIN", "CALL", "CREATE", "DECLARE", "DELETE", "DROP", "EXECUTE", "EXPORT",
    "GRANT", "INSERT", "LOAD", "MERGE", "REVOKE", "SET", "TRUNCATE", "UPDATE",
}
EXIT_CONFIG, EXIT_THRESHOLD, EXIT_MUTATION, EXIT_BQ = 2, 3, 4, 5


class GuardError(Exception):
    def __init__(self, message, exit_code):
        super().__init__(message)
        self.exit_code = exit_code


def say(kind, message):
    print(f"bq_guard {kind}: {message}", file=sys.stderr)


def load_config(path):
    try:
        config = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise GuardError(f"cannot read config {path}: {error}", EXIT_CONFIG) from error
    problems = []

    def require(key, kinds, check=None, message=""):
        kinds = kinds if isinstance(kinds, tuple) else (kinds,)
        value = config.get(key)
        if not isinstance(value, kinds) or (isinstance(value, bool) and bool not in kinds):
            problems.append(f"{key} has an invalid type")
        elif check is not None and not check(value):
            problems.append(f"{key} {message}")

    require("pricing_model", str, lambda v: v in PRICING_MODELS, f"must be one of {PRICING_MODELS}")
    require("price_per_tib_usd", (int, float), lambda v: v >= 0, "must be >= 0")
    require("prices_as_of", str, valid_date, "must be YYYY-MM-DD")
    require("prices_verified", (bool,))
    require("price_source", str)
    require("max_price_age_days", int, lambda v: v >= 1, "must be >= 1")
    require("max_bytes_per_query", int, lambda v: v >= 10 * 1024**2, "must be >= 10 MiB")
    require("full_scan_warning_ratio", (int, float), lambda v: 0 < v <= 1, "must be in (0, 1]")
    require("job_labels", dict, lambda v: all(isinstance(x, str) for x in [*v, *v.values()]),
            "must map strings to strings")
    if config.get("relationships_reference") is not None:
        require("relationships_reference", str)
    if problems:
        raise GuardError("invalid config: " + "; ".join(problems), EXIT_CONFIG)
    return config


def valid_date(value):
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return False
    return True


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


def code_only(sql):
    """Replace string literals and comments with neutral text, keeping statement separators.

    Handles '...', "...", `...`, triple-quoted strings, raw strings (r'...'), backslash
    escapes, -- and # line comments, and /* */ block comments.
    """
    output = []
    index = 0
    length = len(sql)
    while index < length:
        character = sql[index]
        if sql.startswith("--", index) or character == "#":
            end = sql.find("\n", index)
            index = length if end == -1 else end
            output.append(" ")
        elif sql.startswith("/*", index):
            end = sql.find("*/", index + 2)
            index = length if end == -1 else end + 2
            output.append(" ")
        elif character in "'\"`":
            raw = character != "`" and re.search(r"(?<![A-Za-z0-9_])[rR][bB]?$|(?<![A-Za-z0-9_])[bB][rR]$",
                                                 sql[max(0, index - 2):index]) is not None
            quote = sql[index:index + 3] if sql.startswith(character * 3, index) else character
            index += len(quote)
            while index < length:
                if sql[index] == "\\" and not raw:
                    index += 2
                elif sql.startswith(quote, index):
                    index += len(quote)
                    break
                else:
                    index += 1
            output.append("''")
        else:
            output.append(character)
            index += 1
    return "".join(output)


def mutating_statements(sql):
    found = []
    for statement in code_only(sql).split(";"):
        words = statement.split()
        if words and words[0].upper() in MUTATING_KEYWORDS:
            found.append(words[0].upper())
    return found


def bq_command(binary, environment=None):
    """Return the argument prefix that runs bq without a command interpreter in between.

    On Windows the Cloud SDK's bq is bin\\bq.cmd. Running a batch file goes through cmd.exe,
    which reinterprets characters such as <, >, &, |, ^, % and " inside SQL arguments, so
    run the SDK's own Python entry point (bin\\bootstrapping\\bq.py) directly instead, the
    way bq.cmd itself does. Any other batch file is refused rather than run through cmd.exe.
    """
    path = Path(binary)
    if path.suffix.lower() not in (".cmd", ".bat"):
        return [str(path)], {}
    entry_point = path.parent / "bootstrapping" / "bq.py"
    if not entry_point.is_file():
        raise GuardError(
            f"bq resolves to the batch file {path}, and cmd.exe would alter SQL arguments; "
            f"expected the Cloud SDK entry point {entry_point}",
            EXIT_BQ,
        )
    environment = os.environ if environment is None else environment
    python = environment.get("CLOUDSDK_BQ_PYTHON") or environment.get("CLOUDSDK_PYTHON")
    if python:
        resolved = shutil.which(python)
        if resolved is None:
            raise GuardError(f"Python interpreter {python} for bq not found", EXIT_BQ)
        python = resolved
    else:
        bundled = path.parent.parent / "platform" / "bundledpython" / "python.exe"
        python = str(bundled) if bundled.is_file() else sys.executable
    python_arguments = environment.get("CLOUDSDK_PYTHON_ARGS", "").split()
    if environment.get("CLOUDSDK_PYTHON_SITEPACKAGES"):
        python_arguments = [argument for argument in python_arguments if argument != "-S"]
    elif "-S" not in python_arguments:
        python_arguments.append("-S")
    encoding = environment.get("CLOUDSDK_ENCODING") or environment.get("PYTHONIOENCODING") or "UTF-8"
    child_environment = {"CLOUDSDK_ENCODING": encoding, "PYTHONIOENCODING": encoding}
    return [python, *python_arguments, str(entry_point)], child_environment


class BigQuery:
    def __init__(self, project=None, location=None):
        binary = shutil.which("bq")
        if binary is None:
            raise GuardError("bq CLI not found on PATH", EXIT_BQ)
        self.command, extra_environment = bq_command(binary)
        self.environment = {**os.environ, **extra_environment} if extra_environment else None
        encoding = extra_environment.get("PYTHONIOENCODING")
        self.encoding = encoding.split(":")[0] or "utf-8" if encoding else None
        self.global_flags = ["--format=json"]
        if project:
            self.global_flags.append(f"--project_id={project}")
        if location:
            self.global_flags.append(f"--location={location}")

    def run(self, *arguments, capture=True):
        return subprocess.run(
            [*self.command, *self.global_flags, *arguments],
            capture_output=capture,
            text=True,
            encoding=self.encoding,
            errors="replace" if self.encoding else None,
            env=self.environment,
            check=False,
        )

    def dry_run(self, sql):
        result = self.run("query", "--use_legacy_sql=false", "--dry_run", sql)
        if result.returncode != 0:
            detail = (result.stderr.strip() or result.stdout.strip())[:500]
            raise GuardError(f"dry run failed: {detail}", EXIT_BQ)
        try:
            job = json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise GuardError(f"unexpected dry-run output: {result.stdout[:200]}", EXIT_BQ) from error
        statistics = job.get("statistics", {})
        query = statistics.get("query", {})
        total = statistics.get("totalBytesProcessed", query.get("totalBytesProcessed", "0"))
        return int(total), query.get("referencedTables")

    def table(self, reference):
        result = self.run("show", reference)
        if result.returncode != 0:
            return None
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError:
            return None


def scan_warnings(bigquery, referenced, estimated_bytes, ratio):
    if referenced is None:
        return ["referenced tables unavailable; partition check skipped"]
    tables = {}
    for item in referenced:
        reference = f"{item.get('projectId')}:{item.get('datasetId')}.{item.get('tableId')}"
        metadata = bigquery.table(reference)
        if metadata is None:
            return [f"metadata unavailable for {reference}; partition check skipped"]
        tables[reference] = metadata
    total_bytes = sum(int(metadata.get("numBytes", 0)) for metadata in tables.values())
    if total_bytes == 0 or estimated_bytes < ratio * total_bytes:
        return []
    warnings = []
    for reference, metadata in tables.items():
        partitioning = metadata.get("timePartitioning") or metadata.get("rangePartitioning")
        if partitioning:
            field = partitioning.get("field") or "_PARTITIONTIME"
            warnings.append(
                f"query reads almost all of partitioned table {reference}; "
                f"filter on its partition column {field}"
            )
        fields = (metadata.get("clustering") or {}).get("fields")
        if fields:
            warnings.append(
                f"{reference} is clustered by {', '.join(fields)}; "
                "filter or join on these columns to reduce bytes read"
            )
    return warnings


def build_report(config, estimated_bytes, monthly_runs):
    report = {
        "estimated_bytes": estimated_bytes,
        "estimated_gib": round(estimated_bytes / GIB, 6),
        "cap_bytes": config["max_bytes_per_query"],
        "pricing_model": config["pricing_model"],
        "upper_bound": True,
    }
    if config["pricing_model"] == "on_demand":
        usd = estimated_bytes / TIB * config["price_per_tib_usd"]
        report["estimated_usd"] = round(usd, 6)
        if monthly_runs:
            report["monthly_runs"] = monthly_runs
            report["monthly_usd"] = round(usd * monthly_runs, 6)
    elif monthly_runs:
        report["monthly_runs"] = monthly_runs
        report["monthly_bytes"] = estimated_bytes * monthly_runs
    return report


def guard(arguments):
    config = load_config(arguments.config)
    if arguments.check_config:
        say("report", json.dumps({"config": str(arguments.config), "valid": True}))
        return 0
    for warning in price_warnings(config):
        say("warning", warning)

    if arguments.sql is not None:
        sql = arguments.sql
    else:
        try:
            sql = Path(arguments.sql_file).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            raise GuardError(f"cannot read SQL file {arguments.sql_file}: {error}", EXIT_CONFIG) from error
    mutations = mutating_statements(sql)
    if mutations and not arguments.allow_mutation:
        raise GuardError(
            f"statement types {sorted(set(mutations))} may modify data or run dynamic SQL; "
            "pass --allow-mutation only when the approved contract authorizes it",
            EXIT_MUTATION,
        )

    bigquery = BigQuery(arguments.project, arguments.location)
    estimated_bytes, referenced = bigquery.dry_run(sql)
    if estimated_bytes == 0:
        say(
            "warning",
            "dry run reported 0 bytes; the estimate is not reliable (row-level security, "
            "cached or metadata-only query); the byte cap still applies",
        )
    for warning in scan_warnings(
        bigquery, referenced, estimated_bytes, config["full_scan_warning_ratio"]
    ):
        say("warning", warning)

    report = build_report(config, estimated_bytes, arguments.monthly_runs)
    say("report", json.dumps(report, sort_keys=True))
    if estimated_bytes > config["max_bytes_per_query"]:
        raise GuardError(
            f"estimate of {estimated_bytes} bytes exceeds max_bytes_per_query "
            f"({config['max_bytes_per_query']}); narrow the query or get approval to raise the threshold",
            EXIT_THRESHOLD,
        )
    if arguments.estimate_only:
        return 0

    labels = [f"--label={key}:{value}" for key, value in sorted(config["job_labels"].items())]
    result = bigquery.run(
        "query",
        "--use_legacy_sql=false",
        f"--maximum_bytes_billed={config['max_bytes_per_query']}",
        *labels,
        sql,
        capture=False,
    )
    if result.returncode != 0:
        raise GuardError(f"query failed with exit code {result.returncode}", EXIT_BQ)
    return 0


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--project", help="Project to bill and run in.")
    parser.add_argument("--location", help="Dataset location, for example US or EU.")
    parser.add_argument("--allow-mutation", action="store_true",
                        help="Allow DML, DDL, and scripting statements. Requires authorization.")
    parser.add_argument("--estimate-only", action="store_true", help="Dry-run and report only.")
    parser.add_argument("--monthly-runs", type=int, default=0,
                        help="Project the monthly cost of running this query N times a month.")
    parser.add_argument("--check-config", action="store_true", help="Validate the config and exit.")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--sql", help="Standard SQL text.")
    source.add_argument("--sql-file", type=Path, help="File containing standard SQL.")
    arguments = parser.parse_args(argv)
    if not arguments.check_config and arguments.sql is None and arguments.sql_file is None:
        parser.error("one of --sql or --sql-file is required")
    if arguments.monthly_runs < 0:
        parser.error("--monthly-runs must be >= 0")
    return arguments


def main(argv=None):
    arguments = parse_arguments(argv)
    try:
        return guard(arguments)
    except GuardError as error:
        say("error", str(error))
        return error.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
