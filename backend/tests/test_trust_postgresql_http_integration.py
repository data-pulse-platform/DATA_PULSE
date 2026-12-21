import os
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import SessionLocal, initialize_database
from app.main import app
from app.models.assets import (
    AssetRun,
    BatchAssetConsumption,
    DataAsset,
    DataBatch,
    LineageRelationship,
)
from app.models.governance import GovernanceDecision, GovernanceReview, TrustScore
from app.models.identity import AppUser
from app.models.quality import QualityCheck, QualityResult


@unittest.skipUnless(
    os.getenv("RUN_POSTGRESQL_INTEGRATION") == "1",
    "Set RUN_POSTGRESQL_INTEGRATION=1 to run PostgreSQL integration tests.",
)
class TrustPostgreSQLHTTPIntegrationTests(unittest.TestCase):
    def setUp(self):
        initialize_database()
        self.client_context = TestClient(app)
        self.client = self.client_context.__enter__()
        self.db = SessionLocal()
        self.baseline = self.client.get("/trust/summary").json()

        self.now = datetime.now(timezone.utc)
        self.owner_id = uuid4()
        self.source_asset_id = uuid4()
        self.target_asset_id = uuid4()
        self.batch_id = uuid4()
        self.run_id = uuid4()
        self.consumption_id = uuid4()
        self.review_id = uuid4()
        self.decision_id = uuid4()
        self.trust_score_id = uuid4()
        self.older_trust_score_id = uuid4()
        self.freshness_check_id = uuid4()
        self.quality_check_id = uuid4()
        self.freshness_result_id = uuid4()
        self.quality_result_id = uuid4()
        self.lineage_relationship_id = uuid4()
        self.source_system = f"trust-http-{uuid4()}"
        self.target_name = f"warehouse.trust-{uuid4()}"
        self.owner = AppUser(
            user_id=self.owner_id,
            email=f"trust-http-{uuid4()}@example.test",
            display_name="Trust HTTP Integration Test",
            is_active=True,
        )
        self.source_asset = DataAsset(
            asset_id=self.source_asset_id,
            asset_type="source_dataset",
            qualified_name=f"source.trust-{uuid4()}",
            source_system=self.source_system,
            owner_user_id=self.owner_id,
        )
        self.target_asset = DataAsset(
            asset_id=self.target_asset_id,
            asset_type="table",
            qualified_name=self.target_name,
            source_system=self.source_system,
            description="PostgreSQL trust integration fixture.",
            owner_user_id=self.owner_id,
            criticality="high",
            classification="internal",
        )
        self.batch = DataBatch(
            batch_id=self.batch_id,
            target_asset_id=self.target_asset_id,
            source_asset_id=self.source_asset_id,
            batch_key=f"trust-batch-{uuid4()}",
            status="completed",
            created_at=self.now,
            started_at=self.now - timedelta(minutes=5),
            completed_at=self.now,
        )
        self.freshness_check = QualityCheck(
            quality_check_id=self.freshness_check_id,
            asset_id=self.target_asset_id,
            check_code="freshness-validation-v1",
            name="Data freshness validation",
            check_type="freshness",
            severity="high",
            version=1,
            rule_definition={},
        )
        self.quality_check = QualityCheck(
            quality_check_id=self.quality_check_id,
            asset_id=self.target_asset_id,
            check_code="retail-field-quality-v1",
            name="Retail field quality validation",
            check_type="validity",
            severity="high",
            version=1,
            rule_definition={},
        )
        self.freshness_result = QualityResult(
            quality_result_id=self.freshness_result_id,
            batch_id=self.batch_id,
            quality_check_id=self.freshness_check_id,
            evaluation_key="freshness-validation-v1",
            outcome="failed",
            observed_value={
                "source_updated_at": None,
                "batch_ingestion_at": self.now.isoformat(),
                "delay_hours": None,
                "state": "unknown",
                "issues": [
                    {
                        "code": "SOURCE_UPDATE_TIMESTAMP_MISSING",
                        "description": "Actual source-data update timestamp is unavailable.",
                        "severity": "critical",
                    }
                ],
            },
            expected_value={
                "status": "passed",
                "warning_threshold_hours": 24,
                "stale_threshold_hours": 72,
            },
            details="Source timestamp is unavailable.",
            evaluated_at=self.now,
        )
        self.quality_result = QualityResult(
            quality_result_id=self.quality_result_id,
            batch_id=self.batch_id,
            quality_check_id=self.quality_check_id,
            evaluation_key="retail-field-quality-v1",
            outcome="passed",
            observed_value={
                "duplicate_record_count": 0,
                "null_field_count": 0,
                "invalid_value_count": 0,
                "schema_field_count": 9,
                "issues": [],
            },
            expected_value={
                "status": "passed",
                "expected_schema_fields": [],
                "valid_regions": [],
                "valid_order_statuses": [],
            },
            details="All stored test values passed.",
            evaluated_at=self.now,
        )
        self.trust_score = TrustScore(
            trust_score_id=self.trust_score_id,
            batch_id=self.batch_id,
            score=Decimal("90.00"),
            component_scores={
                "freshness": 90,
                "quality": 90,
                "lineage": 90,
                "governance": 90,
            },
            model_version="integration-test",
            calculated_at=self.now,
        )
        self.older_trust_score = TrustScore(
            trust_score_id=self.older_trust_score_id,
            batch_id=self.batch_id,
            score=Decimal("40.00"),
            component_scores={
                "freshness": 40,
                "quality": 40,
                "lineage": 40,
                "governance": 40,
            },
            model_version="older-integration-test",
            calculated_at=self.now - timedelta(days=1),
        )
        self.lineage_relationship = LineageRelationship(
            lineage_relationship_id=self.lineage_relationship_id,
            upstream_asset_id=self.source_asset_id,
            downstream_asset_id=self.target_asset_id,
            relationship_type="derived_from",
            valid_from=self.now - timedelta(days=1),
            created_by_user_id=self.owner_id,
        )
        self.run = AssetRun(
            asset_run_id=self.run_id,
            asset_id=self.target_asset_id,
            run_key=f"trust-run-{uuid4()}",
            run_kind="scheduled",
            status="succeeded",
        )
        self.consumption = BatchAssetConsumption(
            consumption_id=self.consumption_id,
            batch_id=self.batch_id,
            consumer_run_id=self.run_id,
            consumed_at=self.now,
        )
        self.review = GovernanceReview(
            governance_review_id=self.review_id,
            consumption_id=self.consumption_id,
            requested_by_user_id=self.owner_id,
            assigned_to_user_id=self.owner_id,
            status="resolved",
            reason="Integration evidence record.",
        )
        self.decision = GovernanceDecision(
            governance_decision_id=self.decision_id,
            governance_review_id=self.review_id,
            sequence_no=1,
            actor_user_id=self.owner_id,
            action="approved",
        )

        self.db.add_all(
            [
                self.owner,
                self.source_asset,
                self.target_asset,
                self.batch,
                self.freshness_check,
                self.quality_check,
                self.freshness_result,
                self.quality_result,
                self.trust_score,
                self.older_trust_score,
                self.lineage_relationship,
                self.run,
                self.consumption,
                self.review,
                self.decision,
            ]
        )
        self.db.commit()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        try:
            self.db.connection().execute(
                delete(GovernanceDecision.__table__).where(
                    GovernanceDecision.governance_decision_id == self.decision_id
                )
            )
            self.db.execute(
                delete(GovernanceReview).where(
                    GovernanceReview.governance_review_id == self.review_id
                )
            )
            self.db.execute(
                delete(BatchAssetConsumption).where(
                    BatchAssetConsumption.consumption_id == self.consumption_id
                )
            )
            self.db.execute(
                delete(AssetRun).where(AssetRun.asset_run_id == self.run_id)
            )
            self.db.execute(
                delete(LineageRelationship).where(
                    LineageRelationship.lineage_relationship_id
                    == self.lineage_relationship_id
                )
            )
            self.db.execute(
                delete(QualityResult).where(
                    QualityResult.quality_result_id.in_(
                        [self.freshness_result_id, self.quality_result_id]
                    )
                )
            )
            self.db.execute(
                delete(QualityCheck).where(
                    QualityCheck.quality_check_id.in_(
                        [self.freshness_check_id, self.quality_check_id]
                    )
                )
            )
            self.db.execute(
                delete(TrustScore).where(
                    TrustScore.trust_score_id.in_(
                        [self.trust_score_id, self.older_trust_score_id]
                    )
                )
            )
            self.db.execute(delete(DataBatch).where(DataBatch.batch_id == self.batch_id))
            self.db.execute(
                delete(DataAsset).where(
                    DataAsset.asset_id.in_(
                        [self.source_asset_id, self.target_asset_id]
                    )
                )
            )
            self.db.execute(delete(AppUser).where(AppUser.user_id == self.owner_id))
            self.db.commit()
        finally:
            self.db.close()

    def test_summary_is_global_and_uses_persisted_score_groups(self):
        response = self.client.get("/trust/summary")

        self.assertEqual(response.status_code, 200, response.text)
        summary = response.json()
        self.assertEqual(summary["scope"], "global")
        self.assertEqual(summary["total_assets"], self.baseline["total_assets"] + 2)
        self.assertEqual(summary["evaluated_assets"], self.baseline["evaluated_assets"] + 1)
        self.assertEqual(summary["high_trust_assets"], self.baseline["high_trust_assets"] + 1)
        self.assertEqual(
            summary["assets_with_insufficient_information"],
            self.baseline["assets_with_insufficient_information"] + 1,
        )

    def test_inventory_search_filters_pagination_and_unknown_freshness(self):
        response = self.client.get(
            "/trust/assets",
            params={
                "search": self.source_system,
                "classification": "high_trust",
                "freshness_status": "unknown",
                "quality_status": "passed",
                "lineage_status": "available",
                "governance_status": "available",
                "limit": 1,
                "offset": 0,
            },
        )

        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["total"], 1)
        self.assertEqual(body["items"][0]["asset_id"], str(self.target_asset_id))
        self.assertEqual(body["items"][0]["dimensions"]["freshness"]["status"], "unknown")
        self.assertEqual(body["items"][0]["dimensions"]["freshness"]["score"], 90)
        self.assertEqual(body["items"][0]["dimensions"]["quality"]["status"], "passed")

        unevaluated = self.client.get(
            "/trust/assets",
            params={
                "search": self.source_asset.qualified_name,
                "freshness_status": "unavailable",
                "quality_status": "unavailable",
            },
        )
        self.assertEqual(unevaluated.status_code, 200, unevaluated.text)
        self.assertEqual(unevaluated.json()["total"], 1)
        self.assertEqual(
            unevaluated.json()["items"][0]["dimensions"]["freshness"]["status"],
            "unavailable",
        )
        self.assertEqual(
            unevaluated.json()["items"][0]["trust_classification"],
            "insufficient_information",
        )

        failed_status = self.client.get(
            "/trust/assets",
            params={"search": self.target_name, "freshness_status": "failed"},
        )
        self.assertEqual(failed_status.status_code, 200, failed_status.text)
        self.assertEqual(failed_status.json()["total"], 0)

        first_page = self.client.get(
            "/trust/assets",
            params={"search": self.source_system, "limit": 1, "offset": 0},
        )
        second_page = self.client.get(
            "/trust/assets",
            params={"search": self.source_system, "limit": 1, "offset": 1},
        )
        self.assertEqual(first_page.json()["total"], 2)
        self.assertEqual(second_page.json()["total"], 2)
        self.assertEqual(len(second_page.json()["items"]), 1)
        self.assertNotEqual(
            first_page.json()["items"][0]["asset_id"],
            second_page.json()["items"][0]["asset_id"],
        )

    def test_asset_detail_returns_dimension_evidence_and_unknown_asset_404(self):
        response = self.client.get(f"/trust/assets/{self.target_asset_id}")

        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["score"], 90)
        self.assertEqual(body["trust_classification"], "high_trust")
        self.assertEqual(body["model_version"], "integration-test")
        self.assertEqual(body["dimensions"]["freshness"]["status"], "unknown")
        self.assertEqual(body["dimensions"]["freshness"]["details"]["state"], "unknown")
        self.assertIsNone(
            body["dimensions"]["freshness"]["details"]["source_updated_at"]
        )
        self.assertEqual(body["dimensions"]["quality"]["status"], "passed")
        self.assertEqual(body["dimensions"]["quality"]["details"]["schema_field_count"], 9)
        self.assertTrue(body["dimensions"]["lineage"]["evidence"])
        self.assertTrue(
            any(
                item["type"] == "governance_review"
                for item in body["dimensions"]["governance"]["evidence"]
            )
        )
        self.assertTrue(
            any(
                item["type"] == "governance_decision"
                for item in body["dimensions"]["governance"]["evidence"]
            )
        )
        self.assertIn(
            "The persisted freshness evaluation has no source-update timestamp.",
            body["missing_information"],
        )

        not_found = self.client.get(f"/trust/assets/{uuid4()}")
        self.assertEqual(not_found.status_code, 404)

    def test_invalid_query_parameters_return_422(self):
        for params in (
            {"limit": 0},
            {"classification": "unknown"},
            {"freshness_status": "healthy"},
            {"lineage_status": "passed"},
        ):
            with self.subTest(params=params):
                response = self.client.get("/trust/assets", params=params)
                self.assertEqual(response.status_code, 422)
