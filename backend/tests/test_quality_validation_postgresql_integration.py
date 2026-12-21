import os
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import delete

from app.database import SessionLocal, initialize_database
from app.models.assets import DataAsset, DataBatch
from app.models.identity import AppUser
from app.models.incidents import Incident, IncidentEvidence
from app.models.quality import QualityCheck, QualityResult
from app.models.retail import RetailOrder
from app.services.quality_validation import (
    EXPECTED_RETAIL_SCHEMA_FIELDS,
    get_quality_validation,
    validate_quality,
)
from app.services.reconciliation import reconcile_batch


@unittest.skipUnless(
    os.getenv("RUN_POSTGRESQL_INTEGRATION") == "1",
    "Set RUN_POSTGRESQL_INTEGRATION=1 to run PostgreSQL integration tests.",
)
class QualityPostgreSQLIntegrationTests(unittest.TestCase):
    def setUp(self):
        initialize_database()
        self.db = SessionLocal()
        self.owner_id = None

    def tearDown(self):
        if self.owner_id is not None:
            batch_ids = [
                row[0]
                for row in self.db.query(DataBatch.batch_id)
                .join(DataAsset, DataBatch.target_asset_id == DataAsset.asset_id)
                .filter(DataAsset.owner_user_id == self.owner_id)
                .all()
            ]
            asset_ids = [
                row[0]
                for row in self.db.query(DataAsset.asset_id)
                .filter_by(owner_user_id=self.owner_id)
                .all()
            ]
            incident_ids = [
                row[0]
                for row in self.db.query(Incident.incident_id)
                .filter(Incident.batch_id.in_(batch_ids))
                .all()
            ] if batch_ids else []
            evidence_ids = [
                row[0]
                for row in self.db.query(IncidentEvidence.evidence_id)
                .filter(IncidentEvidence.incident_id.in_(incident_ids))
                .all()
            ] if incident_ids else []
            if evidence_ids:
                self.db.execute(delete(IncidentEvidence).where(
                    IncidentEvidence.evidence_id.in_(evidence_ids)
                ))
            if incident_ids:
                self.db.execute(delete(Incident).where(
                    Incident.incident_id.in_(incident_ids)
                ))
            if batch_ids:
                self.db.execute(delete(QualityResult).where(
                    QualityResult.batch_id.in_(batch_ids)
                ))
                self.db.execute(delete(RetailOrder).where(
                    RetailOrder.batch_id.in_(batch_ids)
                ))
                self.db.execute(delete(DataBatch).where(
                    DataBatch.batch_id.in_(batch_ids)
                ))
            if asset_ids:
                self.db.execute(delete(QualityCheck).where(
                    QualityCheck.asset_id.in_(asset_ids)
                ))
                self.db.execute(delete(DataAsset).where(
                    DataAsset.asset_id.in_(asset_ids)
                ))
            self.db.execute(delete(AppUser).where(
                AppUser.user_id == self.owner_id
            ))
            self.db.commit()
        self.db.close()

    def test_freshness_quality_persistence_and_incident_deduplication(self):
        owner = AppUser(
            user_id=uuid4(),
            email=f"module8-integration-{uuid4()}@example.test",
            display_name="Module 8 Integration Test",
            is_active=True,
        )
        self.db.add(owner)
        self.db.flush()
        self.owner_id = owner.user_id
        self.db.commit()
        self.db.close()
        self.db = SessionLocal()

        source_asset = DataAsset(
            asset_type="source_dataset",
            qualified_name=f"module8.source.{uuid4()}",
            source_system="module8-test",
            owner_user_id=self.owner_id,
        )
        target_asset = DataAsset(
            asset_type="table",
            qualified_name=f"module8.target.{uuid4()}",
            source_system="module8-test",
            owner_user_id=self.owner_id,
        )
        self.db.add_all([source_asset, target_asset])
        self.db.flush()

        batch = DataBatch(
            target_asset_id=target_asset.asset_id,
            source_asset_id=source_asset.asset_id,
            batch_key=f"module8-{uuid4()}",
            source_snapshot_key="module8-isolated",
            source_scope_key="module8-isolated",
            expected_record_count=1,
            received_record_count=1,
            status="completed",
        )
        self.db.add(batch)
        self.db.flush()

        order = RetailOrder(
            batch_id=batch.batch_id,
            order_id="ORD-MODULE8-001",
            customer_id="CUST-00001",
            product_id="PROD-0001",
            order_date=date(2026, 1, 1),
            quantity=2,
            unit_price=Decimal("10.00"),
            total_amount=Decimal("20.00"),
            region="West",
            order_status="delivered",
        )
        self.db.add(order)
        self.db.flush()

        reconciliation = reconcile_batch(
            self.db,
            batch.batch_id,
            [{"order_id": "ORD-MODULE8-001"}],
        )
        self.assertEqual(reconciliation.reconciliation_status, "passed")

        evaluated_at = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)
        fresh = validate_quality(
            self.db,
            batch.batch_id,
            source_updated_at=evaluated_at - timedelta(hours=23),
            evaluated_at=evaluated_at,
        )
        self.assertEqual(fresh.status, "passed")
        self.assertEqual(fresh.freshness.status, "passed")
        self.assertEqual(fresh.field_quality.status, "passed")

        stale_records = [
            {
                "order_id": "ORD-MODULE8-001",
                "customer_id": None,
                "product_id": "PROD-0001",
                "order_date": "2026-01-01",
                "quantity": 2,
                "unit_price": "10.00",
                "total_amount": "20.00",
                "region": "North",
                "order_status": "lost",
            },
            {
                "order_id": "ORD-MODULE8-001",
                "customer_id": None,
                "product_id": "PROD-0001",
                "order_date": "2026-01-01",
                "quantity": 2,
                "unit_price": "10.00",
                "total_amount": "20.00",
                "region": "North",
                "order_status": "lost",
            },
        ]
        stale = validate_quality(
            self.db,
            batch.batch_id,
            source_updated_at=evaluated_at - timedelta(hours=72),
            evaluated_at=evaluated_at,
            incoming_records=stale_records,
            schema_fields=[
                field for field in EXPECTED_RETAIL_SCHEMA_FIELDS
                if field != "product_id"
            ] + ["unexpected_field"],
        )
        self.assertEqual(stale.status, "failed")
        self.assertEqual(stale.freshness.status, "failed")
        self.assertEqual(stale.field_quality.status, "failed")
        self.assertGreater(stale.field_quality.invalid_value_count, 0)
        self.assertEqual(stale.field_quality.duplicate_record_count, 1)
        self.assertEqual(stale.field_quality.null_field_count, 2)
        self.assertGreater(stale.field_quality.schema_field_count, 0)

        stale_repeat = validate_quality(
            self.db,
            batch.batch_id,
            source_updated_at=evaluated_at - timedelta(hours=72),
            evaluated_at=evaluated_at,
            incoming_records=stale_records,
        )
        self.assertEqual(stale_repeat.status, "failed")

        stored = get_quality_validation(self.db, batch.batch_id)
        self.assertEqual(stored.status, "failed")
        self.assertEqual(stored.freshness.state, "stale")
        self.assertEqual(stored.field_quality.duplicate_record_count, 1)

        unresolved = (
            self.db.query(Incident)
            .filter_by(batch_id=batch.batch_id)
            .filter(Incident.status != "resolved")
            .filter(Incident.status != "closed")
            .all()
        )
        stale_incidents = [
            incident for incident in unresolved
            if incident.category == "stale_data"
        ]
        quality_incidents = [
            incident for incident in unresolved
            if incident.category == "quality_violation"
        ]
        self.assertEqual(len(stale_incidents), 1)
        self.assertGreaterEqual(len(quality_incidents), 1)

        quality_results = (
            self.db.query(QualityResult)
            .filter_by(batch_id=batch.batch_id)
            .all()
        )
        self.assertGreaterEqual(len(quality_results), 2)

        evidence = (
            self.db.query(IncidentEvidence)
            .join(Incident, IncidentEvidence.incident_id == Incident.incident_id)
            .filter(Incident.batch_id == batch.batch_id)
            .all()
        )
        self.assertGreaterEqual(len(evidence), 1)


if __name__ == "__main__":
    unittest.main()
