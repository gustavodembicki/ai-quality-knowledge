import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPOSITORY = Path(__file__).resolve().parents[1]
SCRIPT = REPOSITORY / "skills/bigquery/scripts/bq_guard.py"
GIB = 1024**3
TIB = 1024**4

FAKE_BQ = """#!{python}
import json, os, sys
arguments = sys.argv[1:]
with open(os.environ["FAKE_BQ_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(arguments) + "\\n")
spec = json.loads(os.environ.get("FAKE_BQ_SPEC", "{{}}"))
if "show" in arguments:
    reference = arguments[-1]
    table = spec.get("tables", {{}}).get(reference)
    if table is None:
        sys.stderr.write("Not found: " + reference + "\\n")
        sys.exit(2)
    print(json.dumps(table))
elif "--dry_run" in arguments:
    statistics = {{"totalBytesProcessed": str(spec.get("bytes", 0))}}
    if "referenced" in spec:
        statistics["query"] = {{"referencedTables": spec["referenced"]}}
    print(json.dumps({{"statistics": statistics}}))
else:
    print(spec.get("result", "[]"))
    sys.exit(spec.get("query_exit", 0))
"""

# Mirrors the Google Cloud SDK's bin\bq.cmd, which forwards its arguments with %* to
# bin\bootstrapping\bq.py under CLOUDSDK_PYTHON.
FAKE_BQ_CMD = """@echo off\r
"%CLOUDSDK_PYTHON%" "%~dp0\\bootstrapping\\bq.py" %*\r
"""

# SQL that cmd.exe would reinterpret: redirection, pipes, command separators, escapes,
# variable expansion, and embedded double quotes.
SHELL_SENSITIVE_SQL = (
    "SELECT 1 FROM ds.t WHERE d < '2020-01-01' AND e > 2",
    "SELECT 'a&b' AS x, 'c|d' AS y, 'e^f' AS z, '%PATH%' AS p, '!PATH!' AS q",
    'SELECT "x" & whoami & "y" AS w, "<a|b>" AS v',
    "SELECT'^&|<>'",
)


def install_fake_bq(bin_directory):
    """Install a fake bq that the current platform runs the way it runs the real one."""
    if os.name == "nt":
        (bin_directory / "bq.cmd").write_text(FAKE_BQ_CMD, encoding="utf-8")
        bootstrapping = bin_directory / "bootstrapping"
        bootstrapping.mkdir()
        (bootstrapping / "bq.py").write_text(FAKE_BQ.format(python=sys.executable), encoding="utf-8")
    else:
        fake = bin_directory / "bq"
        fake.write_text(FAKE_BQ.format(python=sys.executable), encoding="utf-8")
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)


