import unittest
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from app.models.assets import DataBatch
from app.models.incidents import IncidentEvidence
from app.models.ingestion import IngestionJob, JobLog
from app.models.quality import QualityCheck, QualityResult
from app.services.root_cause_analysis import (
    CONFIDENCE_CAP,
    MINIMUM_EVIDENCE_STRENGTH,
    WEIGHT_QUALITY_FAILURE,
    EvidenceContext,
    _confidence,
    _identify_candidates,
    _normalized_signals,
    _rank_supported_candidates,
    confidence_label,
)


def _evidence_context(source_type, source_object, batch_id=None):
    evidence = IncidentEvidence(
        evidence_id=uuid4(),
        observed_at=datetime.now(timezone.utc),
        evidence_snapshot={},
        evidence_role="test",
    )
    source_id = (
        source_object.batch_id
        if source_type == "data_batch"
        else source_object.quality_result_id
        if source_type == "quality_result"
        else source_object[0].job_log_id
    )
    return EvidenceContext(
        evidence=evidence,
        source_type=source_type,
        source_id=source_id,
        source_object=source_object,
        batch_id=batch_id,
    )


def _quality_context(check_code, observed_value, outcome="failed", batch_id=None):
    batch_id = batch_id or uuid4()
    check = QualityCheck(
        quality_check_id=uuid4(),
        asset_id=uuid4(),
        check_code=check_code,
        name="RCA test quality check",
        check_type="completeness",
        severity="high",
        version=1,
        rule_definition={},
    )
    result = QualityResult(
        quality_result_id=uuid4(),
        batch_id=batch_id,
        quality_check=check,
        evaluation_key=f"test-{uuid4()}",
        outcome=outcome,
        observed_value=observed_value,
        expected_value={},
        details="RCA unit test",
        evaluated_at=datetime.now(timezone.utc),
    )
    return _evidence_context("quality_result", result, batch_id)


