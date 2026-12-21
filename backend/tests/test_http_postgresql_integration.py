import os
import unittest
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import delete

from app.database import SessionLocal, initialize_database
from app.main import app
from app.models.assets import DataAsset, DataBatch
from app.models.identity import AppUser
from app.models.incidents import (
    Incident,
    IncidentEvidence,
    IncidentHypothesis,
    HypothesisEvidence,
)
from app.models.ingestion import IngestionJob, JobLog
from app.models.quality import QualityCheck, QualityResult
from app.models.retail import RetailOrder
from app.models.root_cause import (
    RCAAnalysis,
    RCAAnalysisEvidence,
    RCAReviewDecision,
)
from app.services.retail_ingestion import load_scenario_orders

from fastapi.testclient import TestClient


@unittest.skipUnless(
    os.getenv("RUN_POSTGRESQL_INTEGRATION") == "1",
    "Set RUN_POSTGRESQL_INTEGRATION=1 to run PostgreSQL integration tests.",
)
class FastAPIHTTPPostgreSQLIntegrationTests(unittest.TestCase):
    def setUp(self):
        initialize_database()
        self.owner_id = uuid4()
        setup_db = SessionLocal()
        setup_db.add(
            AppUser(
                user_id=self.owner_id,
                email=f"http-integration-{uuid4()}@example.test",
                display_name="HTTP PostgreSQL Integration Test",
                is_active=True,
            )
        )
        setup_db.commit()
        setup_db.close()

        self.client_context = TestClient(app)
        self.client_context.__enter__()
        self.client = self.client_context

    def tearDown(self):
        self.client_context.__exit__(None, None, None)

        db = SessionLocal()
        asset_ids = [
            row[0]
            for row in db.query(DataAsset.asset_id)
            .filter_by(owner_user_id=self.owner_id)
            .all()
        ]
        batch_ids = [
            row[0]
            for row in db.query(DataBatch.batch_id)
            .filter(
                (DataBatch.target_asset_id.in_(asset_ids))
                if asset_ids
                else False
            )
            .all()
        ] if asset_ids else []

        incident_ids = [
            row[0]
            for row in db.query(Incident.incident_id)
            .filter(
                (Incident.batch_id.in_(batch_ids))
                if batch_ids
                else False
            )
            .all()
        ] if batch_ids else []

        analysis_ids = [
            row[0]
            for row in db.query(RCAAnalysis.analysis_id)
            .filter(RCAAnalysis.incident_id.in_(incident_ids))
            .all()
        ] if incident_ids else []

        hypothesis_ids = [
            row[0]
            for row in db.query(IncidentHypothesis.hypothesis_id)
            .filter(IncidentHypothesis.incident_id.in_(incident_ids))
            .all()
        ] if incident_ids else []

        evidence_ids = [
            row[0]
            for row in db.query(IncidentEvidence.evidence_id)
            .filter(IncidentEvidence.incident_id.in_(incident_ids))
            .all()
        ] if incident_ids else []

        job_ids = [
            row[0]
            for row in db.query(IngestionJob.ingestion_job_id)
            .filter(IngestionJob.batch_id.in_(batch_ids))
            .all()
        ] if batch_ids else []

        if hypothesis_ids:
            db.connection().execute(
                delete(RCAReviewDecision.__table__).where(
                    RCAReviewDecision.hypothesis_id.in_(hypothesis_ids)
                )
            )
            db.execute(
                delete(HypothesisEvidence).where(
                    HypothesisEvidence.hypothesis_id.in_(hypothesis_ids)
                )
            )
        if analysis_ids:
            db.connection().execute(
                delete(RCAAnalysisEvidence.__table__).where(
                    RCAAnalysisEvidence.analysis_id.in_(analysis_ids)
                )
            )
        if evidence_ids:
            db.execute(
                delete(HypothesisEvidence).where(
                    HypothesisEvidence.evidence_id.in_(evidence_ids)
                )
            )
            db.execute(
                delete(IncidentEvidence).where(
                    IncidentEvidence.evidence_id.in_(evidence_ids)
                )
            )
        if hypothesis_ids:
            db.execute(
                delete(IncidentHypothesis).where(
                    IncidentHypothesis.hypothesis_id.in_(hypothesis_ids)
                )
            )
        if analysis_ids:
            db.connection().execute(
                delete(RCAAnalysis.__table__).where(
                    RCAAnalysis.analysis_id.in_(analysis_ids)
                )
            )
        if incident_ids:
            db.execute(
                delete(Incident).where(
                    Incident.incident_id.in_(incident_ids)
                )
            )
        if batch_ids:
            db.execute(
                delete(RetailOrder).where(
                    RetailOrder.batch_id.in_(batch_ids)
                )
            )
            db.execute(
                delete(QualityResult).where(
                    QualityResult.batch_id.in_(batch_ids)
                )
            )
        if job_ids:
            db.execute(
                delete(JobLog).where(
                    JobLog.ingestion_job_id.in_(job_ids)
                )
            )
            db.execute(
                delete(IngestionJob).where(
                    IngestionJob.ingestion_job_id.in_(job_ids)
                )
            )
        if batch_ids:
            db.execute(
                delete(DataBatch).where(
                    DataBatch.batch_id.in_(batch_ids)
                )
            )
        if asset_ids:
            db.execute(
                delete(QualityCheck).where(
                    QualityCheck.asset_id.in_(asset_ids)
                )
            )
            db.execute(
                delete(DataAsset).where(
                    DataAsset.asset_id.in_(asset_ids)
                )
            )
        db.execute(
            delete(AppUser).where(
                AppUser.user_id == self.owner_id
            )
        )
        db.commit()
        db.close()

    def _json_orders(self, orders):
        return [
            {
                **order,
                "order_date": (
                    order["order_date"].isoformat()
                    if hasattr(order["order_date"], "isoformat")
                    else order["order_date"]
                ),
                "unit_price": str(order["unit_price"]),
                "total_amount": str(order["total_amount"]),
            }
            for order in orders
        ]

    def test_health_database_assets_and_validation_errors(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "healthy"})

        response = self.client.get("/db-check")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"database": "connected"})

        response = self.client.post(
            "/assets",
            json={
                "asset_type": "table",
                "qualified_name": f"http.integration.asset.{uuid4()}",
                "source_system": "http-integration",
                "owner_user_id": str(self.owner_id),
                "description": "HTTP integration test asset.",
                "criticality": "high",
                "classification": "internal",
            },
        )
        self.assertEqual(response.status_code, 200)
        created = response.json()
        self.assertTrue(created["created"])

        reused = self.client.post(
            "/assets",
            json={
                "asset_type": "table",
                "qualified_name": created["qualified_name"],
                "source_system": "http-integration",
                "owner_user_id": str(self.owner_id),
            },
        )
        self.assertEqual(reused.status_code, 200)
        self.assertFalse(reused.json()["created"])

        unknown_owner = self.client.post(
            "/assets",
            json={
                "asset_type": "table",
                "qualified_name": f"http.unknown.{uuid4()}",
                "source_system": "http-integration",
                "owner_user_id": str(uuid4()),
            },
        )
        self.assertEqual(unknown_owner.status_code, 404)

        unknown_batch_id = uuid4()
        self.assertEqual(
            self.client.get(f"/batches/{unknown_batch_id}").status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/batches/{unknown_batch_id}/reconciliation",
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                f"/batches/{unknown_batch_id}/reconciliation",
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/batches/{unknown_batch_id}/quality-validation",
                json={},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                f"/batches/{unknown_batch_id}/logs",
            ).status_code,
            404,
        )

        unknown_incident_id = uuid4()
        self.assertEqual(
            self.client.get(
                f"/incidents/{unknown_incident_id}/evidence",
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/incidents/{unknown_incident_id}/rca",
            ).status_code,
            404,
        )

        invalid_uuid = self.client.get("/batches/not-a-uuid")
        self.assertEqual(invalid_uuid.status_code, 422)

    def test_healthy_ingestion_reconciliation_quality_logs_and_retry(self):
        ingestion = self.client.post(
            "/ingestions",
            json={
                "scenario": "healthy",
                "owner_user_id": str(self.owner_id),
            },
        )
        self.assertEqual(ingestion.status_code, 201)
        ingested = ingestion.json()
        batch_id = ingested["batch_id"]
        batch_uuid = UUID(batch_id)
        self.assertEqual(ingested["status"], "completed")
        self.assertEqual(ingested["received_record_count"], 3000)
        self.assertEqual(ingested["missing_record_count"], 0)

        batch = self.client.get(f"/batches/{batch_id}")
        self.assertEqual(batch.status_code, 200)
        self.assertEqual(batch.json()["status"], "completed")

        jobs = self.client.get(
            "/ingestion-jobs",
            params={"batch_id": batch_id, "limit": 100},
        )
        self.assertEqual(jobs.status_code, 200)
        self.assertEqual(len(jobs.json()), 1)
        self.assertEqual(jobs.json()[0]["attempt_no"], 1)

        orders = load_scenario_orders("healthy")
        json_orders = self._json_orders(orders)
        reconciliation = self.client.post(
            f"/batches/{batch_id}/reconciliation",
            json={"incoming_records": [
                {"order_id": order["order_id"]}
                for order in json_orders
            ]},
        )
        self.assertEqual(reconciliation.status_code, 200)
        reconciliation_json = reconciliation.json()
        self.assertEqual(reconciliation_json["reconciliation_status"], "passed")
        self.assertEqual(reconciliation_json["missing_record_count"], 0)
        self.assertEqual(reconciliation_json["duplicate_record_count"], 0)

        stored_reconciliation = self.client.get(
            f"/batches/{batch_id}/reconciliation",
        )
        self.assertEqual(stored_reconciliation.status_code, 200)
        self.assertEqual(
            stored_reconciliation.json()["reconciliation_status"],
            "passed",
        )

        now = datetime.now(timezone.utc)
        quality = self.client.post(
            f"/batches/{batch_id}/quality-validation",
            json={
                "source_updated_at": (
                    now - timedelta(hours=23)
                ).isoformat(),
                "evaluated_at": now.isoformat(),
                "warning_threshold_hours": 24,
                "stale_threshold_hours": 72,
                "incoming_records": json_orders,
            },
        )
        self.assertEqual(quality.status_code, 200)
        quality_json = quality.json()
        self.assertEqual(quality_json["status"], "passed")
        self.assertEqual(quality_json["freshness"]["state"], "fresh")
        self.assertEqual(quality_json["field_quality"]["status"], "passed")

        stored_quality = self.client.get(
            f"/batches/{batch_id}/quality-validation",
        )
        self.assertEqual(stored_quality.status_code, 200)
        self.assertEqual(stored_quality.json()["status"], "passed")

        logs = self.client.get(
            f"/batches/{batch_id}/logs",
            params={"offset": 0, "limit": 100},
        )
        self.assertEqual(logs.status_code, 200)
        event_codes = [log["event_code"] for log in logs.json()]
        self.assertIn("INGESTION_STARTED", event_codes)
        self.assertIn("INGESTION_COMPLETED", event_codes)

        db = SessionLocal()
        incident_count = (
            db.query(Incident)
            .filter_by(batch_id=batch_uuid)
            .count()
        )
        db.close()
        self.assertEqual(incident_count, 0)

        retry = self.client.post(
            "/ingestions",
            json={
                "scenario": "healthy",
                "owner_user_id": str(self.owner_id),
            },
        )
        self.assertEqual(retry.status_code, 201)
        retry_json = retry.json()
        self.assertEqual(retry_json["attempt_no"], 2)
        self.assertEqual(retry_json["records_read_count"], 3000)
        self.assertEqual(retry_json["records_written_count"], 0)

        jobs = self.client.get(
            "/ingestion-jobs",
            params={"batch_id": batch_id, "limit": 100},
        )
        self.assertEqual(jobs.status_code, 200)
        self.assertEqual(
            {job["attempt_no"] for job in jobs.json()},
            {1, 2},
        )

        db = SessionLocal()
        order_count = (
            db.query(RetailOrder)
            .filter_by(batch_id=batch_uuid)
            .count()
        )
        db.close()
        self.assertEqual(order_count, 3000)

    def test_interrupted_ingestion_reconciliation_quality_evidence_and_rca(self):
        ingestion = self.client.post(
            "/ingestions",
            json={
                "scenario": "interrupted",
                "owner_user_id": str(self.owner_id),
            },
        )
        self.assertEqual(ingestion.status_code, 201)
        ingested = ingestion.json()
        batch_id = ingested["batch_id"]
        batch_uuid = UUID(batch_id)
        self.assertEqual(ingested["status"], "partial")
        self.assertEqual(ingested["received_record_count"], 3000)
        self.assertEqual(ingested["missing_record_count"], 7000)

        orders = load_scenario_orders("interrupted")
        json_orders = self._json_orders(orders)
        reconciliation_records = [
            {"order_id": order["order_id"]}
            for order in json_orders
        ]
        reconciliation_records.append(
            {"order_id": reconciliation_records[0]["order_id"]}
        )
        reconciliation = self.client.post(
            f"/batches/{batch_id}/reconciliation",
            json={"incoming_records": reconciliation_records},
        )
        self.assertEqual(reconciliation.status_code, 200)
        reconciliation_json = reconciliation.json()
        self.assertEqual(reconciliation_json["reconciliation_status"], "failed")
        self.assertEqual(reconciliation_json["missing_record_count"], 7000)
        self.assertEqual(reconciliation_json["duplicate_record_count"], 1)
        self.assertGreater(len(reconciliation_json["anomalies"]), 0)

        stale_records = [
            {
                **json_orders[index],
                "customer_id": (
                    None
                    if index < 2
                    else json_orders[index]["customer_id"]
                ),
                "region": (
                    "North"
                    if index == 0
                    else json_orders[index]["region"]
                ),
                "order_status": (
                    "lost"
                    if index == 0
                    else json_orders[index]["order_status"]
                ),
            }
            for index in range(len(json_orders))
        ]
        stale_records.append(dict(stale_records[0]))
        now = datetime.now(timezone.utc)
        quality = self.client.post(
            f"/batches/{batch_id}/quality-validation",
            json={
                "source_updated_at": (
                    now - timedelta(hours=72)
                ).isoformat(),
                "evaluated_at": now.isoformat(),
                "warning_threshold_hours": 24,
                "stale_threshold_hours": 72,
                "incoming_records": stale_records,
                "schema_fields": [
                    "order_id",
                    "customer_id",
                    "product_id",
                    "order_date",
                    "quantity",
                    "unit_price",
                    "region",
                    "unexpected_field",
                ],
            },
        )
        self.assertEqual(quality.status_code, 200)
        quality_json = quality.json()
        self.assertEqual(quality_json["status"], "failed")
        self.assertEqual(quality_json["freshness"]["state"], "stale")
        self.assertEqual(
            quality_json["field_quality"]["duplicate_record_count"],
            1,
        )
        self.assertGreater(
            quality_json["field_quality"]["null_field_count"],
            0,
        )
        self.assertGreater(
            quality_json["field_quality"]["invalid_value_count"],
            0,
        )
        self.assertGreater(
            quality_json["field_quality"]["schema_field_count"],
            0,
        )

        logs = self.client.get(
            f"/batches/{batch_id}/logs",
            params={"offset": 0, "limit": 100},
        )
        self.assertEqual(logs.status_code, 200)
        event_codes = [log["event_code"] for log in logs.json()]
        self.assertIn("INGESTION_STARTED", event_codes)
        self.assertIn("INGESTION_COMPLETED", event_codes)

        db = SessionLocal()
        incidents = (
            db.query(Incident)
            .filter_by(batch_id=batch_uuid)
            .all()
        )
        incident_ids = [incident.incident_id for incident in incidents]
        log_ids = [
            row[0]
            for row in (
                db.query(JobLog.job_log_id)
                .join(IngestionJob)
                .filter(IngestionJob.batch_id == batch_uuid)
                .all()
            )
        ]
        db.close()
        self.assertGreater(len(incident_ids), 0)
        incident_id = incident_ids[0]

        evidence = self.client.get(
            f"/incidents/{incident_id}/evidence",
            params={"offset": 0, "limit": 100},
        )
        self.assertEqual(evidence.status_code, 200)
        self.assertGreater(len(evidence.json()), 0)

        attach_batch = self.client.post(
            f"/incidents/{incident_id}/evidence",
            json={
                "source_type": "data_batch",
                "source_id": batch_id,
                "evidence_role": "http_integration_batch",
                "relevance_score": "0.9000",
            },
        )
        self.assertEqual(attach_batch.status_code, 201)
        first_evidence_id = attach_batch.json()["evidence_id"]

        attach_batch_repeat = self.client.post(
            f"/incidents/{incident_id}/evidence",
            json={
                "source_type": "data_batch",
                "source_id": batch_id,
                "evidence_role": "http_integration_batch",
                "relevance_score": "0.9000",
            },
        )
        self.assertEqual(attach_batch_repeat.status_code, 201)
        self.assertEqual(
            attach_batch_repeat.json()["evidence_id"],
            first_evidence_id,
        )

        if log_ids:
            attach_log = self.client.post(
                f"/incidents/{incident_id}/evidence",
                json={
                    "source_type": "job_log",
                    "source_id": str(log_ids[0]),
                    "evidence_role": "http_integration_log",
                    "relevance_score": "0.8000",
                },
            )
            self.assertEqual(attach_log.status_code, 201)

        rca = self.client.post(f"/incidents/{incident_id}/rca")
        self.assertEqual(rca.status_code, 201)
        rca_json = rca.json()
        analysis_id = rca_json["analysis_id"]
        self.assertEqual(rca_json["sequence_no"], 1)
        self.assertIn(
            rca_json["conclusion"],
            {"identified", "inconclusive"},
        )

        latest = self.client.get(f"/incidents/{incident_id}/rca")
        self.assertEqual(latest.status_code, 200)
        self.assertEqual(latest.json()["analysis_id"], analysis_id)

        history = self.client.get(
            f"/incidents/{incident_id}/rca/analyses",
            params={"offset": 0, "limit": 100},
        )
        self.assertEqual(history.status_code, 200)
        self.assertEqual(
            [item["sequence_no"] for item in history.json()],
            [1],
        )

        analysis_evidence = self.client.get(
            f"/rca/analyses/{analysis_id}/evidence",
            params={"offset": 0, "limit": 100},
        )
        self.assertEqual(analysis_evidence.status_code, 200)

        repeat_rca = self.client.post(f"/incidents/{incident_id}/rca")
        self.assertEqual(repeat_rca.status_code, 201)
        repeat_json = repeat_rca.json()
        repeat_analysis_id = repeat_json["analysis_id"]
        self.assertNotEqual(repeat_analysis_id, analysis_id)
        self.assertEqual(repeat_json["sequence_no"], 2)

        history = self.client.get(
            f"/incidents/{incident_id}/rca/analyses",
            params={"offset": 0, "limit": 100},
        )
        self.assertEqual(history.status_code, 200)
        self.assertEqual(
            [item["sequence_no"] for item in history.json()],
            [2, 1],
        )

        if rca_json["findings"]:
            hypothesis_id = rca_json["findings"][0]["hypothesis_id"]
            accepted = self.client.post(
                f"/rca/analyses/{analysis_id}/hypotheses/{hypothesis_id}/reviews",
                json={
                    "reviewer_user_id": str(self.owner_id),
                    "action": "accepted",
                    "note": None,
                },
            )
            self.assertEqual(accepted.status_code, 201)

            invalid_rejected = self.client.post(
                f"/rca/analyses/{analysis_id}/hypotheses/{hypothesis_id}/reviews",
                json={
                    "reviewer_user_id": str(self.owner_id),
                    "action": "rejected",
                    "note": "",
                },
            )
            self.assertEqual(invalid_rejected.status_code, 422)

            rejected = self.client.post(
                f"/rca/analyses/{analysis_id}/hypotheses/{hypothesis_id}/reviews",
                json={
                    "reviewer_user_id": str(self.owner_id),
                    "action": "rejected",
                    "note": "HTTP integration review.",
                },
            )
            self.assertEqual(rejected.status_code, 201)

            reviews = self.client.get(
                f"/rca/analyses/{analysis_id}/hypotheses/{hypothesis_id}/reviews",
                params={"offset": 0, "limit": 100},
            )
            self.assertEqual(reviews.status_code, 200)
            self.assertEqual(len(reviews.json()), 2)


if __name__ == "__main__":
    unittest.main()
