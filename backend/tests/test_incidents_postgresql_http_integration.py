import os
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete, func

from app.database import SessionLocal, initialize_database
from app.main import app
from app.models.assets import DataAsset, DataBatch
from app.models.identity import AppUser
from app.models.incidents import Incident, IncidentEvidence, IncidentHypothesis, HypothesisEvidence
from app.models.root_cause import RCAAnalysis, RCAAnalysisEvidence, RCAReviewDecision


@unittest.skipUnless(
    os.getenv("RUN_POSTGRESQL_INTEGRATION") == "1",
    "Set RUN_POSTGRESQL_INTEGRATION=1 to run PostgreSQL integration tests.",
)
class IncidentsPostgreSQLHTTPIntegrationTests(unittest.TestCase):
    def setUp(self):
        initialize_database()
        self.client_context = TestClient(app)
        self.client = self.client_context.__enter__()
        self.now = datetime.now(timezone.utc)
        self.owner_id = uuid4()
        self.asset_id = uuid4()
        self.batch_id = uuid4()
        self.incident_id = uuid4()
        self.other_incident_id = uuid4()
        self.analysis_id = uuid4()
        self.hypothesis_id = uuid4()

        self.db = SessionLocal()
        self.summary_before = {
            "total": self.db.query(func.count(Incident.incident_id)).scalar() or 0,
            "open": self.db.query(func.count(Incident.incident_id))
            .filter(Incident.status == "open")
            .scalar()
            or 0,
            "investigating": self.db.query(func.count(Incident.incident_id))
            .filter(Incident.status == "investigating")
            .scalar()
            or 0,
            "critical_or_high": self.db.query(func.count(Incident.incident_id))
            .filter(Incident.severity.in_(("critical", "high")))
            .scalar()
            or 0,
        }
        self.db.add(
            AppUser(
                user_id=self.owner_id,
                email=f"phase6-http-{uuid4()}@example.test",
                display_name="Phase 6 HTTP Integration Test",
                is_active=True,
            )
        )
        self.asset = DataAsset(
            asset_id=self.asset_id,
            asset_type="table",
            qualified_name=f"phase6.incidents.{uuid4()}",
            source_system=f"phase6-{uuid4()}",
            owner_user_id=self.owner_id,
        )
        self.batch = DataBatch(
            batch_id=self.batch_id,
            target_asset_id=self.asset_id,
            batch_key=f"phase6-batch-{uuid4()}",
            expected_record_count=10,
            received_record_count=5,
            status="partial",
            created_at=self.now,
            started_at=self.now,
        )
        self.incident = Incident(
            incident_id=self.incident_id,
            batch_id=self.batch_id,
            asset_id=self.asset_id,
            category="record_shortfall",
            severity="high",
            status="open",
            title=f"Phase 6 shortfall {uuid4()}",
            description="PostgreSQL-backed incident HTTP fixture.",
            detected_at=self.now,
        )
        self.other_incident = Incident(
            incident_id=self.other_incident_id,
            batch_id=self.batch_id,
            category="stale_data",
            severity="critical",
            status="investigating",
            title=f"Phase 6 stale data {uuid4()}",
            description="Second incident for global and filter summaries.",
            detected_at=self.now - timedelta(days=1),
        )
        self.analysis = RCAAnalysis(
            analysis_id=self.analysis_id,
            incident_id=self.incident_id,
            sequence_no=1,
            rule_version="integration-test",
            conclusion="identified",
            summary="Seeded analysis for review HTTP coverage.",
            evidence_count=0,
            created_at=self.now,
        )
        self.hypothesis = IncidentHypothesis(
            hypothesis_id=self.hypothesis_id,
            incident_id=self.incident_id,
            analysis_id=self.analysis_id,
            cause_code="INCOMPLETE_DATA_TRANSFER",
            explanation="The test fixture indicates an incomplete data transfer.",
            confidence=Decimal("0.7000"),
            state="proposed",
            generated_by="human",
        )
        self.evidence = IncidentEvidence(
            evidence_id=uuid4(),
            incident_id=self.incident_id,
            data_batch_id=self.batch_id,
            evidence_role="general",
            relevance_score=Decimal("0.7000"),
            evidence_snapshot={
                "source_type": "data_batch",
                "source_id": str(self.batch_id),
                "batch_key": self.batch.batch_key,
            },
            observed_at=self.now,
        )
        self.db.add_all([
            self.asset,
            self.batch,
            self.incident,
            self.other_incident,
            self.analysis,
            self.hypothesis,
            self.evidence,
        ])
        self.db.commit()

    def tearDown(self):
        incident_ids = [self.incident_id, self.other_incident_id]
        analysis_ids = [
            row[0]
            for row in self.db.query(RCAAnalysis.analysis_id)
            .filter(RCAAnalysis.incident_id.in_(incident_ids))
            .all()
        ]
        hypothesis_ids = [
            row[0]
            for row in self.db.query(IncidentHypothesis.hypothesis_id)
            .filter(IncidentHypothesis.incident_id.in_(incident_ids))
            .all()
        ]
        evidence_ids = [
            row[0]
            for row in self.db.query(IncidentEvidence.evidence_id)
            .filter(IncidentEvidence.incident_id.in_(incident_ids))
            .all()
        ]

        if hypothesis_ids:
            self.db.connection().execute(
                delete(RCAReviewDecision.__table__).where(
                    RCAReviewDecision.hypothesis_id.in_(hypothesis_ids)
                )
            )
            self.db.execute(
                delete(HypothesisEvidence).where(
                    HypothesisEvidence.hypothesis_id.in_(hypothesis_ids)
                )
            )
        if analysis_ids:
            self.db.connection().execute(
                delete(RCAAnalysisEvidence.__table__).where(
                    RCAAnalysisEvidence.analysis_id.in_(analysis_ids)
                )
            )
        if evidence_ids:
            self.db.execute(
                delete(HypothesisEvidence).where(
                    HypothesisEvidence.evidence_id.in_(evidence_ids)
                )
            )
            self.db.execute(
                delete(IncidentEvidence).where(
                    IncidentEvidence.evidence_id.in_(evidence_ids)
                )
            )
        if hypothesis_ids:
            self.db.execute(
                delete(IncidentHypothesis).where(
                    IncidentHypothesis.hypothesis_id.in_(hypothesis_ids)
                )
            )
        if analysis_ids:
            self.db.connection().execute(
                delete(RCAAnalysis.__table__).where(
                    RCAAnalysis.analysis_id.in_(analysis_ids)
                )
            )
        self.db.execute(
            delete(Incident).where(Incident.incident_id.in_(incident_ids))
        )
        self.db.execute(delete(DataBatch).where(DataBatch.batch_id == self.batch_id))
        self.db.execute(delete(DataAsset).where(DataAsset.asset_id == self.asset_id))
        self.db.execute(delete(AppUser).where(AppUser.user_id == self.owner_id))
        self.db.commit()
        self.db.close()
        self.client_context.__exit__(None, None, None)

    def test_incident_list_filters_pagination_and_global_summary(self):
        response = self.client.get(
            "/incidents",
            params={
                "search": self.batch.batch_key,
                "severity": "high",
                "status": "open",
                "category": "record_shortfall",
                "start_at": self.now.isoformat(),
                "end_at": self.now.isoformat(),
                "limit": 1,
                "offset": 0,
            },
        )

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["total"], 1)
        self.assertEqual(len(payload["items"]), 1)
        self.assertEqual(payload["items"][0]["incident_id"], str(self.incident_id))
        self.assertEqual(payload["items"][0]["batch"]["batch_id"], str(self.batch_id))
        self.assertEqual(payload["items"][0]["asset"]["asset_id"], str(self.asset_id))
        self.assertEqual(payload["summary"]["scope"], "global")
        self.assertEqual(
            payload["summary"]["total_incidents"],
            self.summary_before["total"] + 2,
        )
        self.assertEqual(
            payload["summary"]["open_incidents"],
            self.summary_before["open"] + 1,
        )
        self.assertEqual(
            payload["summary"]["investigating_incidents"],
            self.summary_before["investigating"] + 1,
        )
        self.assertEqual(
            payload["summary"]["critical_or_high_incidents"],
            self.summary_before["critical_or_high"] + 2,
        )

        paginated = self.client.get("/incidents", params={"limit": 1, "offset": 1})
        self.assertEqual(paginated.status_code, 200, paginated.text)
        self.assertEqual(
            paginated.json()["total"],
            self.summary_before["total"] + 2,
        )
        self.assertEqual(len(paginated.json()["items"]), 1)

        filtered = self.client.get(
            "/incidents",
            params={
                "search": self.batch.batch_key,
                "severity": "critical",
                "status": "investigating",
            },
        )
        self.assertEqual(filtered.status_code, 200, filtered.text)
        self.assertEqual(
            filtered.json()["items"][0]["incident_id"],
            str(self.other_incident_id),
        )
        self.assertEqual(
            filtered.json()["items"][0]["asset"]["asset_id"],
            str(self.asset_id),
        )

    def test_incident_detail_includes_relations_and_evidence_count(self):
        response = self.client.get(f"/incidents/{self.incident_id}")

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["incident_id"], str(self.incident_id))
        self.assertEqual(payload["category"], "record_shortfall")
        self.assertEqual(payload["batch"]["batch_key"], self.batch.batch_key)
        self.assertEqual(payload["asset"]["qualified_name"], self.asset.qualified_name)
        self.assertEqual(payload["evidence_count"], 1)

        batch_only_incident = self.client.get(f"/incidents/{self.other_incident_id}")
        self.assertEqual(batch_only_incident.status_code, 200, batch_only_incident.text)
        self.assertEqual(
            batch_only_incident.json()["asset"]["asset_id"],
            str(self.asset_id),
        )

        missing = self.client.get(f"/incidents/{uuid4()}")
        self.assertEqual(missing.status_code, 404)
        invalid_uuid = self.client.get("/incidents/not-a-uuid")
        self.assertEqual(invalid_uuid.status_code, 422)

    def test_existing_evidence_and_rca_review_workflows_over_http(self):
        evidence_response = self.client.get(
            f"/incidents/{self.incident_id}/evidence",
            params={"limit": 10, "offset": 0},
        )
        self.assertEqual(evidence_response.status_code, 200, evidence_response.text)
        self.assertEqual(evidence_response.json()[0]["source_type"], "data_batch")
        self.assertEqual(
            evidence_response.json()[0]["evidence_id"],
            str(self.evidence.evidence_id),
        )

        invalid_reject = self.client.post(
            f"/rca/analyses/{self.analysis_id}/hypotheses/{self.hypothesis_id}/reviews",
            json={"reviewer_user_id": str(self.owner_id), "action": "rejected"},
        )
        self.assertEqual(invalid_reject.status_code, 422)

        accepted = self.client.post(
            f"/rca/analyses/{self.analysis_id}/hypotheses/{self.hypothesis_id}/reviews",
            json={
                "reviewer_user_id": str(self.owner_id),
                "action": "accepted",
                "note": "The stored evidence supports this finding.",
            },
        )
        self.assertEqual(accepted.status_code, 201, accepted.text)

        rejected = self.client.post(
            f"/rca/analyses/{self.analysis_id}/hypotheses/{self.hypothesis_id}/reviews",
            json={
                "reviewer_user_id": str(self.owner_id),
                "action": "rejected",
                "note": "A later review found this explanation incomplete.",
            },
        )
        self.assertEqual(rejected.status_code, 201, rejected.text)

        reviews = self.client.get(
            f"/rca/analyses/{self.analysis_id}/hypotheses/{self.hypothesis_id}/reviews"
        )
        self.assertEqual(reviews.status_code, 200, reviews.text)
        self.assertEqual(
            [decision["action"] for decision in reviews.json()],
            ["accepted", "rejected"],
        )
        self.assertEqual(
            [decision["sequence_no"] for decision in reviews.json()],
            [1, 2],
        )
        self.assertEqual(reviews.json()[0]["actor_user_id"], str(self.owner_id))

        invalid_reviewer = self.client.post(
            f"/rca/analyses/{self.analysis_id}/hypotheses/{self.hypothesis_id}/reviews",
            json={
                "reviewer_user_id": str(uuid4()),
                "action": "accepted",
            },
        )
        self.assertEqual(invalid_reviewer.status_code, 404)

    def test_explicit_rca_execution_persists_history_and_evidence_over_http(self):
        response = self.client.post(f"/incidents/{self.incident_id}/rca")

        self.assertEqual(response.status_code, 201, response.text)
        analysis = response.json()
        self.assertEqual(analysis["incident_id"], str(self.incident_id))
        self.assertEqual(analysis["sequence_no"], 2)
        self.assertIn("not a probability", analysis["confidence_interpretation"])

        history = self.client.get(
            f"/incidents/{self.incident_id}/rca/analyses",
            params={"limit": 10, "offset": 0},
        )
        self.assertEqual(history.status_code, 200, history.text)
        self.assertEqual(
            [item["sequence_no"] for item in history.json()],
            [2, 1],
        )

        evidence = self.client.get(
            f"/rca/analyses/{analysis['analysis_id']}/evidence",
            params={"limit": 10, "offset": 0},
        )
        self.assertEqual(evidence.status_code, 200, evidence.text)
        self.assertGreaterEqual(len(evidence.json()), 1)
        self.assertEqual(
            evidence.json()[0]["analysis_id"],
            analysis["analysis_id"],
        )

    def test_invalid_filters_and_date_range_return_422(self):
        invalid_severity = self.client.get(
            "/incidents",
            params={"severity": "urgent"},
        )
        self.assertEqual(invalid_severity.status_code, 422)

        reversed_range = self.client.get(
            "/incidents",
            params={
                "start_at": self.now.isoformat(),
                "end_at": (self.now - timedelta(days=1)).isoformat(),
            },
        )
        self.assertEqual(reversed_range.status_code, 422)