class RootCauseRuleTests(unittest.TestCase):
    def test_reconciliation_anomalies_create_only_evidence_backed_candidates(self):
        context = _quality_context(
            "record-reconciliation",
            {
                "missing_record_count": 4,
                "duplicate_record_count": 2,
                "anomalies": [
                    {"code": "SIGNIFICANT_VOLUME_DROP"},
                ],
            },
        )

        candidates = _identify_candidates([context])

        self.assertEqual(
            set(candidates),
            {
                "INCOMPLETE_DATA_TRANSFER",
                "DUPLICATE_RECORDS",
                "UNEXPECTED_VOLUME_CHANGE",
            },
        )
        for candidate in candidates.values():
            supporting = [
                signal
                for signal in _normalized_signals(candidate)
                if signal.stance == "supports"
            ]
            self.assertTrue(supporting)
            self.assertTrue(all(signal.evidence_id == context.evidence.evidence_id for signal in supporting))

    def test_duplicate_observation_from_two_checks_is_scored_once_per_batch(self):
        batch_id = uuid4()
        reconciliation = _quality_context(
            "record-reconciliation",
            {"duplicate_record_count": 3, "missing_record_count": 0, "anomalies": []},
            batch_id=batch_id,
        )
        field_quality = _quality_context(
            "retail-field-quality-v1",
            {
                "duplicate_record_count": 3,
                "null_field_count": 0,
                "invalid_value_count": 0,
                "schema_field_count": 0,
                "issues": [{"code": "DUPLICATE_RECORDS"}],
            },
            batch_id=batch_id,
        )

        candidate = _identify_candidates([reconciliation, field_quality])["DUPLICATE_RECORDS"]

        self.assertEqual(
            _confidence(candidate),
            (WEIGHT_QUALITY_FAILURE / (WEIGHT_QUALITY_FAILURE + Decimal("0.2500"))).quantize(
                Decimal("0.0001")
            ),
        )
        self.assertEqual(
            len([s for s in _normalized_signals(candidate) if s.stance == "supports"]),
            2,
        )

    def test_contradictory_evidence_lowers_evidence_strength(self):
        batch_id = uuid4()
        batch = DataBatch(
            batch_id=batch_id,
            expected_record_count=100,
            received_record_count=80,
            status="partial",
        )
        batch_context = _evidence_context("data_batch", batch, batch_id)
        passing_reconciliation = _quality_context(
            "record-reconciliation",
            {
                "missing_record_count": 0,
                "duplicate_record_count": 0,
                "anomalies": [],
            },
            outcome="passed",
            batch_id=batch_id,
        )

        candidate = _identify_candidates(
            [batch_context, passing_reconciliation]
        )["INCOMPLETE_DATA_TRANSFER"]

        self.assertLess(_confidence(candidate), Decimal("0.6500"))
        self.assertTrue(any(
            signal.stance == "contradicts"
            for signal in _normalized_signals(candidate)
        ))

    def test_passing_reconciliation_with_small_shortfall_is_not_a_contradiction(self):
        context = _quality_context(
            "record-reconciliation",
            {
                "expected_record_count": 100,
                "received_record_count": 99,
                "missing_record_count": 1,
                "missing_percentage": "1",
                "duplicate_record_count": 0,
                "anomalies": [],
            },
            outcome="passed",
        )

        candidate = _identify_candidates([context])["INCOMPLETE_DATA_TRANSFER"]
        normalized = _normalized_signals(candidate)

        self.assertEqual(len(normalized), 1)
        self.assertEqual(normalized[0].stance, "supports")

    def test_passing_checks_without_support_do_not_create_hypotheses(self):
        context = _quality_context(
            "freshness-validation-v1",
            {"state": "fresh", "issues": []},
            outcome="passed",
        )

        self.assertEqual(_identify_candidates([context]), {})

    def test_failed_ingestion_maps_known_error_code_to_specific_cause(self):
        batch_id = uuid4()
        job = IngestionJob(
            ingestion_job_id=uuid4(),
            batch_id=batch_id,
            attempt_no=1,
            status="failed",
            failure_code="ORDER_CONFLICT",
        )
        log_entry = JobLog(
            job_log_id=uuid4(),
            event_code="INGESTION_FAILED",
            severity="error",
            message="Conflict",
            context={"failure_code": "ORDER_CONFLICT"},
            occurred_at=datetime.now(timezone.utc),
        )
        context = _evidence_context("job_log", (log_entry, job), batch_id)

        candidates = _identify_candidates([context])

        self.assertEqual(set(candidates), {"CONFLICTING_RETRY_DATA"})
        self.assertTrue(
            all(
                signal.stance == "supports"
                for signal in _normalized_signals(candidates["CONFLICTING_RETRY_DATA"])
            )
        )

    def test_freshness_state_produces_separate_stale_and_delayed_causes(self):
        stale = _quality_context(
            "freshness-validation-v1",
            {
                "state": "stale",
                "issues": [{"code": "STALE_DATA"}],
            },
        )
        delayed = _quality_context(
            "freshness-validation-v1",
            {
                "state": "delayed",
                "issues": [{"code": "DELAYED_DATA"}],
            },
        )

        self.assertEqual(
            set(_identify_candidates([stale])),
            {"STALE_SOURCE_DATA"},
        )
        self.assertEqual(
            set(_identify_candidates([delayed])),
            {"DELAYED_SOURCE_UPDATE"},
        )

    def test_confidence_labels_have_documented_boundaries_and_cap(self):
        self.assertEqual(confidence_label(Decimal("0.5000")), "low")
        self.assertEqual(confidence_label(Decimal("0.6000")), "medium")
        self.assertEqual(confidence_label(Decimal("0.7500")), "high")
        self.assertEqual(CONFIDENCE_CAP, Decimal("0.9500"))
        self.assertEqual(MINIMUM_EVIDENCE_STRENGTH, Decimal("0.4500"))

    def test_insufficiently_supported_candidate_is_not_ranked(self):
        incomplete_batch = DataBatch(
            batch_id=uuid4(),
            expected_record_count=100,
            received_record_count=80,
            status="partial",
        )
        contexts = [
            _evidence_context("data_batch", incomplete_batch, incomplete_batch.batch_id),
            _quality_context(
                "record-reconciliation",
                {
                    "missing_record_count": 0,
                    "duplicate_record_count": 0,
                    "anomalies": [],
                },
                outcome="passed",
                batch_id=uuid4(),
            ),
            _quality_context(
                "record-reconciliation",
                {
                    "missing_record_count": 0,
                    "duplicate_record_count": 0,
                    "anomalies": [],
                },
                outcome="passed",
                batch_id=uuid4(),
            ),
        ]

        candidates = _identify_candidates(contexts)

        self.assertLess(
            _confidence(candidates["INCOMPLETE_DATA_TRANSFER"]),
            MINIMUM_EVIDENCE_STRENGTH,
        )
        self.assertEqual(_rank_supported_candidates(candidates), [])


if __name__ == "__main__":
    unittest.main()
