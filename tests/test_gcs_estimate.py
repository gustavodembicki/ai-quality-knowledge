import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path


REPOSITORY = Path(__file__).resolve().parents[1]
SCRIPT = REPOSITORY / "skills/gcs/scripts/gcs_estimate.py"


def load_module():
    specification = importlib.util.spec_from_file_location("gcs_estimate", SCRIPT)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


CONFIG = {
    "currency": "USD",
    "prices_as_of": "2999-01-01",
    "prices_verified": True,
    "price_source": "https://cloud.google.com/storage/pricing",
    "max_price_age_days": 180,
    "listing_page_size": 1000,
    "warn_operation_cost_usd": 1.0,
    "storage_classes": {
        "STANDARD": {
            "storage_gib_month": 0.02,
            "class_a_per_1000": 0.005,
            "class_b_per_1000": 0.0004,
            "retrieval_per_gib": 0.0,
            "minimum_storage_days": 0,
        },
        "COLDLINE": {
            "storage_gib_month": 0.004,
            "class_a_per_1000": 0.02,
            "class_b_per_1000": 0.01,
            "retrieval_per_gib": 0.02,
            "minimum_storage_days": 90,
        },
    },
    "egress_per_gib": {"same_region": 0.0, "inter_region": 0.02, "internet": 0.12},
}


class CloudStorageEstimateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_module()

    def test_operation_estimate_itemizes_every_cost_component(self):
        estimate = self.module.estimate_operation(
            CONFIG,
            storage_class="COLDLINE",
            class_a=2000,
            class_b=10000,
            retrieval_gib=50,
            egress_gib=10,
            egress_type="internet",
            delete_gib=30,
            age_days=60,
        )

        items = estimate["items"]
        self.assertAlmostEqual(items["class_a_operations"], 0.04)
        self.assertAlmostEqual(items["class_b_operations"], 0.1)
        self.assertAlmostEqual(items["retrieval"], 1.0)
        self.assertAlmostEqual(items["egress"], 1.2)
        self.assertAlmostEqual(items["early_deletion"], 30 * 0.004 * 30 / 30)
        self.assertAlmostEqual(estimate["total"], 0.04 + 0.1 + 1.0 + 1.2 + 0.12)
        self.assertTrue(any("exceeds" in warning for warning in estimate["warnings"]))

    def test_no_early_deletion_after_minimum_duration(self):
        estimate = self.module.estimate_operation(
            CONFIG, storage_class="COLDLINE", delete_gib=30, age_days=120
        )

        self.assertEqual(estimate["items"]["early_deletion"], 0)

    def test_listing_cost_is_estimated_before_scanning(self):
        estimate = self.module.estimate_listing(CONFIG, objects=2_500_001, storage_class="STANDARD")

        self.assertEqual(estimate["pages"], 2501)
        self.assertAlmostEqual(estimate["total"], 2501 / 1000 * 0.005)

    def test_monthly_projection_includes_growth_operations_egress_and_soft_delete(self):
        projection = self.module.estimate_monthly(
            CONFIG,
            storage_class="STANDARD",
            stored_gib=100,
            growth_gib_month=10,
            months=2,
            class_a_month=100000,
            class_b_month=1000000,
            retrieval_gib_month=0,
            egress_gib_month=5,
            egress_type="inter_region",
            soft_delete_gib=20,
        )

        first, second = projection["months"]
        self.assertAlmostEqual(first["storage"], 105 * 0.02)
        self.assertAlmostEqual(second["storage"], 115 * 0.02)
        self.assertAlmostEqual(first["soft_delete_storage"], 20 * 0.02)
        self.assertAlmostEqual(first["class_a_operations"], 0.5)
        self.assertAlmostEqual(first["class_b_operations"], 0.4)
        self.assertAlmostEqual(first["egress"], 0.1)
        expected_total = sum(month["total"] for month in projection["months"])
        self.assertAlmostEqual(projection["total"], expected_total)
        self.assertAlmostEqual(projection["average_month"], expected_total / 2)

    def test_unknown_storage_class_or_egress_type_fails(self):
        with self.assertRaises(self.module.ConfigError):
            self.module.estimate_operation(CONFIG, storage_class="ARCHIVE")
        with self.assertRaises(self.module.ConfigError):
            self.module.estimate_operation(
                CONFIG, storage_class="STANDARD", egress_gib=1, egress_type="moon"
            )

    def test_stale_or_unverified_prices_warn(self):
        config = dict(CONFIG, prices_as_of="2000-01-01", prices_verified=False)

        warnings = self.module.price_warnings(config)

        self.assertTrue(any("older than" in warning for warning in warnings))
        self.assertTrue(any("not verified" in warning for warning in warnings))

    def test_invalid_config_is_rejected(self):
        config = json.loads(json.dumps(CONFIG))
        config["storage_classes"]["STANDARD"]["storage_gib_month"] = -1

        with self.assertRaisesRegex(self.module.ConfigError, "storage_gib_month"):
            self.module.validate_config(config)

    def test_cli_prints_json_estimate_with_shipped_config(self):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--json", "listing", "--objects", "1000"],
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        estimate = json.loads(result.stdout)
        self.assertEqual(estimate["pages"], 1)
        self.assertIn("warnings", estimate)


if __name__ == "__main__":
    unittest.main()
