import os
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete, func

from app.database import SessionLocal, initialize_database
from app.main import app
from app.models.assets import DataAsset, DataBatch
from app.models.identity import AppUser
from app.models.ingestion import IngestionJob, JobLog
from app.models.quality import QualityCheck, QualityResult
from app.services.quality_validation import (
    FRESHNESS_CHECK_CODE,
    FRESHNESS_EVALUATION_KEY,
    QUALITY_CHECK_CODE,
    QUALITY_EVALUATION_KEY,
)
from app.services.reconciliation import (
    RECONCILIATION_CHECK_CODE,
    RECONCILIATION_EVALUATION_KEY,
)


@unittest.skipUnless(
    os.getenv("RUN_POSTGRESQL_INTEGRATION") == "1",
    "Set RUN_POSTGRESQL_INTEGRATION=1 to run PostgreSQL integration tests.",
)
class MonitoringPostgreSQLHTTPIntegrationTests(unittest.TestCase):
    def setUp(self):
        initialize_database()
        self.client_context = TestClient(app)
        self.client = self.client_context.__enter__()
        self.owner_id = uuid4()
        self.asset_ids = []
        self.batch_ids = []
        self.quality_check_ids = []
        self.source_system = f"monitoring-http-integration-{uuid4()}"
        self.now = datetime.now(timezone.utc)

        db = SessionLocal()
        try:
            db.add(
                AppUser(
                    user_id=self.owner_id,
                    email=f"monitoring-http-integration-{uuid4()}@example.test",
                    display_name="Monitoring HTTP Integration Test",
                    is_active=True,
                )
            )
            db.flush()
            self.source_asset = self._create_asset(db, "source.orders")
            self.target_asset = self._create_asset(db, "warehouse.orders")
            self.completed_batch = self._create_batch(
                db,
                f"monitoring-completed-{uuid4()}",
                "completed",
                self.now,
                expected=10,
                received=9,
            )
            self.partial_batch = self._create_batch(
                db,
                f"monitoring-partial-{uuid4()}",
                "partial",
                self.now - timedelta(days=1),
                expected=10,
                received=8,
            )
            self.pending_batch = self._create_batch(
                db,
                f"monitoring-pending-{uuid4()}",
                "pending",
                self.now - timedelta(days=2),
                expected=None,
                received=0,
            )
            self.completed_job_ids = self._create_job(
                db,
                self.completed_batch,
                attempt=1,
                status="failed",
                queued_at=self.now - timedelta(hours=2),
            )
            latest_job_id = self._create_job(
                db,
                self.completed_batch,
                attempt=2,
                status="succeeded",
                queued_at=self.now - timedelta(hours=1),
            )
            self.failed_job_id = self._create_job(
                db,
                self.partial_batch,
                attempt=1,
                status="failed",
                queued_at=self.now - timedelta(days=1),
                failure_code="SOURCE_UNAVAILABLE",
                failure_summary="The source could not be reached.",
            )
            self.latest_job_id = latest_job_id
            self._create_log(
                db,
                self.failed_job_id,
                severity="warning",
                event_code="RETRY_STARTED",
                message="A retry was queued.",
                occurred_at=self.now - timedelta(days=1, minutes=2),
            )
            self._create_log(
                db,
                self.failed_job_id,
                severity="error",
                event_code="INGESTION_FAILED",
                message="The source could not be reached.",
                occurred_at=self.now - timedelta(days=1, minutes=1),
            )
            self._create_reconciliation_result(db, self.completed_batch)
            self._create_quality_results(db, self.completed_batch)
            self._create_incomplete_quality_result(db, self.partial_batch)
            self.completed_batch_id = self.completed_batch.batch_id
            self.partial_batch_id = self.partial_batch.batch_id
            self.pending_batch_id = self.pending_batch.batch_id
            self.source_asset_id = self.source_asset.asset_id
            self.target_asset_id = self.target_asset.asset_id
            self.target_asset_name = self.target_asset.qualified_name
            db.commit()
        finally:
            db.close()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)

        db = SessionLocal()
        try:
            if self.batch_ids:
                db.execute(
                    delete(JobLog).where(
                        JobLog.ingestion_job_id.in_(
                            db.query(IngestionJob.ingestion_job_id).filter(
                                IngestionJob.batch_id.in_(self.batch_ids)
                            )
                        )
                    )
                )
                db.execute(
                    delete(IngestionJob).where(
                        IngestionJob.batch_id.in_(self.batch_ids)
                    )
                )
                db.execute(
                    delete(QualityResult).where(
                        QualityResult.batch_id.in_(self.batch_ids)
                    )
                )
                db.execute(
                    delete(DataBatch).where(DataBatch.batch_id.in_(self.batch_ids))
                )
            if self.quality_check_ids:
                db.execute(
                    delete(QualityCheck).where(
                        QualityCheck.quality_check_id.in_(self.quality_check_ids)
                    )
                )
            if self.asset_ids:
                db.execute(
                    delete(DataAsset).where(DataAsset.asset_id.in_(self.asset_ids))
                )
            db.execute(delete(AppUser).where(AppUser.user_id == self.owner_id))
            db.commit()

            remaining_batches = (
                db.query(func.count(DataBatch.batch_id))
                .filter(DataBatch.batch_id.in_(self.batch_ids))
                .scalar()
                if self.batch_ids
                else 0
            )
            remaining_assets = (
                db.query(func.count(DataAsset.asset_id))
                .filter(DataAsset.asset_id.in_(self.asset_ids))
                .scalar()
                if self.asset_ids
                else 0
            )
            remaining_owner = (
                db.query(func.count(AppUser.user_id))
                .filter(AppUser.user_id == self.owner_id)
                .scalar()
            )
            self.assertEqual(remaining_batches, 0)
            self.assertEqual(remaining_assets, 0)
            self.assertEqual(remaining_owner, 0)
        finally:
            db.close()

    def _create_asset(self, db, qualified_name):
        asset = DataAsset(
            asset_type="table",
            qualified_name=f"{qualified_name}.{uuid4()}",
            source_system=self.source_system,
            description="Monitoring HTTP integration fixture.",
            owner_user_id=self.owner_id,
            criticality="medium",
            classification="internal",
        )
        db.add(asset)
        db.flush()
        self.asset_ids.append(asset.asset_id)
        return asset

    def _create_batch(self, db, batch_key, status, created_at, *, expected, received):
        batch = DataBatch(
            target_asset_id=self.target_asset.asset_id,
            source_asset_id=self.source_asset.asset_id,
            batch_key=batch_key,
            expected_record_count=expected,
            received_record_count=received,
            status=status,
            started_at=created_at,
            completed_at=created_at if status == "completed" else None,
            created_at=created_at,
        )
        db.add(batch)
        db.flush()
        self.batch_ids.append(batch.batch_id)
        return batch

    def _create_job(
        self,
        db,
        batch,
        *,
        attempt,
        status,
        queued_at,
        failure_code=None,
        failure_summary=None,
    ):
        job = IngestionJob(
            batch_id=batch.batch_id,
            attempt_no=attempt,
            status=status,
            queued_at=queued_at,
            started_at=queued_at + timedelta(minutes=1),
            completed_at=queued_at + timedelta(minutes=3),
            records_read_count=10,
            records_written_count=8 if status == "failed" else 9,
            failure_code=failure_code,
            failure_summary=failure_summary,
        )
        db.add(job)
        db.flush()
        return job.ingestion_job_id

    def _create_log(self, db, job_id, *, severity, event_code, message, occurred_at):
        db.add(
            JobLog(
                ingestion_job_id=job_id,
                severity=severity,
                event_code=event_code,
                message=message,
                context={"fixture": True, "detail": message},
                occurred_at=occurred_at,
            )
        )

    def _create_check(self, db, *, code, check_type, severity, version=1):
        check = QualityCheck(
            asset_id=self.target_asset.asset_id,
            check_code=code,
            name=f"Monitoring fixture {code}",
            check_type=check_type,
            severity=severity,
            version=version,
            rule_definition={"fixture": True},
        )
        db.add(check)
        db.flush()
        self.quality_check_ids.append(check.quality_check_id)
        return check

    def _create_result(
        self,
        db,
        batch,
        check,
        *,
        evaluation_key,
        outcome,
        observed,
        expected=None,
    ):
        db.add(
            QualityResult(
                batch_id=batch.batch_id,
                quality_check_id=check.quality_check_id,
                evaluation_key=evaluation_key,
                outcome=outcome,
                observed_value=observed,
                expected_value=expected or {},
                details="Monitoring integration fixture.",
                evaluated_at=self.now,
            )
        )

    def _create_reconciliation_result(self, db, batch):
        check = self._create_check(
            db,
            code=RECONCILIATION_CHECK_CODE,
            check_type="consistency",
            severity="high",
        )
        self._create_result(
            db,
            batch,
            check,
            evaluation_key=RECONCILIATION_EVALUATION_KEY,
            outcome="warning",
            observed={
                "expected_record_count": 10,
                "received_record_count": 9,
                "missing_record_count": 1,
                "missing_percentage": "10",
                "duplicate_record_count": 2,
                "volume_change_percentage": "1.5",
                "anomalies": [
                    {
                        "code": "MISSING_RECORDS",
                        "description": "One record is missing.",
                        "severity": "medium",
                    }
                ],
            },
        )

    def _create_quality_results(self, db, batch):
        self.freshness_check = self._create_check(
            db,
            code=FRESHNESS_CHECK_CODE,
            check_type="freshness",
            severity="medium",
        )
        self.quality_check = self._create_check(
            db,
            code=QUALITY_CHECK_CODE,
            check_type="validity",
            severity="high",
        )
        self._create_result(
            db,
            batch,
            self.freshness_check,
            evaluation_key=FRESHNESS_EVALUATION_KEY,
            outcome="warning",
            observed={
                "source_updated_at": (self.now - timedelta(hours=30)).isoformat(),
                "batch_ingestion_at": self.now.isoformat(),
                "delay_hours": 30,
                "state": "delayed",
                "issues": [
                    {
                        "code": "FRESHNESS_DELAYED",
                        "description": "Data is delayed.",
                        "severity": "medium",
                    }
                ],
            },
            expected={
                "warning_threshold_hours": 24,
                "stale_threshold_hours": 72,
            },
        )
        self._create_result(
            db,
            batch,
            self.quality_check,
            evaluation_key=QUALITY_EVALUATION_KEY,
            outcome="passed",
            observed={
                "duplicate_record_count": 0,
                "null_field_count": 0,
                "invalid_value_count": 0,
                "schema_field_count": 9,
                "issues": [],
            },
        )

    def _create_incomplete_quality_result(self, db, batch):
        self._create_result(
            db,
            batch,
            self.freshness_check,
            evaluation_key=FRESHNESS_EVALUATION_KEY,
            outcome="passed",
            observed={
                "source_updated_at": self.now.isoformat(),
                "batch_ingestion_at": self.now.isoformat(),
                "delay_hours": 0,
                "state": "fresh",
                "issues": [],
            },
            expected={
                "warning_threshold_hours": 24,
                "stale_threshold_hours": 72,
            },
        )

    def test_lists_batch_job_and_persisted_evaluation_summaries(self):
        response = self.client.get(
            "/monitoring",
            params={"asset_id": str(self.target_asset_id), "limit": 10},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["total"], 3)
        self.assertEqual(body["summary"]["scope"], "global")
        self.assertIn("succeeded", body["summary"]["job_status_counts"])
        items = {item["batch_id"]: item for item in body["items"]}

        completed = items[str(self.completed_batch_id)]
        self.assertEqual(completed["latest_job"]["ingestion_job_id"], str(self.latest_job_id))
        self.assertEqual(completed["latest_job"]["status"], "succeeded")
        self.assertEqual(completed["missing_record_count"], 1)
        self.assertEqual(completed["source_asset"]["asset_id"], str(self.source_asset_id))
        self.assertEqual(completed["reconciliation"]["duplicate_record_count"], 2)
        self.assertEqual(completed["reconciliation_state"], "available")
        self.assertEqual(completed["quality_validation"]["status"], "warning")
        self.assertEqual(completed["quality_validation_state"], "available")
        db = SessionLocal()
        try:
            result_count = (
                db.query(func.count(QualityResult.quality_result_id))
                .filter(QualityResult.batch_id.in_(self.batch_ids))
                .scalar()
            )
            self.assertEqual(result_count, 4)
        finally:
            db.close()

        partial = items[str(self.partial_batch_id)]
        self.assertEqual(partial["latest_job"]["status"], "failed")
        self.assertIsNone(partial["reconciliation"])
        self.assertEqual(partial["quality_validation_state"], "incomplete")
        self.assertIsNone(partial["quality_validation"])

        pending = items[str(self.pending_batch_id)]
        self.assertIsNone(pending["latest_job"])
        self.assertEqual(pending["quality_validation_state"], "unevaluated")
        self.assertIsNone(pending["quality_validation"])

    def test_search_status_date_asset_and_pagination_filters(self):
        search_response = self.client.get(
            "/monitoring",
            params={
                "search": self.target_asset_name.rsplit(".", 1)[0],
                "asset_id": str(self.target_asset_id),
            },
        )
        self.assertEqual(search_response.status_code, 200)
        self.assertEqual(search_response.json()["total"], 3)

        historical_job_response = self.client.get(
            "/monitoring",
            params={"search": str(self.completed_job_ids)},
        )
        self.assertEqual(historical_job_response.status_code, 200)
        self.assertEqual(historical_job_response.json()["total"], 1)
        self.assertEqual(
            historical_job_response.json()["items"][0]["batch_id"],
            str(self.completed_batch_id),
        )

        filtered_response = self.client.get(
            "/monitoring",
            params={
                "asset_id": str(self.target_asset_id),
                "batch_status": "partial",
                "job_status": "failed",
            },
        )
        self.assertEqual(filtered_response.status_code, 200)
        self.assertEqual(filtered_response.json()["total"], 1)
        self.assertEqual(
            filtered_response.json()["items"][0]["batch_id"],
            str(self.partial_batch_id),
        )

        date_response = self.client.get(
            "/monitoring",
            params={
                "asset_id": str(self.target_asset_id),
                "start_at": (self.now - timedelta(hours=12)).isoformat(),
            },
        )
        self.assertEqual(date_response.status_code, 200)
        self.assertEqual(date_response.json()["total"], 1)

        first_page = self.client.get(
            "/monitoring",
            params={"asset_id": str(self.target_asset_id), "limit": 1, "offset": 0},
        )
        second_page = self.client.get(
            "/monitoring",
            params={"asset_id": str(self.target_asset_id), "limit": 1, "offset": 1},
        )
        self.assertEqual(first_page.status_code, 200)
        self.assertEqual(second_page.status_code, 200)
        self.assertEqual(first_page.json()["total"], 3)
        self.assertEqual(second_page.json()["total"], 3)
        self.assertNotEqual(
            first_page.json()["items"][0]["batch_id"],
            second_page.json()["items"][0]["batch_id"],
        )

    def test_invalid_filters_unavailable_gets_and_existing_logs(self):
        unknown_batch = self.client.get(
            "/monitoring",
            params={"batch_id": str(uuid4())},
        )
        unknown_asset = self.client.get(
            "/monitoring",
            params={"asset_id": str(uuid4())},
        )
        malformed_id = self.client.get("/monitoring", params={"batch_id": "invalid"})
        invalid_status = self.client.get(
            "/monitoring",
            params={"batch_status": "unknown"},
        )
        reversed_dates = self.client.get(
            "/monitoring",
            params={
                "start_at": self.now.isoformat(),
                "end_at": (self.now - timedelta(days=1)).isoformat(),
            },
        )
        mixed_timezone_dates = self.client.get(
            "/monitoring",
            params={
                "start_at": self.now.replace(tzinfo=None).isoformat(),
                "end_at": (self.now + timedelta(days=1)).isoformat(),
            },
        )
        for response in (unknown_batch, unknown_asset):
            self.assertEqual(response.status_code, 404)
        for response in (malformed_id, invalid_status, reversed_dates):
            self.assertEqual(response.status_code, 422)
        self.assertEqual(mixed_timezone_dates.status_code, 200)

        no_reconciliation = self.client.get(
            f"/batches/{self.partial_batch_id}/reconciliation"
        )
        no_quality = self.client.get(
            f"/batches/{self.pending_batch_id}/quality-validation"
        )
        self.assertEqual(no_reconciliation.status_code, 503)
        self.assertEqual(no_quality.status_code, 404)

        logs = self.client.get(
            f"/batches/{self.partial_batch_id}/logs",
            params={"offset": 0, "limit": 10},
        )
        self.assertEqual(logs.status_code, 200)
        self.assertEqual(len(logs.json()), 2)
        self.assertEqual(logs.json()[0]["event_code"], "RETRY_STARTED")
        self.assertTrue(logs.json()[0]["context"]["fixture"])
        unknown_logs = self.client.get(f"/batches/{uuid4()}/logs")
        malformed_logs = self.client.get("/batches/not-a-uuid/logs")
        self.assertEqual(unknown_logs.status_code, 404)
        self.assertEqual(malformed_logs.status_code, 422)
