import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from app.models.assets import DataBatch
from app.models.incidents import Incident, IncidentEvidence
from app.models.quality import QualityResult
from app.services.reconciliation import (
    calculate_missing_metrics,
    calculate_volume_change,
    count_duplicate_identifiers,
    reconcile_batch,
)


class ReconciliationCalculationTests(unittest.TestCase):
    def test_successful_reconciliation(self):
        missing, percentage = calculate_missing_metrics(10_000, 10_000)
        self.assertEqual(missing, 0)
        self.assertEqual(percentage, Decimal("0"))

    def test_missing_record_metrics(self):
        missing, percentage = calculate_missing_metrics(10_000, 3_000)
        self.assertEqual(missing, 7_000)
        self.assertEqual(percentage, Decimal("70"))

    def test_missing_records_are_not_negative(self):
        missing, percentage = calculate_missing_metrics(3_000, 4_000)
        self.assertEqual(missing, 0)
        self.assertEqual(percentage, Decimal("0"))

    def test_duplicate_identifiers_are_counted(self):
        records = [
            {"order_id": "ORD-1"},
            {"order_id": "ORD-1"},
            {"order_id": "ORD-2"},
            {"order_id": "ORD-2"},
            {"order_id": "ORD-2"},
        ]
        self.assertEqual(count_duplicate_identifiers(records), 3)

    def test_duplicate_detection_accepts_records_without_identifier(self):
        self.assertEqual(
            count_duplicate_identifiers([{"value": 1}, {"value": 2}]),
            0,
        )

    def test_significant_volume_drop_is_detected(self):
        change, anomaly = calculate_volume_change([3_000, 3_500, 4_000], 2_000)
        self.assertLess(change, Decimal("-20"))
        self.assertEqual(anomaly, "SIGNIFICANT_VOLUME_DROP")

    def test_unexpected_volume_increase_is_detected(self):
        change, anomaly = calculate_volume_change([3_000, 3_000], 5_000)
        self.assertGreater(change, Decimal("20"))
        self.assertEqual(anomaly, "UNEXPECTED_VOLUME_INCREASE")

    def test_normal_volume_change_is_not_an_anomaly(self):
        change, anomaly = calculate_volume_change([3_000, 3_000], 3_200)
        self.assertEqual(change, Decimal("6.666666666666666666666666667"))
        self.assertIsNone(anomaly)

    def test_no_history_has_no_volume_comparison(self):
        change, anomaly = calculate_volume_change([], 3_000)
        self.assertIsNone(change)
        self.assertIsNone(anomaly)


class ReconciliationPersistenceTests(unittest.TestCase):
    def test_reconciliation_result_is_saved_for_the_batch(self):
        batch_id = uuid4()
        batch = SimpleNamespace(
            batch_id=batch_id,
            batch_key="retail-orders-interrupted-v1",
            target_asset_id=uuid4(),
            expected_record_count=10_000,
            received_record_count=3_000,
        )

        batch_query = MagicMock()
        batch_query.filter_by.return_value = batch_query
        batch_query.one_or_none.return_value = batch

        previous_query = MagicMock()
        previous_query.filter.return_value = previous_query
        previous_query.order_by.return_value = previous_query
        previous_query.limit.return_value = previous_query
        previous_query.all.return_value = []

        check_query = MagicMock()
        check_query.filter_by.return_value = check_query
        check_query.one_or_none.return_value = None

        result_query = MagicMock()
        result_query.filter_by.return_value = result_query
        result_query.one_or_none.return_value = None

        incident_query = MagicMock()
        incident_query.filter_by.return_value = incident_query
        incident_query.one_or_none.return_value = None

        evidence_query = MagicMock()
        evidence_query.filter_by.return_value = evidence_query
        evidence_query.one_or_none.return_value = None

        db = MagicMock()
        db.query.side_effect = [
            batch_query,
            previous_query,
            check_query,
            result_query,
            incident_query,
            evidence_query,
        ]

        def add(instance):
            db._added.append(instance)

        db._added = []
        db.add.side_effect = add

        result = reconcile_batch(db, batch_id)

        quality_results = [
            instance
            for instance in db._added
            if isinstance(instance, QualityResult)
        ]
        incidents = [
            instance
            for instance in db._added
            if isinstance(instance, Incident)
        ]
        evidence = [
            instance
            for instance in db._added
            if isinstance(instance, IncidentEvidence)
        ]
        self.assertEqual(result.reconciliation_status, "failed")
        self.assertEqual(result.missing_record_count, 7_000)
        self.assertEqual(result.missing_percentage, Decimal("70"))
        self.assertEqual(len(quality_results), 1)
        self.assertEqual(quality_results[0].batch_id, batch_id)
        self.assertEqual(quality_results[0].outcome, "failed")
        self.assertEqual(len(incidents), 1)
        self.assertEqual(incidents[0].batch_id, batch_id)
        self.assertEqual(len(evidence), 1)

    def test_reconciliation_routes_are_in_openapi(self):
        from app.main import app

        paths = app.openapi()["paths"]
        self.assertIn("/batches/{batch_id}/reconciliation", paths)
        self.assertIn("post", paths["/batches/{batch_id}/reconciliation"])
        self.assertIn("get", paths["/batches/{batch_id}/reconciliation"])


if __name__ == "__main__":
    unittest.main()
