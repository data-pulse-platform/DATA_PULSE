import os
import unittest
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import delete

from app.database import SessionLocal, initialize_database
from app.models.assets import DataAsset, DataBatch
from app.models.identity import AppUser
from app.models.incidents import Incident, IncidentEvidence, IncidentHypothesis, HypothesisEvidence
from app.models.ingestion import IngestionJob, JobLog
from app.models.quality import QualityCheck, QualityResult
from app.models.root_cause import RCAAnalysis, RCAAnalysisEvidence, RCAReviewDecision
from app.routers.root_cause_analysis import (
    RCAReviewRequest,
    get_latest_incident_rca as get_latest_incident_rca_endpoint,
    get_rca_analysis as get_rca_analysis_endpoint,
    list_incident_rca_analyses as list_incident_rca_analyses_endpoint,
    list_rca_analysis_evidence as list_rca_analysis_evidence_endpoint,
    list_rca_hypothesis_reviews as list_rca_hypothesis_reviews_endpoint,
    record_rca_review as record_rca_review_endpoint,
    run_incident_rca as run_incident_rca_endpoint,
)
from app.services.root_cause_analysis import (
    AnalysisNotFoundError,
    IncidentNotFoundError,
    ReviewerNotFoundError,
    get_analysis_report,
    get_latest_analysis,
    list_analysis_evidence,
    list_hypothesis_reviews,
    list_incident_analyses,
    run_root_cause_analysis,
    submit_review_decision,
)


