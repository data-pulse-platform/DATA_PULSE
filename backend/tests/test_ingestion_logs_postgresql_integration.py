import os
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import delete

from app.database import SessionLocal, initialize_database
from app.models.assets import DataAsset, DataBatch
from app.models.identity import AppUser
from app.models.incidents import Incident, IncidentEvidence
from app.models.ingestion import IngestionJob, JobLog
from app.models.retail import RetailOrder
from app.services.ingestion_logs import (
    BatchNotFoundError,
    IncidentNotFoundError,
    InvalidEvidenceAssociationError,
    create_incident_evidence,
    get_batch_logs,
    get_incident_evidence,
    log_ingestion_event,
)
from app.services.retail_ingestion import (
    DatasetValidationError,
    ingest_retail_scenario,
)


@unittest.skipUnless(
    os.getenv("RUN_POSTGRESQL_INTEGRATION") == "1",
    "Set RUN_POSTGRESQL_INTEGRATION=1 to run PostgreSQL integration tests.",
)
class IngestionLogsPostgreSQLIntegrationTests(unittest.TestCase):
    def setUp(self):
        initialize_database()
        setup_db = SessionLocal()
        self.owner_id = uuid4()
        self.source_asset_id = uuid4()
        self.target_asset_id = uuid4()
        owner = AppUser(
            user_id=self.owner_id,
            email=f"module9-integration-{uuid4()}@example.test",
            display_name="Module 9 Integration Test",
            is_active=True,
        )
        source_asset = DataAsset(
            asset_id=self.source_asset_id,
            asset_type="source_dataset",
            qualified_name=f"module9.source.{uuid4()}",
            source_system="module9-test",
            owner_user_id=self.owner_id,
        )
        target_asset = DataAsset(
            asset_id=self.target_asset_id,
            asset_type="table",
            qualified_name=f"module9.target.{uuid4()}",
            source_system="module9-test",
            owner_user_id=self.owner_id,
        )
        setup_db.add_all([owner, source_asset, target_asset])
        setup_db.commit()
        setup_db.close()

        self.db = SessionLocal()
        self.source_asset_ref = SimpleNamespace(asset_id=self.source_asset_id)
        self.target_asset_ref = SimpleNamespace(asset_id=self.target_asset_id)

    def tearDown(self):
        owned_asset_ids = [
            row[0]
            for row in self.db.query(DataAsset.asset_id)
            .filter_by(owner_user_id=self.owner_id)
            .all()
        ]
        batch_ids = [
            row[0]
            for row in self.db.query(DataBatch.batch_id)
            .filter(
                DataBatch.target_asset_id.in_(owned_asset_ids)
                | DataBatch.source_asset_id.in_(owned_asset_ids)
            )
            .all()
        ] if owned_asset_ids else []
        job_ids = [
            row[0]
            for row in self.db.query(IngestionJob.ingestion_job_id)
            .filter(IngestionJob.batch_id.in_(batch_ids))
            .all()
        ] if batch_ids else []
        incident_ids = [
            row[0]
            for row in self.db.query(Incident.incident_id)
            .filter(
                Incident.batch_id.in_(batch_ids)
                | (Incident.asset_id == self.target_asset_id)
            )
            .all()
        ]
        if incident_ids:
            self.db.execute(delete(IncidentEvidence).where(
                IncidentEvidence.incident_id.in_(incident_ids)
            ))
            self.db.execute(delete(Incident).where(
                Incident.incident_id.in_(incident_ids)
            ))
        if job_ids:
            self.db.execute(delete(JobLog).where(
                JobLog.ingestion_job_id.in_(job_ids)
            ))
            self.db.execute(delete(IngestionJob).where(
                IngestionJob.ingestion_job_id.in_(job_ids)
            ))
        if batch_ids:
            self.db.execute(delete(RetailOrder).where(
                RetailOrder.batch_id.in_(batch_ids)
            ))
            self.db.execute(delete(DataBatch).where(
                DataBatch.batch_id.in_(batch_ids)
            ))
        if owned_asset_ids:
            self.db.execute(delete(DataAsset).where(
                DataAsset.asset_id.in_(owned_asset_ids)
            ))
        self.db.execute(delete(AppUser).where(
            AppUser.user_id == self.owner_id
        ))
        self.db.commit()
        self.db.close()

    def test_module6_lifecycle_logs_failures_and_incident_evidence(self):
        scenario_assets = {
            "healthy": self.target_asset_ref,
            "interrupted": self.target_asset_ref,
        }
        source_asset = self.source_asset_ref
        orders = [
            {
                "order_id": "ORD-MODULE9-000001",
                "customer_id": "CUST-00001",
                "product_id": "PROD-0001",
                "order_date": date(2025, 1, 1),
                "quantity": 2,
                "unit_price": Decimal("12.50"),
                "total_amount": Decimal("25.00"),
                "region": "West",
                "order_status": "delivered",
            },
            {
                "order_id": "ORD-MODULE9-000002",
                "customer_id": "CUST-00002",
                "product_id": "PROD-0002",
                "order_date": date(2025, 1, 2),
                "quantity": 1,
                "unit_price": Decimal("9.00"),
                "total_amount": Decimal("9.00"),
                "region": "Northeast",
                "order_status": "shipped",
            },
        ]
        with (
            patch(
                "app.services.retail_ingestion._get_demo_assets",
                return_value=(source_asset, scenario_assets),
            ),
            patch(
                "app.services.retail_ingestion.load_scenario_orders",
                return_value=orders,
            ),
        ):
            successful = ingest_retail_scenario(
                self.db,
                scenario="healthy",
                owner_user_id=self.owner_id,
            )

        batch_id = successful["batch_id"]
        successful_logs = get_batch_logs(self.db, batch_id)
        self.assertEqual(len(successful_logs), 2)
        self.assertEqual(
            [row[0].event_code for row in successful_logs],
            ["INGESTION_STARTED", "INGESTION_COMPLETED"],
        )
        completed_context = successful_logs[1][0].context
        self.assertEqual(completed_context["records_read_count"], 2)
        self.assertIn("source", completed_context)
        self.assertIn("target", completed_context)
        self.assertIn("duration_seconds", completed_context)

        start_log = successful_logs[0][0]
        duplicate_start = log_ingestion_event(
            self.db,
            job=successful_logs[0][1],
            severity="info",
            event_code="INGESTION_STARTED",
            message="Duplicate start that must not replace the first event.",
            context={"replayed": True},
            occurred_at=datetime.now(timezone.utc),
        )
        self.assertEqual(duplicate_start.job_log_id, start_log.job_log_id)
        self.assertEqual(
            self.db.query(JobLog)
            .filter_by(
                ingestion_job_id=successful_logs[0][1].ingestion_job_id,
                event_code="INGESTION_STARTED",
            )
            .count(),
            1,
        )
        self.db.commit()

        with (
            patch(
                "app.services.retail_ingestion._get_demo_assets",
                return_value=(source_asset, scenario_assets),
            ),
            patch(
                "app.services.retail_ingestion.load_scenario_orders",
                side_effect=DatasetValidationError("Isolated validation failure."),
            ),
        ):
            with self.assertRaises(DatasetValidationError):
                ingest_retail_scenario(
                    self.db,
                    scenario="healthy",
                    owner_user_id=self.owner_id,
                )

        attempt_jobs = (
            self.db.query(IngestionJob)
            .filter_by(batch_id=batch_id)
            .order_by(IngestionJob.attempt_no)
            .all()
        )
        self.assertEqual([job.attempt_no for job in attempt_jobs], [1, 2])
        failed_logs = (
            self.db.query(JobLog)
            .filter_by(ingestion_job_id=attempt_jobs[1].ingestion_job_id)
            .order_by(JobLog.occurred_at, JobLog.job_log_id)
            .all()
        )
        self.assertEqual(
            [log.event_code for log in failed_logs],
            ["INGESTION_STARTED", "INGESTION_FAILED"],
        )
        self.assertEqual(attempt_jobs[1].status, "failed")
        self.assertEqual(
            failed_logs[-1].context["failure_code"],
            "CSV_VALIDATION_FAILED",
        )
        all_attempt_logs = get_batch_logs(self.db, batch_id)
        self.assertEqual(
            [row[0].event_code for row in all_attempt_logs],
            [
                "INGESTION_STARTED",
                "INGESTION_COMPLETED",
                "INGESTION_STARTED",
                "INGESTION_FAILED",
            ],
        )

        incident = (
            self.db.query(Incident)
            .filter_by(batch_id=batch_id, category="ingestion_failure")
            .one()
        )
        evidence = get_incident_evidence(self.db, incident.incident_id)
        self.assertEqual(len(evidence), 1)
        self.assertEqual(evidence[0][1], "job_log")
        self.assertEqual(evidence[0][2], failed_logs[-1].job_log_id)
        evidence_row = evidence[0][0]
        self.assertIsNotNone(evidence_row.job_log_id)
        self.assertIsNone(evidence_row.data_batch_id)

        batch_evidence = create_incident_evidence(
            self.db,
            incident_id=incident.incident_id,
            source_type="data_batch",
            source_id=batch_id,
            evidence_role="batch_context",
            relevance_score=Decimal("0.8"),
        )
        self.assertEqual(batch_evidence.data_batch_id, batch_id)
        self.assertIsNone(batch_evidence.job_log_id)
        self.assertEqual(
            len(get_incident_evidence(self.db, incident.incident_id)),
            2,
        )

    def test_unknown_and_mismatched_evidence_references(self):
        with self.assertRaises(BatchNotFoundError):
            get_batch_logs(self.db, uuid4())

        with self.assertRaises(IncidentNotFoundError):
            get_incident_evidence(self.db, uuid4())

        incident = Incident(
            batch_id=None,
            asset_id=self.target_asset_id,
            category="ingestion_failure",
            severity="high",
            status="open",
            title="Isolated test incident",
            description="Used to validate evidence source relationships.",
            detected_at=datetime.now(timezone.utc),
        )
        self.db.add(incident)
        self.db.flush()

        unrelated_asset = DataAsset(
            asset_type="table",
            qualified_name=f"module9.unrelated.{uuid4()}",
            source_system="module9-test",
            owner_user_id=self.owner_id,
        )
        self.db.add(unrelated_asset)
        self.db.flush()
        unrelated_batch = DataBatch(
            target_asset_id=unrelated_asset.asset_id,
            batch_key=f"module9-unrelated-{uuid4()}",
            expected_record_count=0,
            received_record_count=0,
            status="completed",
        )
        self.db.add(unrelated_batch)
        self.db.flush()

        with self.assertRaises(InvalidEvidenceAssociationError):
            create_incident_evidence(
                self.db,
                incident_id=incident.incident_id,
                source_type="data_batch",
                source_id=unrelated_batch.batch_id,
                evidence_role="invalid_relation",
                relevance_score=None,
            )


if __name__ == "__main__":
    unittest.main()
