import os
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import delete
from fastapi.testclient import TestClient

from app.database import SessionLocal, initialize_database
from app.main import app
from app.models.assets import DataAsset, DataBatch
from app.models.identity import AppUser
from app.models.incidents import Incident
from app.models.ingestion import IngestionJob
from app.models.quality import QualityCheck, QualityResult


@unittest.skipUnless(
    os.getenv("RUN_POSTGRESQL_INTEGRATION") == "1",
    "Set RUN_POSTGRESQL_INTEGRATION=1 to run PostgreSQL integration tests.",
)
class OverviewPostgreSQLIntegrationTests(unittest.TestCase):
    def setUp(self):
        initialize_database()
        self.client_context = TestClient(app)
        self.client = self.client_context.__enter__()

        self.owner_id = uuid4()
        self.asset_ids = []
        self.batch_ids = []
        self.check_ids = []
        self.result_ids = []
        self.job_ids = []
        self.incident_ids = []

        db = SessionLocal()
        try:
            db.add(
                AppUser(
                    user_id=self.owner_id,
                    email=f"overview-integration-{uuid4()}@example.test",
                    display_name="Overview Integration Test",
                    is_active=True,
                )
            )
            db.commit()
        finally:
            db.close()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)

        db = SessionLocal()
        try:
            if self.incident_ids:
                db.execute(
                    delete(Incident).where(Incident.incident_id.in_(self.incident_ids))
                )
            if self.result_ids:
                db.execute(
                    delete(QualityResult).where(
                        QualityResult.quality_result_id.in_(self.result_ids)
                    )
                )
            if self.job_ids:
                db.execute(
                    delete(IngestionJob).where(
                        IngestionJob.ingestion_job_id.in_(self.job_ids)
                    )
                )
            if self.batch_ids:
                db.execute(
                    delete(DataBatch).where(DataBatch.batch_id.in_(self.batch_ids))
                )
            if self.check_ids:
                db.execute(
                    delete(QualityCheck).where(
                        QualityCheck.quality_check_id.in_(self.check_ids)
                    )
                )
            if self.asset_ids:
                db.execute(
                    delete(DataAsset).where(DataAsset.asset_id.in_(self.asset_ids))
                )
            db.execute(delete(AppUser).where(AppUser.user_id == self.owner_id))
            db.commit()
        finally:
            db.close()

    def _create_asset(self, db, label):
        asset = DataAsset(
            asset_type="table",
            qualified_name=f"overview.integration.{label}.{uuid4()}",
            source_system="overview-integration",
            owner_user_id=self.owner_id,
        )
        db.add(asset)
        db.flush()
        self.asset_ids.append(asset.asset_id)
        return asset

    def _create_batch(self, db, asset, label, status, created_at):
        batch = DataBatch(
            target_asset_id=asset.asset_id,
            batch_key=f"overview-{label}-{uuid4()}",
            received_record_count=10,
            status=status,
            created_at=created_at,
        )
        db.add(batch)
        db.flush()
        self.batch_ids.append(batch.batch_id)
        return batch

    def _add_result(self, db, asset, batch, outcome):
        check = QualityCheck(
            asset_id=asset.asset_id,
            check_code=f"overview-{uuid4()}",
            name="Overview test check",
            check_type="completeness",
            severity="medium",
            version=1,
            rule_definition={},
            is_enabled=True,
        )
        db.add(check)
        db.flush()
        self.check_ids.append(check.quality_check_id)

        result = QualityResult(
            batch_id=batch.batch_id,
            quality_check_id=check.quality_check_id,
            evaluation_key="overview-integration-v1",
            outcome=outcome,
            evaluated_at=datetime.now(timezone.utc),
        )
        db.add(result)
        db.flush()
        self.result_ids.append(result.quality_result_id)

    def test_overview_aggregates_latest_health_jobs_and_incidents(self):
        baseline_response = self.client.get("/overview")
        self.assertEqual(baseline_response.status_code, 200)
        baseline = baseline_response.json()

        now = datetime.now(timezone.utc)
        db = SessionLocal()
        try:
            healthy_asset = self._create_asset(db, "healthy")
            old_batch = self._create_batch(
                db,
                healthy_asset,
                "old-failed",
                "completed",
                now - timedelta(days=2),
            )
            self._add_result(db, healthy_asset, old_batch, "failed")
            latest_batch = self._create_batch(
                db,
                healthy_asset,
                "latest-passed",
                "completed",
                now - timedelta(days=1),
            )
            self._add_result(db, healthy_asset, latest_batch, "passed")

            warning_asset = self._create_asset(db, "warning")
            warning_batch = self._create_batch(
                db, warning_asset, "warning", "completed", now
            )
            self._add_result(db, warning_asset, warning_batch, "warning")

            failed_asset = self._create_asset(db, "failed")
            failed_batch = self._create_batch(
                db, failed_asset, "failed", "completed", now
            )
            self._add_result(db, failed_asset, failed_batch, "error")

            unevaluated_asset = self._create_asset(db, "unevaluated")
            unevaluated_batch = self._create_batch(
                db, unevaluated_asset, "unevaluated", "completed", now
            )
            self._add_result(db, healthy_asset, unevaluated_batch, "passed")

            active_asset = self._create_asset(db, "in-progress")
            active_batch = self._create_batch(
                db, active_asset, "in-progress", "ingesting", now
            )
            job = IngestionJob(
                batch_id=active_batch.batch_id,
                attempt_no=1,
                status="running",
                queued_at=now,
                started_at=now,
                records_read_count=4,
                records_written_count=3,
            )
            db.add(job)
            db.flush()
            self.job_ids.append(job.ingestion_job_id)
            self.job_id = job.ingestion_job_id
            active_asset_name = active_asset.qualified_name

            incident = Incident(
                batch_id=failed_batch.batch_id,
                asset_id=failed_asset.asset_id,
                category="quality_violation",
                severity="high",
                status="open",
                title="Overview integration incident",
                description="Created to verify the overview response.",
                detected_at=now,
            )
            db.add(incident)
            db.flush()
            self.incident_ids.append(incident.incident_id)
            self.incident_id = incident.incident_id
            failed_batch_key = failed_batch.batch_key
            resolved_incident = Incident(
                batch_id=failed_batch.batch_id,
                asset_id=failed_asset.asset_id,
                category="quality_violation",
                severity="low",
                status="resolved",
                title="Resolved overview integration incident",
                description="Created to verify active incident filtering.",
                detected_at=now - timedelta(days=1),
                resolved_at=now - timedelta(hours=2),
            )
            db.add(resolved_incident)
            db.flush()
            self.incident_ids.append(resolved_incident.incident_id)
            db.commit()
        finally:
            db.close()

        response = self.client.get("/overview", params={"limit": 8})
        self.assertEqual(response.status_code, 200)
        overview = response.json()

        health = overview["asset_health"]
        baseline_health = baseline["asset_health"]
        self.assertEqual(health["total_assets"], baseline_health["total_assets"] + 5)
        self.assertEqual(health["healthy"], baseline_health["healthy"] + 1)
        self.assertEqual(health["warning"], baseline_health["warning"] + 1)
        self.assertEqual(health["failed"], baseline_health["failed"] + 1)
        self.assertEqual(health["unevaluated"], baseline_health["unevaluated"] + 1)
        self.assertEqual(health["in_progress"], baseline_health["in_progress"] + 1)
        self.assertIn("latest-created batch", health["method"])

        self.assertEqual(
            overview["active_incidents"],
            baseline["active_incidents"] + 1,
        )
        self.assertEqual(
            overview["recent_ingestion_jobs"][0]["ingestion_job_id"],
            str(self.job_id),
        )
        self.assertEqual(
            overview["recent_ingestion_jobs"][0]["asset_name"],
            active_asset_name,
        )
        self.assertEqual(overview["recent_ingestion_jobs"][0]["records_written_count"], 3)
        self.assertEqual(
            overview["recent_incidents"][0]["incident_id"],
            str(self.incident_id),
        )
        self.assertEqual(
            overview["recent_incidents"][0]["batch_key"],
            failed_batch_key,
        )

        invalid_limit = self.client.get("/overview", params={"limit": 0})
        self.assertEqual(invalid_limit.status_code, 422)


if __name__ == "__main__":
    unittest.main()