@unittest.skipIf(
    os.name == "nt",
    "The bigquery skill is not supported on Windows yet; see the TODO in skills/bigquery/SKILL.md.",
)
class BigQueryGuardTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        install_fake_bq(self.bin)
        self.log = self.root / "calls.jsonl"
        self.config_path = self.root / "config.json"
        self.config = {
            "pricing_model": "on_demand",
            "price_per_tib_usd": 6.25,
            "prices_as_of": "2999-01-01",
            "prices_verified": True,
            "price_source": "https://cloud.google.com/bigquery/pricing",
            "max_price_age_days": 180,
            "max_bytes_per_query": 10 * GIB,
            "full_scan_warning_ratio": 0.9,
            "job_labels": {"managed-by": "ai-quality-knowledge"},
            "relationships_reference": None,
        }
        self.write_config()

    def tearDown(self):
        self.temporary_directory.cleanup()

    def write_config(self, **overrides):
        self.config.update(overrides)
        self.config_path.write_text(json.dumps(self.config), encoding="utf-8")

    def run_guard(self, *arguments, spec=None):
        environment = os.environ.copy()
        environment["PATH"] = f"{self.bin}{os.pathsep}{environment['PATH']}"
        environment["FAKE_BQ_LOG"] = str(self.log)
        environment["FAKE_BQ_SPEC"] = json.dumps(spec or {})
        environment["CLOUDSDK_PYTHON"] = sys.executable
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--config", str(self.config_path), *arguments],
            capture_output=True,
            text=True,
            env=environment,
            check=False,
        )

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def query_calls(self):
        return [call for call in self.calls() if "query" in call]

    def report(self, result):
        line = next(
            line for line in result.stderr.splitlines() if line.startswith("bq_guard report: ")
        )
        return json.loads(line.removeprefix("bq_guard report: "))

    def test_dry_run_precedes_capped_execution_with_labels(self):
        result = self.run_guard("--sql", "SELECT 1", spec={"bytes": GIB, "result": "[1]"})

        self.assertEqual(result.returncode, 0, result.stderr)
        dry_run, execution = self.query_calls()
        self.assertIn("--dry_run", dry_run)
        self.assertNotIn("--dry_run", execution)
        self.assertIn(f"--maximum_bytes_billed={10 * GIB}", execution)
        self.assertIn("--label=managed-by:ai-quality-knowledge", execution)
        self.assertIn("--use_legacy_sql=false", execution)
        self.assertEqual(execution[-1], "SELECT 1")
        self.assertEqual(result.stdout.strip(), "[1]")

    def test_query_above_threshold_is_blocked_without_execution(self):
        result = self.run_guard("--sql", "SELECT * FROM big", spec={"bytes": 11 * GIB})

        self.assertEqual(result.returncode, 3)
        self.assertEqual(len(self.query_calls()), 1)
        self.assertIn("--dry_run", self.query_calls()[0])
        self.assertIn("exceeds", result.stderr)

    def test_on_demand_report_shows_upper_bound_cost(self):
        result = self.run_guard("--estimate-only", "--monthly-runs", "30", "--sql", "SELECT 1",
                                spec={"bytes": TIB // 4})

        self.assertEqual(result.returncode, 3)
        self.write_config(max_bytes_per_query=TIB)
        result = self.run_guard("--estimate-only", "--monthly-runs", "30", "--sql", "SELECT 1",
                                spec={"bytes": TIB // 4})

        self.assertEqual(result.returncode, 0, result.stderr)
        report = self.report(result)
        self.assertEqual(report["estimated_bytes"], TIB // 4)
        self.assertAlmostEqual(report["estimated_usd"], 1.5625)
        self.assertAlmostEqual(report["monthly_usd"], 46.875)
        self.assertTrue(report["upper_bound"])
        self.assertTrue(all("--dry_run" in call for call in self.query_calls()))

    def test_capacity_pricing_reports_bytes_without_currency(self):
        self.write_config(pricing_model="capacity")

        result = self.run_guard("--estimate-only", "--sql", "SELECT 1", spec={"bytes": GIB})

        report = self.report(result)
        self.assertEqual(report["estimated_bytes"], GIB)
        self.assertNotIn("estimated_usd", report)

    def test_zero_byte_estimate_is_flagged_and_still_capped(self):
        result = self.run_guard("--sql", "SELECT 1", spec={"bytes": 0})

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not reliable", result.stderr)
        self.assertIn(f"--maximum_bytes_billed={10 * GIB}", self.query_calls()[-1])

    def test_mutations_are_blocked_without_explicit_authorization(self):
        statements = (
            "DELETE FROM ds.t WHERE true",
            "-- comment\nDROP TABLE ds.t",
            "SELECT 1; TRUNCATE TABLE ds.t",
            "create or replace table ds.t as select 1",
            "MERGE ds.t USING ds.s ON false WHEN NOT MATCHED THEN INSERT ROW",
            "UPDATE ds.t SET a = 1 WHERE true",
            "EXECUTE IMMEDIATE 'DROP TABLE ds.t'",
            "SELECT '#'; DROP TABLE ds.t",
            "SELECT '--'; DELETE FROM ds.t WHERE true",
            'SELECT "/*"; DROP TABLE ds.t; SELECT \'*/\'',
            "SELECT 1 -- don't\n; DELETE FROM ds.t WHERE true",
            "SELECT r'\\'; DROP TABLE ds.t",
        )
        for sql in statements:
            with self.subTest(sql=sql):
                result = self.run_guard("--sql", sql, spec={"bytes": GIB})

                self.assertEqual(result.returncode, 4, result.stderr)
        self.assertEqual(self.calls(), [])

    def test_literals_and_comments_do_not_trigger_mutation_block(self):
        sql = (
            "SELECT 'DELETE; DROP' AS a, \"x;y\" AS b -- ; DROP TABLE t\n"
            "/* ; TRUNCATE TABLE t */ FROM ds.t WHERE c = '''multi;\nDROP'''"
        )

        result = self.run_guard("--estimate-only", "--sql", sql, spec={"bytes": GIB})

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_missing_sql_file_is_a_clear_error(self):
        result = self.run_guard("--sql-file", str(self.root / "missing.sql"))

        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot read", result.stderr)

    def test_authorized_mutation_runs_after_dry_run(self):
        result = self.run_guard("--allow-mutation", "--sql", "DELETE FROM ds.t WHERE d < '2020-01-01'",
                                spec={"bytes": GIB})

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.query_calls()), 2)

    def test_sql_reaches_bq_unchanged_with_shell_metacharacters(self):
        for sql in SHELL_SENSITIVE_SQL:
            with self.subTest(sql=sql):
                self.log.unlink(missing_ok=True)

                result = self.run_guard("--sql", sql, spec={"bytes": GIB})

                self.assertEqual(result.returncode, 0, result.stderr)
                dry_run, execution = self.query_calls()
                self.assertEqual(dry_run[-1], sql)
                self.assertEqual(execution[-1], sql)

    def test_full_scan_of_partitioned_table_warns_with_partition_and_cluster_fields(self):
        spec = {
            "bytes": 95 * GIB // 10,
            "referenced": [{"projectId": "p", "datasetId": "ds", "tableId": "events"}],
            "tables": {
                "p:ds.events": {
                    "numBytes": str(10 * GIB),
                    "timePartitioning": {"type": "DAY", "field": "event_date"},
                    "clustering": {"fields": ["customer_id"]},
                }
            },
        }

        result = self.run_guard("--estimate-only", "--sql", "SELECT * FROM ds.events", spec=spec)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("event_date", result.stderr)
        self.assertIn("customer_id", result.stderr)
        self.assertIn("p:ds.events", [call[-1] for call in self.calls() if "show" in call])

    def test_pruned_query_on_partitioned_table_does_not_warn(self):
        spec = {
            "bytes": GIB // 10,
            "referenced": [{"projectId": "p", "datasetId": "ds", "tableId": "events"}],
            "tables": {
                "p:ds.events": {
                    "numBytes": str(10 * GIB),
                    "timePartitioning": {"type": "DAY", "field": "event_date"},
                }
            },
        }

        result = self.run_guard("--estimate-only", "--sql", "SELECT 1", spec=spec)

        self.assertNotIn("partition", result.stderr.lower().replace("partition check", ""))

    def test_stale_or_unverified_prices_warn(self):
        self.write_config(prices_as_of="2000-01-01", prices_verified=False)

        result = self.run_guard("--estimate-only", "--sql", "SELECT 1", spec={"bytes": GIB})

        self.assertIn("older than", result.stderr)
        self.assertIn("not verified", result.stderr)

    def test_invalid_config_fails_before_calling_bq(self):
        self.write_config(pricing_model="free")

        result = self.run_guard("--sql", "SELECT 1", spec={"bytes": GIB})

        self.assertEqual(result.returncode, 2)
        self.assertIn("pricing_model", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_project_and_location_are_passed_to_every_call(self):
        self.run_guard("--project", "proj", "--location", "EU", "--sql", "SELECT 1",
                       spec={"bytes": GIB})

        for call in self.query_calls():
            self.assertIn("--project_id=proj", call)
            self.assertIn("--location=EU", call)

    def test_query_failure_is_reported(self):
        result = self.run_guard("--sql", "SELECT 1", spec={"bytes": GIB, "query_exit": 1})

        self.assertEqual(result.returncode, 5)

    def test_shipped_config_is_valid(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--check-config"],
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)


def load_guard_module():
    specification = importlib.util.spec_from_file_location("bq_guard", SCRIPT)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


class BigQueryCommandTests(unittest.TestCase):
    """How the guard invokes bq; pure path logic, so it runs on every platform."""

    def setUp(self):
        self.guard = load_guard_module()
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.sdk = Path(self.temporary_directory.name) / "google-cloud-sdk"
        self.bin = self.sdk / "bin"
        self.bin.mkdir(parents=True)
        self.batch = self.bin / "bq.cmd"
        self.batch.write_text(FAKE_BQ_CMD, encoding="utf-8")
        self.entry_point = self.bin / "bootstrapping" / "bq.py"

    def tearDown(self):
        self.temporary_directory.cleanup()

    def add_entry_point(self):
        self.entry_point.parent.mkdir()
        self.entry_point.write_text("", encoding="utf-8")

    def test_executable_is_run_directly(self):
        command, environment = self.guard.bq_command("/usr/bin/bq", {})

        self.assertEqual(command, [str(Path("/usr/bin/bq"))])
        self.assertEqual(environment, {})

    def test_sdk_batch_file_is_bypassed_for_its_python_entry_point(self):
        self.add_entry_point()

        command, environment = self.guard.bq_command(
            str(self.bin / "bq.CMD"), {"CLOUDSDK_PYTHON": sys.executable}
        )

        self.assertEqual(Path(command[0]).resolve(), Path(sys.executable).resolve())
        self.assertEqual(command[1:], ["-S", str(self.entry_point)])
        self.assertEqual(environment["PYTHONIOENCODING"], "UTF-8")

    def test_bq_python_and_python_arguments_are_honored(self):
        self.add_entry_point()

        command, _ = self.guard.bq_command(str(self.batch), {
            "CLOUDSDK_PYTHON": "missing-python",
            "CLOUDSDK_BQ_PYTHON": sys.executable,
            "CLOUDSDK_PYTHON_ARGS": "-S -X utf8",
            "CLOUDSDK_PYTHON_SITEPACKAGES": "1",
        })

        self.assertEqual(Path(command[0]).resolve(), Path(sys.executable).resolve())
        self.assertEqual(command[1:], ["-X", "utf8", str(self.entry_point)])

    def test_bundled_python_is_preferred_without_an_override(self):
        self.add_entry_point()
        bundled = self.sdk / "platform" / "bundledpython" / "python.exe"
        bundled.parent.mkdir(parents=True)
        bundled.write_text("", encoding="utf-8")

        command, _ = self.guard.bq_command(str(self.batch), {})

        self.assertEqual(command, [str(bundled), "-S", str(self.entry_point)])

    def test_batch_file_without_sdk_entry_point_is_refused(self):
        with self.assertRaises(self.guard.GuardError) as raised:
            self.guard.bq_command(str(self.batch), {"CLOUDSDK_PYTHON": sys.executable})

        self.assertEqual(raised.exception.exit_code, 5)
        self.assertIn("cmd.exe", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
