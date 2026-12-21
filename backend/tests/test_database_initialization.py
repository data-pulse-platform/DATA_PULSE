import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

import app.database as database
import app.main as main
import app.models as models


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


class DatabaseInitializationTests(unittest.TestCase):
    def test_all_models_are_registered_on_database_base(self):
        self.assertIs(models.Base, database.Base)
        self.assertEqual(set(database.Base.metadata.tables), EXPECTED_TABLES)

    def test_initialization_rejects_an_unexpected_database(self):
        unexpected_engine = SimpleNamespace(
            url=SimpleNamespace(database="other_database")
        )
        with (
            patch.object(database, "engine", unexpected_engine),
            patch.object(database.Base.metadata, "create_all") as create_all,
        ):
            with self.assertRaisesRegex(ValueError, "restricted to data_trust_db"):
                database.initialize_database()

        create_all.assert_not_called()

    def test_initialization_calls_create_all_for_expected_database(self):
        expected_engine = SimpleNamespace(
            url=SimpleNamespace(database="data_trust_db")
        )
        with (
            patch.object(database, "engine", expected_engine),
            patch.object(database.Base.metadata, "create_all") as create_all,
        ):
            database.initialize_database()

        create_all.assert_called_once_with(bind=expected_engine, checkfirst=True)


class FastAPILifespanAndEndpointTests(unittest.TestCase):
    def test_module10_rca_routes_are_registered(self):
        paths = main.app.openapi()["paths"]
        self.assertIn("/incidents/{incident_id}/rca", paths)
        self.assertIn("/incidents/{incident_id}/rca/analyses", paths)
        self.assertIn("/rca/analyses/{analysis_id}", paths)
        self.assertIn("/rca/analyses/{analysis_id}/evidence", paths)
        self.assertIn(
            "/rca/analyses/{analysis_id}/hypotheses/{hypothesis_id}/reviews",
            paths,
        )

    def test_lifespan_initializes_database(self):
        with patch.object(main, "initialize_database") as initialize:
            asyncio.run(self._run_lifespan())

        initialize.assert_called_once_with()

    def test_lifespan_hides_initialization_error_details(self):
        with patch.object(
            main,
            "initialize_database",
            side_effect=RuntimeError("postgresql://user:secret@host/db"),
        ):
            with self.assertRaisesRegex(
                RuntimeError, "^Database initialization failed\\.$"
            ) as raised:
                asyncio.run(self._run_lifespan())

        self.assertNotIn("secret", str(raised.exception))

    def test_existing_health_and_database_check_responses(self):
        self.assertEqual(
            main.root(),
            {"message": "Intelligent Data Trust Platform API is running!"},
        )
        self.assertEqual(main.health_check(), {"status": "healthy"})

        with patch.object(main, "test_db_connection"):
            self.assertEqual(main.database_check(), {"database": "connected"})

        with patch.object(
            main,
            "test_db_connection",
            side_effect=RuntimeError("postgresql://user:secret@host/db"),
        ):
            with self.assertRaises(HTTPException) as raised:
                main.database_check()

        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.detail, "Database connection failed")
        self.assertNotIn("secret", raised.exception.detail)

    async def _run_lifespan(self):
        async with main.lifespan(main.app):
            pass


if __name__ == "__main__":
    unittest.main()
