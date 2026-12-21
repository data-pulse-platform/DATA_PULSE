import tempfile
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from app.models.assets import DataAsset, DataBatch
from app.models.identity import AppUser
from app.models.ingestion import IngestionJob
from app.models.retail import RetailOrder
from app.services.retail_ingestion import (
    SCENARIOS,
    DatasetValidationError,
    OrderConflictError,
    _create_ingestion_job,
    _ensure_batch,
    _find_orders_to_insert,
    _parse_orders,
    batch_metrics,
    load_scenario_orders,
    register_asset,
)


class RetailAssetRegistrationTests(unittest.TestCase):
    def setUp(self):
        self.owner_id = uuid4()
        self.owner = SimpleNamespace(user_id=self.owner_id)
        self.owner_query = MagicMock()
        self.owner_query.filter_by.return_value = self.owner_query
        self.owner_query.with_for_update.return_value = self.owner_query
        self.owner_query.one_or_none.return_value = self.owner
        self.asset_query = MagicMock()
        self.asset_query.filter_by.return_value = self.asset_query

    def test_asset_is_reused_by_source_and_qualified_name(self):
        existing = SimpleNamespace(owner_user_id=self.owner_id)
        self.asset_query.one_or_none.return_value = existing
        db = MagicMock()
        db.query.side_effect = [self.owner_query, self.asset_query]

        asset, created = register_asset(
            db,
            asset_type="source_dataset",
            qualified_name="retail.orders.snapshot",
            source_system="synthetic-retail",
            owner_user_id=self.owner_id,
        )

        self.assertIs(asset, existing)
        self.assertFalse(created)
        db.add.assert_not_called()

    def test_asset_is_created_for_a_valid_owner(self):
        self.asset_query.one_or_none.return_value = None
        db = MagicMock()
        db.query.side_effect = [self.owner_query, self.asset_query]

        asset, created = register_asset(
            db,
            asset_type="table",
            qualified_name="retail.orders.healthy_batch",
            source_system="data-pulse",
            owner_user_id=self.owner_id,
        )

        self.assertTrue(created)
        self.assertIsInstance(asset, DataAsset)
        self.assertEqual(asset.owner_user_id, self.owner_id)
        db.add.assert_called_once_with(asset)
        db.flush.assert_called_once_with()


class RetailBatchAndJobTests(unittest.TestCase):
    def _create_batch_for(self, scenario):
        config = SCENARIOS[scenario]
        source_asset = SimpleNamespace(asset_id=uuid4())
        target_asset = SimpleNamespace(asset_id=uuid4())
        target_query = MagicMock()
        target_query.filter_by.return_value = target_query
        target_query.with_for_update.return_value = target_query
        target_query.one.return_value = target_asset
        batch_query = MagicMock()
        batch_query.filter_by.return_value = batch_query
        batch_query.with_for_update.return_value = batch_query
        batch_query.one_or_none.return_value = None
        db = MagicMock()
        db.query.side_effect = [target_query, batch_query]

        batch, previous_status, previous_received = _ensure_batch(
            db,
            config=config,
            source_asset=source_asset,
            target_asset=target_asset,
            now=datetime.now(timezone.utc),
        )
        return batch, source_asset, target_asset, previous_status, previous_received, db

    def test_healthy_batch_metadata(self):
        batch, source, target, previous_status, previous_received, db = (
            self._create_batch_for("healthy")
        )
        self.assertEqual(batch.source_asset_id, source.asset_id)
        self.assertEqual(batch.target_asset_id, target.asset_id)
        self.assertEqual(batch.expected_record_count, 3_000)
        self.assertEqual(batch.received_record_count, 0)
        self.assertEqual(batch.status, "ingesting")
        self.assertEqual(batch.source_snapshot_key, "retail-orders-snapshot-v1")
        self.assertEqual(batch.source_scope_key, "orders:1-3000")
        self.assertEqual(previous_status, "pending")
        self.assertEqual(previous_received, 0)
        db.add.assert_called_once_with(batch)

    def test_interrupted_batch_metadata(self):
        batch, source, target, _, _, _ = self._create_batch_for("interrupted")
        self.assertEqual(batch.source_asset_id, source.asset_id)
        self.assertEqual(batch.target_asset_id, target.asset_id)
        self.assertEqual(batch.expected_record_count, 10_000)
        self.assertEqual(batch.received_record_count, 0)
        self.assertEqual(batch.source_snapshot_key, "retail-orders-snapshot-v1")
        self.assertEqual(batch.source_scope_key, "orders:snapshot-1-10000")
        self.assertNotEqual(
            batch.source_scope_key,
            SCENARIOS["healthy"].source_scope_key,
        )

    def test_scenario_expected_received_and_derived_counts(self):
        healthy = batch_metrics(
            SCENARIOS["healthy"].expected_record_count,
            3_000,
        )
        interrupted = batch_metrics(
            SCENARIOS["interrupted"].expected_record_count,
            3_000,
        )
        self.assertEqual(healthy, (0, Decimal("0")))
        self.assertEqual(interrupted, (7_000, Decimal("70")))

    def test_job_attempt_number_and_tracking_fields(self):
        db = MagicMock()
        query = db.query.return_value
        query.filter_by.return_value = query
        query.scalar.return_value = 2
        batch_id = uuid4()
        owner_id = uuid4()
        now = datetime.now(timezone.utc)

        job = _create_ingestion_job(
            db,
            batch_id=batch_id,
            owner_user_id=owner_id,
            now=now,
        )

        self.assertIsInstance(job, IngestionJob)
        self.assertEqual(job.batch_id, batch_id)
        self.assertEqual(job.attempt_no, 3)
        self.assertEqual(job.status, "running")
        self.assertEqual(job.started_at, now)
        self.assertEqual(job.records_read_count, 0)
        self.assertEqual(job.records_written_count, 0)
        db.add.assert_called_once_with(job)


