import csv
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from scripts.generate_retail_dataset import (
    BATCH_ORDER_COUNT,
    CSV_COLUMNS,
    TOTAL_ORDER_COUNT,
    generate_datasets,
)


class RetailDatasetGenerationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_directory = tempfile.TemporaryDirectory()
        cls.output_directory = Path(cls.temp_directory.name) / "first"
        cls.paths = generate_datasets(cls.output_directory)

    @classmethod
    def tearDownClass(cls):
        cls.temp_directory.cleanup()

    def _read_rows(self, path):
        with path.open(newline="", encoding="utf-8") as csv_file:
            reader = csv.DictReader(csv_file)
            rows = list(reader)
            return reader.fieldnames, rows

    def test_exact_columns_and_row_counts(self):
        expected_counts = {
            "snapshot": TOTAL_ORDER_COUNT,
            "healthy": BATCH_ORDER_COUNT,
            "interrupted": BATCH_ORDER_COUNT,
        }
        for dataset_name, expected_count in expected_counts.items():
            with self.subTest(dataset=dataset_name):
                columns, rows = self._read_rows(self.paths[dataset_name])
                self.assertEqual(columns, list(CSV_COLUMNS))
                self.assertEqual(len(rows), expected_count)

    def test_order_ids_are_unique_and_deterministic(self):
        _, rows = self._read_rows(self.paths["snapshot"])
        order_ids = [row["order_id"] for row in rows]
        self.assertEqual(len(order_ids), len(set(order_ids)))
        self.assertEqual(order_ids[0], "ORD-000001")
        self.assertEqual(order_ids[-1], "ORD-010000")

    def test_total_amount_matches_quantity_times_unit_price(self):
        for dataset_name, path in self.paths.items():
            _, rows = self._read_rows(path)
            with self.subTest(dataset=dataset_name):
                for row in rows:
                    quantity = int(row["quantity"])
                    unit_price = Decimal(row["unit_price"])
                    total_amount = Decimal(row["total_amount"])
                    self.assertEqual(total_amount, unit_price * quantity)

    def test_batch_files_match_the_snapshot_prefix(self):
        _, snapshot = self._read_rows(self.paths["snapshot"])
        _, healthy = self._read_rows(self.paths["healthy"])
        _, interrupted = self._read_rows(self.paths["interrupted"])
        expected_prefix = snapshot[:BATCH_ORDER_COUNT]

        self.assertEqual(healthy, expected_prefix)
        self.assertEqual(interrupted, expected_prefix)
        self.assertEqual(healthy, interrupted)

    def test_generation_is_reproducible(self):
        second_output = Path(self.temp_directory.name) / "second"
        second_paths = generate_datasets(second_output)
        for dataset_name, first_path in self.paths.items():
            with self.subTest(dataset=dataset_name):
                self.assertEqual(
                    first_path.read_bytes(),
                    second_paths[dataset_name].read_bytes(),
                )


if __name__ == "__main__":
    unittest.main()
