import os
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import SessionLocal, initialize_database
from app.main import app
from app.models.assets import DataAsset, DataBatch
from app.models.identity import AppUser
from app.models.ingestion import IngestionJob, JobLog
from app.models.quality import QualityCheck, QualityResult
from app.services.quality_validation import (
    EXPECTED_RETAIL_SCHEMA_FIELDS,
    validate_quality,
)
from app.services.reconciliation import reconcile_batch


@unittest.skipUnless(
    os.getenv("RUN_POSTGRESQL_INTEGRATION") == "1",
    "Set RUN_POSTGRESQL_INTEGRATION=1 to run PostgreSQL integration tests.",
)
class AssetPostgreSQLHTTPIntegrationTests(unittest.TestCase):
    def setUp(self):
        initialize_database()
        self.client_context = TestClient(app)
        self.client = self.client_context.__enter__()
        self.owner_id = uuid4()
        self.asset_ids = []
        self.batch_ids = []
        self.job_ids = []
        self.source_system = f"asset-http-integration-{uuid4()}"

        db = SessionLocal()
        try:
            db.add(
                AppUser(
                    user_id=self.owner_id,
                    email=f"asset-http-integration-{uuid4()}@example.test",
                    display_name="Asset HTTP Integration Test",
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
            if self.batch_ids:
                batch_ids = self.batch_ids
                job_ids = [
                    row[0]
                    for row in db.query(IngestionJob.ingestion_job_id)
                    .filter(IngestionJob.batch_id.in_(batch_ids))
                    .all()
                ]
                if job_ids:
                    db.execute(
                        delete(JobLog).where(JobLog.ingestion_job_id.in_(job_ids))
                    )
                    db.execute(
                        delete(IngestionJob).where(
                            IngestionJob.ingestion_job_id.in_(job_ids)
                        )
                    )
                db.execute(
                    delete(QualityResult).where(QualityResult.batch_id.in_(batch_ids))
                )
                db.execute(
                    delete(DataBatch).where(DataBatch.batch_id.in_(batch_ids))
                )
            if self.asset_ids:
                db.execute(
                    delete(QualityCheck).where(
                        QualityCheck.asset_id.in_(self.asset_ids)
                    )
                )
                db.execute(
                    delete(DataAsset).where(DataAsset.asset_id.in_(self.asset_ids))
                )
            db.execute(delete(AppUser).where(AppUser.user_id == self.owner_id))
            db.commit()
        finally:
            db.close()

    def _create_asset(
        self,
        db,
        qualified_name,
        *,
        criticality,
        classification,
    ):
        asset = DataAsset(
            asset_type="table",
            qualified_name=qualified_name,
            source_system=self.source_system,
            description="Asset HTTP endpoint integration fixture.",
            owner_user_id=self.owner_id,
            criticality=criticality,
            classification=classification,
        )
        db.add(asset)
        db.flush()
        self.asset_ids.append(asset.asset_id)
        return asset

    def _create_batch(self, db, asset, batch_key, created_at, *, source_asset=None):
        batch = DataBatch(
            target_asset_id=asset.asset_id,
            source_asset_id=source_asset.asset_id if source_asset else None,
            batch_key=batch_key,
            expected_record_count=0,
            received_record_count=0,
            status="completed",
            started_at=created_at,
            completed_at=created_at,
            created_at=created_at,
        )
        db.add(batch)
        db.flush()
        self.batch_ids.append(batch.batch_id)
        return batch

    def test_asset_search_pagination_detail_and_unavailable_results(self):
        now = datetime.now(timezone.utc)
        db = SessionLocal()
        try:
            asset_name = f"warehouse.orders.{uuid4()}"
            asset = self._create_asset(
                db,
                asset_name,
                criticality="high",
                classification="internal",
            )
            older_batch = self._create_batch(
                db,
                asset,
                f"asset-older-{uuid4()}",
                now - timedelta(days=1),
            )
            latest_batch = self._create_batch(
                db,
                asset,
                f"asset-latest-{uuid4()}",
                now,
            )
            unprocessed_asset = self._create_asset(
                db,
                f"warehouse.unprocessed.{uuid4()}",
                criticality="low",
                classification="public",
            )
            downstream_asset = self._create_asset(
                db,
                f"warehouse.downstream.{uuid4()}",
                criticality="medium",
                classification="internal",
            )
            source_batch = self._create_batch(
                db,
                downstream_asset,
                f"asset-source-{uuid4()}",
                now - timedelta(days=2),
                source_asset=asset,
            )
            unprocessed_asset_name = unprocessed_asset.qualified_name
            db.add(
                IngestionJob(
                    batch_id=latest_batch.batch_id,
                    attempt_no=1,
                    status="succeeded",
                    queued_at=now,
                    started_at=now,
                    completed_at=now,
                    records_read_count=0,
                    records_written_count=0,
                )
            )
            db.commit()

            old_evaluation_time = now - timedelta(days=1)
            reconcile_batch(db, older_batch.batch_id)
            validate_quality(
                db,
                older_batch.batch_id,
                source_updated_at=old_evaluation_time,
                evaluated_at=old_evaluation_time,
                incoming_records=[],
                schema_fields=EXPECTED_RETAIL_SCHEMA_FIELDS,
            )
            reconcile_batch(db, latest_batch.batch_id)
            validate_quality(
                db,
                latest_batch.batch_id,
                source_updated_at=now,
                evaluated_at=now,
                incoming_records=[],
                schema_fields=EXPECTED_RETAIL_SCHEMA_FIELDS,
            )
            db.commit()
            asset_id = asset.asset_id
            latest_batch_id = latest_batch.batch_id
            older_batch_id = older_batch.batch_id
            unprocessed_asset_id = unprocessed_asset.asset_id
            source_batch_id = source_batch.batch_id
            downstream_asset_id = downstream_asset.asset_id
        finally:
            db.close()

        first_page = self.client.get(
            "/assets",
            params={
                "source_system": self.source_system,
                "limit": 1,
                "offset": 0,
            },
        )
        self.assertEqual(first_page.status_code, 200)
        page_json = first_page.json()
        self.assertEqual(page_json["total"], 3)
        self.assertEqual(len(page_json["items"]), 1)
        self.assertIn("owner", page_json["items"][0])

        second_page = self.client.get(
            "/assets",
            params={
                "source_system": self.source_system,
                "limit": 1,
                "offset": 1,
            },
        )
        self.assertEqual(second_page.status_code, 200)
        self.assertEqual(len(second_page.json()["items"]), 1)

        search_by_name = self.client.get(
            "/assets",
            params={"search": asset_name, "asset_type": "table"},
        )
        self.assertEqual(search_by_name.status_code, 200)
        self.assertEqual(search_by_name.json()["total"], 1)
        listed_asset = search_by_name.json()["items"][0]
        self.assertEqual(listed_asset["qualified_name"], asset_name)
        self.assertEqual(listed_asset["latest_batch_status"], "completed")
        self.assertEqual(listed_asset["criticality"], "high")

        search_by_id = self.client.get(
            "/assets",
            params={"search": str(asset.asset_id)},
        )
        self.assertEqual(search_by_id.status_code, 200)
        self.assertEqual(search_by_id.json()["total"], 1)

        no_matches = self.client.get(
            "/assets",
            params={"search": "no-such-asset-name"},
        )
        self.assertEqual(no_matches.status_code, 200)
        self.assertEqual(no_matches.json()["total"], 0)

        filtered = self.client.get(
            "/assets",
            params={
                "source_system": self.source_system,
                "criticality": "low",
                "classification": "public",
            },
        )
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(filtered.json()["total"], 1)
        self.assertEqual(
            filtered.json()["items"][0]["qualified_name"],
            unprocessed_asset_name,
        )

        detail_response = self.client.get(f"/assets/{asset_id}")
        self.assertEqual(detail_response.status_code, 200)
        detail = detail_response.json()
        self.assertEqual(detail["qualified_name"], asset_name)
        self.assertEqual(detail["owner"]["display_name"], "Asset HTTP Integration Test")
        self.assertEqual(detail["batches_total"], 3)
        self.assertEqual(detail["batches"][0]["batch_id"], str(latest_batch_id))
        self.assertEqual(detail["batches"][2]["batch_id"], str(source_batch_id))
        self.assertEqual(detail["batches"][2]["asset_role"], "source")
        self.assertEqual(
            detail["batches"][2]["target_asset_id"],
            str(downstream_asset_id),
        )
        self.assertEqual(detail["latest_batch_id"], str(latest_batch_id))
        self.assertEqual(
            detail["latest_ingestion_job"]["batch_id"],
            str(latest_batch_id),
        )
        self.assertEqual(detail["latest_reconciliation"]["batch_id"], str(latest_batch_id))
        self.assertEqual(
            detail["latest_quality_validation"]["batch_id"],
            str(latest_batch_id),
        )
        self.assertEqual(detail["latest_quality_validation"]["status"], "passed")
        self.assertEqual(
            detail["latest_quality_validation"]["freshness"]["state"],
            "fresh",
        )

        older_batch_page = self.client.get(
            f"/assets/{asset_id}",
            params={"batch_limit": 1, "batch_offset": 1},
        )
        self.assertEqual(older_batch_page.status_code, 200)
        self.assertEqual(
            older_batch_page.json()["batches"][0]["batch_id"],
            str(older_batch_id),
        )
        source_batch_page = self.client.get(
            f"/assets/{asset_id}",
            params={"batch_limit": 1, "batch_offset": 2},
        )
        self.assertEqual(source_batch_page.status_code, 200)
        self.assertEqual(
            source_batch_page.json()["batches"][0]["asset_role"],
            "source",
        )

        unprocessed_detail = self.client.get(
            f"/assets/{unprocessed_asset_id}"
        )
        self.assertEqual(unprocessed_detail.status_code, 200)
        unprocessed = unprocessed_detail.json()
        self.assertIsNone(unprocessed["latest_batch_id"])
        self.assertEqual(unprocessed["batches"], [])
        self.assertIsNone(unprocessed["latest_ingestion_job"])
        self.assertIsNone(unprocessed["latest_reconciliation"])
        self.assertIsNone(unprocessed["latest_quality_validation"])

        self.assertEqual(self.client.get(f"/assets/{uuid4()}").status_code, 404)
        self.assertEqual(self.client.get("/assets/not-a-uuid").status_code, 422)
        self.assertEqual(
            self.client.get("/assets", params={"limit": 0}).status_code,
            422,
        )


if __name__ == "__main__":
    unittest.main()
