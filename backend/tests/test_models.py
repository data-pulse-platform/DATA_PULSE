import unittest

import app.models as models
from sqlalchemy import delete, inspect, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session, configure_mappers
from sqlalchemy.schema import CreateIndex, CreateTable


EXPECTED_TABLES = {
    "app_user",
    "user_role",
    "data_asset",
    "data_batch",
    "ingestion_job",
    "job_log",
    "asset_run",
    "batch_asset_consumption",
    "lineage_relationship",
    "quality_check",
    "quality_result",
    "incident",
    "incident_evidence",
    "incident_hypothesis",
    "hypothesis_evidence",
    "rca_analysis",
    "rca_analysis_evidence",
    "rca_review_decision",
    "trust_score",
    "governance_review",
    "governance_decision",
    "retail_order",
}


class ModelMetadataTests(unittest.TestCase):
    def test_all_agreed_tables_are_registered(self):
        self.assertEqual(set(models.Base.metadata.tables), EXPECTED_TABLES)

    def test_relationship_mappers_configure(self):
        configure_mappers()

    def test_foreign_keys_resolve_to_registered_tables(self):
        for table in models.Base.metadata.tables.values():
            for foreign_key in table.foreign_keys:
                self.assertIn(foreign_key.column.table, models.Base.metadata.tables.values())
                self.assertEqual(foreign_key.ondelete, "RESTRICT")

    def test_postgresql_table_and_index_ddl_compiles(self):
        dialect = postgresql.dialect()
        for table in models.Base.metadata.sorted_tables:
            str(CreateTable(table).compile(dialect=dialect))
            for index in table.indexes:
                str(CreateIndex(index).compile(dialect=dialect))

    def test_batch_aware_consumption_has_both_required_foreign_keys(self):
        consumption = models.BatchAssetConsumption.__table__
        self.assertFalse(consumption.c.batch_id.nullable)
        self.assertFalse(consumption.c.consumer_run_id.nullable)
        self.assertTrue(
            any(
                constraint.name == "uq_consumption_batch_run"
                for constraint in consumption.constraints
            )
        )

    def test_incident_evidence_requires_exactly_one_source(self):
        evidence = models.IncidentEvidence.__table__
        constraint = next(
            constraint
            for constraint in evidence.constraints
            if constraint.name == "ck_incident_evidence_exactly_one_source"
        )
        self.assertIn("num_nonnulls", str(constraint.sqltext))

    def test_trust_score_is_batch_scoped_and_has_all_components(self):
        trust_score = models.TrustScore.__table__
        self.assertIn("batch_id", trust_score.c)
        self.assertIn("component_scores", trust_score.c)
        constraint = next(
            constraint
            for constraint in trust_score.constraints
            if constraint.name == "ck_trust_score_components_and_average"
        )
        for component in ("freshness", "quality", "lineage", "governance"):
            self.assertIn(component, str(constraint.sqltext))

    def test_governance_decisions_are_append_only(self):
        decision = models.GovernanceDecision.__table__
        self.assertTrue(
            any(
                constraint.name == "uq_governance_decision_sequence"
                for constraint in decision.constraints
            )
        )
        self.assertIn("governance_review_id", decision.c)
        self.assertIn("sequence_no", decision.c)
        mapper = inspect(models.GovernanceDecision)
        state = inspect(models.GovernanceDecision())
        for event_name in ("before_update", "before_delete"):
            listeners = list(getattr(mapper.dispatch, event_name))
            self.assertTrue(listeners)
            with self.assertRaisesRegex(ValueError, "append-only"):
                listeners[0](mapper, None, state)

        with Session() as session:
            with self.assertRaisesRegex(ValueError, "append-only"):
                session.execute(update(models.GovernanceDecision).values(note="changed"))
            with self.assertRaisesRegex(ValueError, "append-only"):
                session.execute(delete(models.GovernanceDecision))

    def test_rca_review_decisions_are_append_only(self):
        decision = models.RCAReviewDecision.__table__
        self.assertTrue(
            any(
                constraint.name == "uq_rca_review_decision_sequence"
                for constraint in decision.constraints
            )
        )
        self.assertIn("hypothesis_id", decision.c)
        self.assertIn("actor_user_id", decision.c)
        mapper = inspect(models.RCAReviewDecision)
        state = inspect(models.RCAReviewDecision())
        for event_name in ("before_update", "before_delete"):
            listeners = list(getattr(mapper.dispatch, event_name))
            self.assertTrue(listeners)
            with self.assertRaisesRegex(ValueError, "append-only"):
                listeners[0](mapper, None, state)

        with Session() as session:
            with self.assertRaisesRegex(ValueError, "append-only"):
                session.execute(update(models.RCAReviewDecision).values(note="changed"))
            with self.assertRaisesRegex(ValueError, "append-only"):
                session.execute(delete(models.RCAReviewDecision))

    def test_rca_analysis_has_separate_per_run_hypotheses_and_evidence(self):
        analysis = models.RCAAnalysis.__table__
        self.assertIn("incident_id", analysis.c)
        self.assertIn("rule_version", analysis.c)
        self.assertIn("conclusion", analysis.c)
        self.assertIn("analysis_id", models.IncidentHypothesis.__table__.c)
        self.assertIn("analysis_id", models.RCAAnalysisEvidence.__table__.c)
        self.assertIn("evidence_id", models.RCAAnalysisEvidence.__table__.c)

    def test_rca_runs_and_evidence_snapshots_are_append_only(self):
        for model in (models.RCAAnalysis, models.RCAAnalysisEvidence):
            mapper = inspect(model)
            state = inspect(model())
            for event_name in ("before_update", "before_delete"):
                listeners = list(getattr(mapper.dispatch, event_name))
                self.assertTrue(listeners)
                with self.assertRaisesRegex(ValueError, "append-only"):
                    listeners[0](mapper, None, state)

        with Session() as session:
            for model in (models.RCAAnalysis, models.RCAAnalysisEvidence):
                with self.assertRaisesRegex(ValueError, "append-only"):
                    session.execute(update(model).values())
                with self.assertRaisesRegex(ValueError, "append-only"):
                    session.execute(delete(model))


if __name__ == "__main__":
    unittest.main()