class RetailCsvAndRetryTests(unittest.TestCase):
    def test_scenario_csvs_match_the_canonical_snapshot(self):
        healthy = load_scenario_orders("healthy")
        interrupted = load_scenario_orders("interrupted")
        self.assertEqual(len(healthy), 3_000)
        self.assertEqual(healthy, interrupted)

    def test_invalid_csv_columns_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            snapshot = Path(directory) / "orders_snapshot_10000.csv"
            snapshot.write_text("wrong,columns\n", encoding="utf-8")
            with self.assertRaisesRegex(DatasetValidationError, "approved"):
                load_scenario_orders("healthy", Path(directory))

    def test_invalid_order_arithmetic_is_rejected(self):
        row = {
            "order_id": "ORD-000001",
            "customer_id": "CUST-00001",
            "product_id": "PROD-0001",
            "order_date": "2025-01-01",
            "quantity": "2",
            "unit_price": "10.00",
            "total_amount": "19.99",
            "region": "West",
            "order_status": "delivered",
        }
        with self.assertRaisesRegex(DatasetValidationError, "does not match"):
            _parse_orders([row], "invalid.csv")

    def test_retry_skips_matching_orders_and_rejects_conflicts(self):
        incoming = {
            "order_id": "ORD-000001",
            "customer_id": "CUST-00001",
            "product_id": "PROD-0001",
            "order_date": datetime(2025, 1, 1).date(),
            "quantity": 2,
            "unit_price": Decimal("10.00"),
            "total_amount": Decimal("20.00"),
            "region": "West",
            "order_status": "delivered",
        }
        existing = SimpleNamespace(**incoming)
        self.assertEqual(_find_orders_to_insert([existing], [incoming]), [])

        conflicting = SimpleNamespace(**{**incoming, "quantity": 3})
        with self.assertRaisesRegex(OrderConflictError, "conflicts"):
            _find_orders_to_insert([conflicting], [incoming])

    def test_ingestion_routes_are_in_openapi(self):
        from app.main import app

        paths = app.openapi()["paths"]
        self.assertIn("/assets", paths)
        self.assertIn("/ingestions", paths)
        self.assertIn("/batches/{batch_id}", paths)
        self.assertIn("/ingestion-jobs", paths)
        self.assertIn("/batches/{batch_id}/logs", paths)
        self.assertIn("/incidents/{incident_id}/evidence", paths)


if __name__ == "__main__":
    unittest.main()
