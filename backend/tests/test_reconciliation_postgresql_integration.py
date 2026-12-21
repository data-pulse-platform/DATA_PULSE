import os
import unittest
from datetime import date
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.database import SessionLocal, initialize_database
from app.models.identity import AppUser
from app.models.incidents import Incident, IncidentEvidence
from app.models.quality import QualityResult
from app.models.assets import DataAsset, DataBatch
from app.models.ingestion import IngestionJob
from app.models.retail import RetailOrder
from app.models.quality import QualityCheck
from app.services.reconciliation import (
    BatchNotFoundError,
    reconcile_batch,
)


@unittest.skipUnless(
    os.getenv("RUN_POSTGRESQL_INTEGRATION") == "1",
    "Set RUN_POSTGRESQL_INTEGRATION=1 to run PostgreSQL integration tests.",
)
class ReconciliationPostgreSQLIntegrationTests(unittest.TestCase):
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
            if batch_ids:
                evidence_ids = [
                    row[0]
                    for row in self.db.query(IncidentEvidence.evidence_id)
                    .join(Incident, IncidentEvidence.incident_id == Incident.incident_id)
                    .filter(Incident.batch_id.in_(batch_ids))
                    .all()
                ]
                if evidence_ids:
                    self.db.execute(
                        delete(IncidentEvidence).where(
                            IncidentEvidence.evidence_id.in_(evidence_ids)
                        )
                    )
                incident_ids = [
                    row[0]
                    for row in self.db.query(Incident.incident_id)
                    .filter(Incident.batch_id.in_(batch_ids))
                    .all()
                ]
                if incident_ids:
                    self.db.execute(
                        delete(Incident).where(
                            Incident.incident_id.in_(incident_ids)
                        )
                    )
                self.db.execute(
                    delete(QualityResult).where(
                        QualityResult.batch_id.in_(batch_ids)
                    )
                )
                self.db.execute(
                    delete(RetailOrder).where(
                        RetailOrder.batch_id.in_(batch_ids)
                    )
                )
                self.db.execute(
                    delete(IngestionJob).where(
                        IngestionJob.batch_id.in_(batch_ids)
                    )
                )
                self.db.execute(
                    delete(DataBatch).where(
                        DataBatch.batch_id.in_(batch_ids)
                    )
                )
            if asset_ids:
                self.db.execute(
                    delete(QualityCheck).where(
                        QualityCheck.asset_id.in_(asset_ids)
                    )
                )
                self.db.execute(
                    delete(DataAsset).where(
                        DataAsset.asset_id.in_(asset_ids)
                    )
                )
            self.db.execute(
                delete(AppUser).where(AppUser.user_id == self.owner_id)
            )
            self.db.commit()
        self.db.close()

    def test_module6_ingestion_and_module7_reconciliation_on_real_postgresql(self):
        owner = AppUser(
            user_id=uuid4(),
            email=f"integration-{uuid4()}@example.test",
            display_name="Module 7 Integration Test",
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
            qualified_name=f"module7.integration.{uuid4()}",
            source_system="module7-test",
            owner_user_id=self.owner_id,
            description="Isolated reconciliation integration source.",
        )
        passed_asset = DataAsset(
            asset_type="table",
            qualified_name=f"module7.passed.{uuid4()}",
            source_system="module7-test",
            owner_user_id=self.owner_id,
        )
        failed_asset = DataAsset(
            asset_type="table",
            qualified_name=f"module7.failed.{uuid4()}",
            source_system="module7-test",
            owner_user_id=self.owner_id,
        )
        self.db.add_all([source_asset, passed_asset, failed_asset])
        self.db.flush()

        healthy = DataBatch(
            target_asset_id=passed_asset.asset_id,
            source_asset_id=source_asset.asset_id,
            batch_key=f"module7-passed-{uuid4()}",
            source_snapshot_key="module7-isolated",
            source_scope_key="module7-isolated",
            expected_record_count=3000,
            received_record_count=3000,
            status="completed",
        )
        self.db.add(healthy)
        self.db.flush()
        self.db.add_all([
            RetailOrder(
                batch_id=healthy.batch_id,
                order_id=f"ORD-PASS-{index:06d}",
                customer_id=f"CUST-{index:05d}",
                product_id=f"PROD-{index:04d}",
                order_date=date(2025, 1, 1),
                quantity=1,
                unit_price=Decimal("10.00"),
                total_amount=Decimal("10.00"),
                region="West",
                order_status="delivered",
            )
            for index in range(1, 3001)
        ])
        self.db.flush()

        passed = reconcile_batch(
            self.db,
            healthy.batch_id,
            [
                {"order_id": f"ORD-PASS-{index:06d}"}
                for index in range(1, 3001)
            ],
        )
        self.assertEqual(passed.reconciliation_status, "passed")
        self.assertEqual(passed.expected_record_count, 3000)
        self.assertEqual(passed.received_record_count, 3000)
        self.assertEqual(passed.missing_record_count, 0)
        self.assertEqual(passed.duplicate_record_count, 0)

        interrupted = DataBatch(
            target_asset_id=failed_asset.asset_id,
            source_asset_id=source_asset.asset_id,
            batch_key=f"module7-failed-{uuid4()}",
            source_snapshot_key="module7-isolated",
            source_scope_key="module7-isolated",
            expected_record_count=10000,
            received_record_count=3000,
            status="partial",
        )
        self.db.add(interrupted)
        self.db.flush()
        self.db.add_all([
            RetailOrder(
                batch_id=interrupted.batch_id,
                order_id=f"ORD-FAIL-{index:06d}",
                customer_id=f"CUST-{index:05d}",
                product_id=f"PROD-{index:04d}",
                order_date=date(2025, 1, 1),
                quantity=1,
                unit_price=Decimal("10.00"),
                total_amount=Decimal("10.00"),
                region="West",
                order_status="delivered",
            )
            for index in range(1, 3001)
        ])
        self.db.flush()

        volume_baseline = DataBatch(
            target_asset_id=failed_asset.asset_id,
            source_asset_id=source_asset.asset_id,
            batch_key=f"module7-volume-baseline-{uuid4()}",
            source_snapshot_key="module7-isolated",
            source_scope_key="module7-isolated",
            expected_record_count=10_000,
            received_record_count=10_000,
            status="completed",
        )
        self.db.add(volume_baseline)
        self.db.flush()
        interrupted_records = [
            {"order_id": f"ORD-FAIL-{index:06d}"}
            for index in range(1, 3001)
        ]
        interrupted_records.append({"order_id": "ORD-FAIL-000001"})

        failed = reconcile_batch(
            self.db,
            interrupted.batch_id,
            interrupted_records,
        )
        self.assertEqual(failed.reconciliation_status, "failed")
        self.assertEqual(failed.expected_record_count, 10000)
        self.assertEqual(failed.received_record_count, 3000)
        self.assertEqual(failed.missing_record_count, 7000)
        self.assertEqual(str(failed.missing_percentage), "70")
        self.assertEqual(failed.duplicate_record_count, 1)

        quality_result = (
            self.db.query(QualityResult)
            .filter_by(batch_id=interrupted.batch_id)
            .one()
        )
        self.assertEqual(quality_result.outcome, "failed")
        self.assertEqual(
            quality_result.observed_value["missing_record_count"],
            7000,
        )
        self.assertEqual(
            quality_result.observed_value["duplicate_record_count"],
            1,
        )

        incident = (
            self.db.query(Incident)
            .filter_by(batch_id=interrupted.batch_id)
            .one()
        )
        evidence = (
            self.db.query(IncidentEvidence)
            .filter_by(incident_id=incident.incident_id)
            .all()
        )
        self.assertEqual(len(evidence), 1)
        self.assertEqual(
            evidence[0].quality_result_id,
            quality_result.quality_result_id,
        )
        self.assertEqual(evidence[0].data_batch_id, None)

    def test_unknown_batch_is_rejected(self):
        with self.assertRaises(BatchNotFoundError):
            reconcile_batch(self.db, uuid4())


if __name__ == "__main__":
    unittest.main()