@unittest.skipUnless(
    os.getenv("RUN_POSTGRESQL_INTEGRATION") == "1",
    "Set RUN_POSTGRESQL_INTEGRATION=1 to run PostgreSQL integration tests.",
)
class RootCauseAnalysisPostgreSQLIntegrationTests(unittest.TestCase):
    def setUp(self):
        initialize_database()
        self.db = SessionLocal()
        self.owner_id = uuid4()
        self.asset_id = uuid4()
        self.db.add_all([
            AppUser(
                user_id=self.owner_id,
                email=f"module10-integration-{uuid4()}@example.test",
                display_name="Module 10 Integration Test",
                is_active=True,
            ),
            DataAsset(
                asset_id=self.asset_id,
                asset_type="table",
                qualified_name=f"module10.integration.{uuid4()}",
                source_system="module10-test",
                owner_user_id=self.owner_id,
            ),
        ])
        self.db.commit()

    def tearDown(self):
        incident_ids = [
            row[0]
            for row in self.db.query(Incident.incident_id)
            .filter(Incident.asset_id == self.asset_id)
            .all()
        ]
        analysis_ids = [
            row[0]
            for row in self.db.query(RCAAnalysis.analysis_id)
            .filter(RCAAnalysis.incident_id.in_(incident_ids))
            .all()
        ] if incident_ids else []
        hypothesis_ids = [
            row[0]
            for row in self.db.query(IncidentHypothesis.hypothesis_id)
            .filter(IncidentHypothesis.incident_id.in_(incident_ids))
            .all()
        ] if incident_ids else []
        evidence_ids = [
            row[0]
            for row in self.db.query(IncidentEvidence.evidence_id)
            .filter(IncidentEvidence.incident_id.in_(incident_ids))
            .all()
        ] if incident_ids else []
        batch_ids = [
            row[0]
            for row in self.db.query(DataBatch.batch_id)
            .filter(DataBatch.target_asset_id == self.asset_id)
            .all()
        ]
        job_ids = [
            row[0]
            for row in self.db.query(IngestionJob.ingestion_job_id)
            .filter(IngestionJob.batch_id.in_(batch_ids))
            .all()
        ] if batch_ids else []

        if hypothesis_ids:
            self.db.connection().execute(
                delete(RCAReviewDecision.__table__).where(
                    RCAReviewDecision.hypothesis_id.in_(hypothesis_ids)
                )
            )
            self.db.execute(delete(HypothesisEvidence).where(
                HypothesisEvidence.hypothesis_id.in_(hypothesis_ids)
            ))
        if analysis_ids:
            self.db.connection().execute(
                delete(RCAAnalysisEvidence.__table__).where(
                    RCAAnalysisEvidence.analysis_id.in_(analysis_ids)
                )
            )
        if evidence_ids:
            self.db.execute(delete(HypothesisEvidence).where(
                HypothesisEvidence.evidence_id.in_(evidence_ids)
            ))
            self.db.execute(delete(IncidentEvidence).where(
                IncidentEvidence.evidence_id.in_(evidence_ids)
            ))
        if hypothesis_ids:
            self.db.execute(delete(IncidentHypothesis).where(
                IncidentHypothesis.hypothesis_id.in_(hypothesis_ids)
            ))
        if analysis_ids:
            self.db.connection().execute(
                delete(RCAAnalysis.__table__).where(
                    RCAAnalysis.analysis_id.in_(analysis_ids)
                )
            )
        if incident_ids:
            self.db.execute(delete(Incident).where(
                Incident.incident_id.in_(incident_ids)
            ))
        if batch_ids:
            self.db.execute(delete(QualityResult).where(
                QualityResult.batch_id.in_(batch_ids)
            ))
        if job_ids:
            self.db.execute(delete(JobLog).where(
                JobLog.ingestion_job_id.in_(job_ids)
            ))
            self.db.execute(delete(IngestionJob).where(
                IngestionJob.ingestion_job_id.in_(job_ids)
            ))
        if batch_ids:
            self.db.execute(delete(DataBatch).where(
                DataBatch.batch_id.in_(batch_ids)
            ))
        self.db.execute(delete(QualityCheck).where(
            QualityCheck.asset_id == self.asset_id
        ))
        self.db.execute(delete(DataAsset).where(
            DataAsset.asset_id == self.asset_id
        ))
        self.db.execute(delete(AppUser).where(
            AppUser.user_id == self.owner_id
        ))
        self.db.commit()
        self.db.close()

    def _create_incident(self, *, expected=100, received=60, batch_status="partial"):
        batch = DataBatch(
            batch_id=uuid4(),
            target_asset_id=self.asset_id,
            batch_key=f"module10-batch-{uuid4()}",
            expected_record_count=expected,
            received_record_count=received,
            status=batch_status,
            started_at=datetime.now(timezone.utc),
            completed_at=datetime.now(timezone.utc),
        )
        incident = Incident(
            incident_id=uuid4(),
            batch_id=batch.batch_id,
            asset_id=self.asset_id,
            category="record_shortfall",
            severity="high",
            status="open",
            title=f"Module 10 integration incident {uuid4()}",
            description="Isolated PostgreSQL RCA integration record.",
            detected_at=datetime.now(timezone.utc),
        )
        self.db.add_all([batch, incident])
        self.db.flush()
        return batch, incident

    def test_analysis_history_evidence_and_reviews_persist_in_postgresql(self):
        batch, incident = self._create_incident()
        check = QualityCheck(
            quality_check_id=uuid4(),
            asset_id=self.asset_id,
            check_code="record-reconciliation",
            name="RCA integration reconciliation",
            check_type="completeness",
            severity="high",
            version=1,
            rule_definition={},
        )
        quality_result = QualityResult(
            quality_result_id=uuid4(),
            batch_id=batch.batch_id,
            quality_check_id=check.quality_check_id,
            evaluation_key="record-reconciliation-v1",
            outcome="failed",
            observed_value={
                "expected_record_count": 100,
                "received_record_count": 60,
                "missing_record_count": 40,
                "missing_percentage": "40",
                "duplicate_record_count": 2,
                "volume_change_percentage": "-40",
                "anomalies": [
                    {"code": "MISSING_RECORDS"},
                    {"code": "DUPLICATE_RECORDS"},
                    {"code": "SIGNIFICANT_VOLUME_DROP"},
                ],
            },
            expected_value={},
            details="Integration shortfall and anomaly.",
            evaluated_at=datetime.now(timezone.utc),
        )
        job = IngestionJob(
            ingestion_job_id=uuid4(),
            batch_id=batch.batch_id,
            attempt_no=1,
            status="failed",
            failure_code="DATABASE_WRITE_FAILED",
            failure_summary="Isolated destination write failure.",
        )
        log_entry = JobLog(
            job_log_id=uuid4(),
            ingestion_job_id=job.ingestion_job_id,
            severity="error",
            event_code="INGESTION_FAILED",
            message="Isolated destination write failure.",
            context={"failure_code": "DATABASE_WRITE_FAILED"},
            occurred_at=datetime.now(timezone.utc),
        )
        self.db.add_all([check, quality_result, job, log_entry])
        self.db.commit()

        first_analysis_id = run_root_cause_analysis(self.db, incident.incident_id)
        first_report = get_analysis_report(self.db, first_analysis_id)
        first_api_report = get_rca_analysis_endpoint(first_analysis_id, self.db)
        self.assertEqual(first_api_report.sequence_no, 1)
        self.assertTrue(first_api_report.findings)
        self.assertIn("not a probability", first_api_report.confidence_interpretation)
        first_causes = {item.hypothesis.cause_code for item in first_report.findings}
        self.assertEqual(
            first_causes,
            {
                "INCOMPLETE_DATA_TRANSFER",
                "DUPLICATE_RECORDS",
                "UNEXPECTED_VOLUME_CHANGE",
                "DESTINATION_WRITE_FAILURE",
            },
        )
        self.assertTrue(all(
            item.evidence_links
            and any(link.stance == "supports" for link, _, _ in item.evidence_links)
            for item in first_report.findings
        ))
        first_evidence = list_analysis_evidence(self.db, first_analysis_id)
        self.assertEqual(len(first_evidence), 3)
        self.assertEqual(
            len(list_rca_analysis_evidence_endpoint(
                first_analysis_id,
                offset=0,
                limit=100,
                db=self.db,
            )),
            3,
        )
        self.assertEqual(
            {(item.source_type, item.source_id) for item in first_evidence},
            {
                ("data_batch", batch.batch_id),
                ("quality_result", quality_result.quality_result_id),
                ("job_log", log_entry.job_log_id),
            },
        )

        self.db.commit()
        second_api_report = run_incident_rca_endpoint(incident.incident_id, self.db)
        second_analysis_id = second_api_report.analysis_id
        self.assertNotEqual(first_analysis_id, second_analysis_id)
        self.assertEqual(
            get_latest_incident_rca_endpoint(incident.incident_id, self.db).analysis_id,
            second_analysis_id,
        )
        self.assertEqual(
            [item.sequence_no for item in list_incident_rca_analyses_endpoint(
                incident.incident_id,
                offset=0,
                limit=100,
                db=self.db,
            )],
            [2, 1],
        )
        self.assertEqual(
            {item.analysis_id for item in list_incident_analyses(
                self.db,
                incident.incident_id,
            )},
            {first_analysis_id, second_analysis_id},
        )
        self.assertEqual(
            [item.sequence_no for item in list_incident_analyses(
                self.db,
                incident.incident_id,
            )],
            [2, 1],
        )
        self.assertEqual(
            get_latest_analysis(self.db, incident.incident_id).analysis_id,
            second_analysis_id,
        )
        self.assertEqual(
            self.db.query(IncidentEvidence)
            .filter_by(incident_id=incident.incident_id)
            .count(),
            3,
        )
        self.assertEqual(
            len(list_analysis_evidence(self.db, second_analysis_id)),
            3,
        )

        hypothesis = first_report.findings[0].hypothesis
        first_decision_id = submit_review_decision(
            self.db,
            analysis_id=first_analysis_id,
            hypothesis_id=hypothesis.hypothesis_id,
            reviewer_user_id=self.owner_id,
            action="rejected",
            note="The evidence points to another contributing factor.",
        )
        second_decision_id = submit_review_decision(
            self.db,
            analysis_id=first_analysis_id,
            hypothesis_id=hypothesis.hypothesis_id,
            reviewer_user_id=self.owner_id,
            action="accepted",
            note=None,
        )
        review_history = list_hypothesis_reviews(
            self.db,
            analysis_id=first_analysis_id,
            hypothesis_id=hypothesis.hypothesis_id,
        )
        self.assertEqual(
            [decision.review_decision_id for decision in review_history],
            [first_decision_id, second_decision_id],
        )
        self.assertEqual([decision.sequence_no for decision in review_history], [1, 2])
        self.db.commit()
        api_decision = record_rca_review_endpoint(
            first_analysis_id,
            hypothesis.hypothesis_id,
            RCAReviewRequest(
                reviewer_user_id=self.owner_id,
                action="inconclusive",
                note="A second review found the evidence insufficient.",
            ),
            self.db,
        )
        self.assertEqual(api_decision.sequence_no, 3)
        self.assertEqual(
            [decision.sequence_no for decision in list_rca_hypothesis_reviews_endpoint(
                first_analysis_id,
                hypothesis.hypothesis_id,
                offset=0,
                limit=100,
                db=self.db,
            )],
            [1, 2, 3],
        )
        self.db.commit()
        hypothesis.explanation = "Attempted automated finding rewrite."
        with self.assertRaisesRegex(ValueError, "immutable"):
            self.db.flush()
        self.db.rollback()
        self.db.refresh(hypothesis)
        self.assertEqual(hypothesis.state, "proposed")
        self.assertNotEqual(
            hypothesis.explanation,
            "Attempted automated finding rewrite.",
        )

    def test_inconclusive_analysis_is_persisted_without_hypotheses(self):
        _, incident = self._create_incident(
            expected=10,
            received=10,
            batch_status="completed",
        )
        self.db.commit()

        analysis_id = run_root_cause_analysis(self.db, incident.incident_id)

        analysis = (
            self.db.query(RCAAnalysis)
            .filter_by(analysis_id=analysis_id)
            .one()
        )
        self.assertEqual(analysis.conclusion, "inconclusive")
        self.assertEqual(analysis.evidence_count, 1)
        self.assertEqual(
            self.db.query(IncidentHypothesis)
            .filter_by(analysis_id=analysis_id)
            .count(),
            0,
        )
        self.assertEqual(len(list_analysis_evidence(self.db, analysis_id)), 1)

    def test_weakly_supported_cause_persists_as_inconclusive(self):
        incomplete = DataBatch(
            batch_id=uuid4(),
            target_asset_id=self.asset_id,
            batch_key=f"module10-weak-{uuid4()}",
            expected_record_count=100,
            received_record_count=80,
            status="partial",
        )
        baseline_batches = [
            DataBatch(
                batch_id=uuid4(),
                target_asset_id=self.asset_id,
                batch_key=f"module10-baseline-{uuid4()}",
                expected_record_count=100,
                received_record_count=100,
                status="completed",
            )
            for _ in range(2)
        ]
        incident = Incident(
            incident_id=uuid4(),
            asset_id=self.asset_id,
            category="record_shortfall",
            severity="medium",
            status="open",
            title=f"Module 10 weak evidence incident {uuid4()}",
            description="Asset-scoped incident for evidence-threshold test.",
            detected_at=datetime.now(timezone.utc),
        )
        check = QualityCheck(
            quality_check_id=uuid4(),
            asset_id=self.asset_id,
            check_code="record-reconciliation",
            name="RCA weak evidence reconciliation",
            check_type="completeness",
            severity="high",
            version=1,
            rule_definition={},
        )
        self.db.add_all([incomplete, *baseline_batches, incident, check])
        self.db.flush()
        self.db.add_all([
            QualityResult(
                quality_result_id=uuid4(),
                batch_id=batch.batch_id,
                quality_check_id=check.quality_check_id,
                evaluation_key="record-reconciliation-v1",
                outcome="passed",
                observed_value={
                    "missing_record_count": 0,
                    "duplicate_record_count": 0,
                    "anomalies": [],
                },
                expected_value={},
                details="No reconciliation anomalies.",
                evaluated_at=datetime.now(timezone.utc),
            )
            for batch in baseline_batches
        ])
        self.db.commit()

        analysis_id = run_root_cause_analysis(self.db, incident.incident_id)
        analysis = self.db.query(RCAAnalysis).filter_by(
            analysis_id=analysis_id
        ).one()

        self.assertEqual(analysis.conclusion, "inconclusive")
        self.assertEqual(analysis.evidence_count, 5)
        self.assertEqual(
            self.db.query(IncidentHypothesis)
            .filter_by(analysis_id=analysis_id)
            .count(),
            0,
        )

    def test_invalid_incident_analysis_and_reviewer_references_are_rejected(self):
        with self.assertRaises(IncidentNotFoundError):
            run_root_cause_analysis(self.db, uuid4())
        with self.assertRaises(IncidentNotFoundError):
            get_latest_analysis(self.db, uuid4())

        batch, incident = self._create_incident(
            expected=10,
            received=10,
            batch_status="completed",
        )
        check = QualityCheck(
            quality_check_id=uuid4(),
            asset_id=self.asset_id,
            check_code="retail-field-quality-v1",
            name="RCA integration field quality",
            check_type="validity",
            severity="high",
            version=1,
            rule_definition={},
        )
        self.db.add(check)
        self.db.flush()
        self.db.add(QualityResult(
            quality_result_id=uuid4(),
            batch_id=batch.batch_id,
            quality_check_id=check.quality_check_id,
            evaluation_key="retail-field-quality-v1",
            outcome="warning",
            observed_value={
                "duplicate_record_count": 1,
                "null_field_count": 0,
                "invalid_value_count": 0,
                "schema_field_count": 0,
                "issues": [{"code": "DUPLICATE_RECORDS"}],
            },
            expected_value={},
            details="One duplicate identifier.",
            evaluated_at=datetime.now(timezone.utc),
        ))
        self.db.commit()
        analysis_id = run_root_cause_analysis(self.db, incident.incident_id)
        hypothesis = get_analysis_report(self.db, analysis_id).findings[0].hypothesis

        with self.assertRaises(AnalysisNotFoundError):
            list_analysis_evidence(self.db, uuid4())
        with self.assertRaises(ReviewerNotFoundError):
            submit_review_decision(
                self.db,
                analysis_id=analysis_id,
                hypothesis_id=hypothesis.hypothesis_id,
                reviewer_user_id=uuid4(),
                action="accepted",
                note=None,
            )


if __name__ == "__main__":
    unittest.main()
