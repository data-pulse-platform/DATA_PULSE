import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from app.services.quality_validation import (
    EXPECTED_RETAIL_SCHEMA_FIELDS,
    VALID_ORDER_STATUSES,
    VALID_REGIONS,
    count_duplicate_identifiers,
    validate_field_quality,
    validate_freshness,
    validate_retail_record,
)


class FreshnessValidationTests(unittest.TestCase):
    def setUp(self):
        self.evaluated_at = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)
        self.batch = SimpleNamespace(
            completed_at=datetime(2026, 1, 10, 12, tzinfo=timezone.utc),
            updated_at=None,
            created_at=None,
        )

    def test_fresh_source_is_passed(self):
        result = validate_freshness(
            self.evaluated_at - timedelta(hours=23, minutes=59),
            self.batch,
            self.evaluated_at,
        )
        self.assertEqual(result.status, "passed")
        self.assertEqual(result.state, "fresh")

    def test_exact_warning_boundary_is_delayed(self):
        result = validate_freshness(
            self.evaluated_at - timedelta(hours=24),
            self.batch,
            self.evaluated_at,
        )
        self.assertEqual(result.status, "warning")
        self.assertEqual(result.state, "delayed")

    def test_between_warning_and_stale_is_delayed(self):
        result = validate_freshness(
            self.evaluated_at - timedelta(hours=71),
            self.batch,
            self.evaluated_at,
        )
        self.assertEqual(result.status, "warning")

    def test_exact_stale_boundary_is_failed(self):
        result = validate_freshness(
            self.evaluated_at - timedelta(hours=72),
            self.batch,
            self.evaluated_at,
        )
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.state, "stale")

    def test_missing_source_timestamp_is_failed(self):
        result = validate_freshness(
            None,
            self.batch,
            self.evaluated_at,
        )
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.state, "unknown")

    def test_batch_ingestion_timestamp_is_separate(self):
        result = validate_freshness(
            self.evaluated_at - timedelta(hours=1),
            self.batch,
            self.evaluated_at,
        )
        self.assertEqual(
            result.batch_ingestion_at,
            datetime(2026, 1, 10, 12, tzinfo=timezone.utc),
        )
        self.assertEqual(
            result.source_updated_at,
            self.evaluated_at - timedelta(hours=1),
        )


class FieldQualityValidationTests(unittest.TestCase):
    def valid_record(self, order_id="ORD-000001"):
        return {
            "order_id": order_id,
            "customer_id": "CUST-00001",
            "product_id": "PROD-0001",
            "order_date": "2025-01-01",
            "quantity": 2,
            "unit_price": "10.00",
            "total_amount": "20.00",
            "region": "West",
            "order_status": "delivered",
        }

    def test_valid_record_has_no_field_issues(self):
        issues = validate_retail_record(self.valid_record())
        self.assertEqual(issues, [])

    def test_null_required_field_is_detected(self):
        record = self.valid_record()
        record["customer_id"] = None
        issues = validate_retail_record(record)
        self.assertIn("NULL_OR_EMPTY:customer_id", issues)

    def test_invalid_region_is_detected(self):
        record = self.valid_record()
        record["region"] = "North"
        issues = validate_retail_record(record)
        self.assertIn("INVALID_REGION", issues)

    def test_invalid_order_status_is_detected(self):
        record = self.valid_record()
        record["order_status"] = "lost"
        issues = validate_retail_record(record)
        self.assertIn("INVALID_ORDER_STATUS", issues)

    def test_invalid_quantity_and_total_are_detected(self):
        record = self.valid_record()
        record["quantity"] = 0
        record["total_amount"] = "99.00"
        issues = validate_retail_record(record)
        self.assertIn("INVALID_QUANTITY", issues)
        self.assertIn("INVALID_TOTAL_CALCULATION", issues)

    def test_duplicate_identifier_count(self):
        records = [
            {"order_id": "ORD-1"},
            {"order_id": "ORD-1"},
            {"order_id": "ORD-2"},
            {"order_id": "ORD-2"},
            {"order_id": "ORD-2"},
        ]
        self.assertEqual(count_duplicate_identifiers(records), 3)

    def test_missing_and_unexpected_schema_fields(self):
        db = None
        batch = SimpleNamespace(batch_id=uuid4())
        result = validate_field_quality(
            db,
            batch,
            incoming_records=[self.valid_record()],
            schema_fields=["order_id", "customer_id"],
            evaluated_at=datetime(2026, 1, 10, tzinfo=timezone.utc),
        )
        self.assertEqual(result.status, "failed")
        missing_count = len(set(EXPECTED_RETAIL_SCHEMA_FIELDS) - {"order_id", "customer_id"})
        self.assertEqual(result.schema_field_count, missing_count)

    def test_valid_schema_values_are_explicit(self):
        self.assertEqual(
            VALID_REGIONS,
            {"Northeast", "Midwest", "South", "West"},
        )
        self.assertIn("delivered", VALID_ORDER_STATUSES)
        self.assertIn("order_status", EXPECTED_RETAIL_SCHEMA_FIELDS)

    def test_field_quality_duplicate_is_warning(self):
        db = None
        batch = SimpleNamespace(batch_id=uuid4())
        result = validate_field_quality(
            db,
            batch,
            incoming_records=[
                self.valid_record("ORD-1"),
                self.valid_record("ORD-1"),
            ],
            evaluated_at=datetime(2026, 1, 10, tzinfo=timezone.utc),
        )
        self.assertEqual(result.status, "warning")
        self.assertEqual(result.duplicate_record_count, 1)

    def test_quality_routes_are_in_openapi(self):
        from app.main import app

        paths = app.openapi()["paths"]
        self.assertIn("/batches/{batch_id}/quality-validation", paths)
        self.assertIn(
            "post",
            paths["/batches/{batch_id}/quality-validation"],
        )
        self.assertIn(
            "get",
            paths["/batches/{batch_id}/quality-validation"],
        )


if __name__ == "__main__":
    unittest.main()
