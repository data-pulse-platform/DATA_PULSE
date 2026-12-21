import os
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal, initialize_database
from app.main import app
from app.models.assets import DataAsset, LineageRelationship
from app.models.identity import AppUser


@unittest.skipUnless(
    os.getenv("RUN_POSTGRESQL_INTEGRATION") == "1",
    "Set RUN_POSTGRESQL_INTEGRATION=1 to run PostgreSQL integration tests.",
)
class LineagePostgreSQLHTTPIntegrationTests(unittest.TestCase):
    def setUp(self):
        initialize_database()
        self.client_context = TestClient(app)
        self.client = self.client_context.__enter__()
        self.owner_id = uuid4()
        self.asset_ids = []
        self.relationship_ids = []
        self.source_system = f"lineage-http-integration-{uuid4()}"
        self.now = datetime.now(timezone.utc)

        db = SessionLocal()
        try:
            db.add(
                AppUser(
                    user_id=self.owner_id,
                    email=f"lineage-http-integration-{uuid4()}@example.test",
                    display_name="Lineage HTTP Integration Test",
                    is_active=True,
                )
            )
            db.flush()

            self.upstream = self._create_asset(db, "warehouse.upstream")
            self.middle = self._create_asset(db, "warehouse.middle")
            self.downstream = self._create_asset(db, "warehouse.downstream")
            self.isolated = self._create_asset(db, "warehouse.isolated")

            self.active_relationships = [
                self._create_relationship(
                    db,
                    self.upstream,
                    self.middle,
                    "derived_from",
                    self.now - timedelta(days=2),
                ),
                self._create_relationship(
                    db,
                    self.upstream,
                    self.middle,
                    "copied_from",
                    self.now - timedelta(days=2),
                ),
            ]
            self.future_relationship = self._create_relationship(
                db,
                self.middle,
                self.downstream,
                "references",
                self.now + timedelta(days=2),
                valid_to=self.now + timedelta(days=3),
            )
            self.expired_relationship = self._create_relationship(
                db,
                self.upstream,
                self.downstream,
                "joins_with",
                self.now - timedelta(days=4),
                valid_to=self.now - timedelta(days=2),
            )
            self.upstream_id = self.upstream.asset_id
            self.middle_id = self.middle.asset_id
            self.downstream_id = self.downstream.asset_id
            self.isolated_id = self.isolated.asset_id
            self.upstream_name = self.upstream.qualified_name
            self.middle_name = self.middle.qualified_name
            self.active_relationship_ids = [
                relationship.lineage_relationship_id
                for relationship in self.active_relationships
            ]
            self.future_relationship_id = (
                self.future_relationship.lineage_relationship_id
            )
            self.expired_relationship_id = (
                self.expired_relationship.lineage_relationship_id
            )
            db.commit()
        finally:
            db.close()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)

        db = SessionLocal()
        try:
            if self.relationship_ids:
                db.execute(
                    delete(LineageRelationship).where(
                        LineageRelationship.lineage_relationship_id.in_(
                            self.relationship_ids
                        )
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

    def _create_asset(self, db, qualified_name):
        qualified_name = f"{qualified_name}.{uuid4()}"
        asset = DataAsset(
            asset_type="table",
            qualified_name=qualified_name,
            source_system=self.source_system,
            description="Lineage HTTP integration fixture.",
            owner_user_id=self.owner_id,
            criticality="medium",
            classification="internal",
        )
        db.add(asset)
        db.flush()
        self.asset_ids.append(asset.asset_id)
        return asset

    def _create_relationship(
        self,
        db,
        upstream,
        downstream,
        relationship_type,
        valid_from,
        *,
        valid_to=None,
    ):
        relationship = LineageRelationship(
            upstream_asset_id=upstream.asset_id,
            downstream_asset_id=downstream.asset_id,
            relationship_type=relationship_type,
            valid_from=valid_from,
            valid_to=valid_to,
            created_by_user_id=self.owner_id,
        )
        db.add(relationship)
        db.flush()
        self.relationship_ids.append(relationship.lineage_relationship_id)
        return relationship

    def test_lists_active_relationships_with_direction_and_asset_details(self):
        response = self.client.get(
            "/lineage",
            params={"asset_id": str(self.upstream_id)},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["total"], 2)
        self.assertTrue(all(item["is_active"] for item in body["items"]))

        item = next(
            item
            for item in body["items"]
            if item["relationship_type"] == "derived_from"
        )
        self.assertEqual(
            item["upstream_asset_id"],
            str(self.upstream_id),
        )
        self.assertEqual(
            item["downstream_asset_id"],
            str(self.middle_id),
        )
        self.assertEqual(
            item["upstream_asset"]["qualified_name"],
            self.upstream_name,
        )
        self.assertEqual(
            item["downstream_asset"]["qualified_name"],
            self.middle_name,
        )
        self.assertEqual(
            item["upstream_asset"]["owner"]["user_id"],
            str(self.owner_id),
        )
        self.assertEqual(item["valid_to"], None)
        self.assertIsNotNone(item["created_at"])

    def test_inactive_relationships_are_optional_and_report_actual_state(self):
        default_response = self.client.get(
            "/lineage",
            params={"search": self.source_system},
        )
        self.assertEqual(default_response.json()["total"], 2)

        response = self.client.get(
            "/lineage",
            params={"search": self.source_system, "include_inactive": True},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["total"], 4)
        state_by_id = {
            item["lineage_relationship_id"]: item["is_active"]
            for item in body["items"]
        }
        self.assertTrue(
            state_by_id[str(self.active_relationship_ids[0])]
        )
        self.assertTrue(
            state_by_id[str(self.active_relationship_ids[1])]
        )
        self.assertFalse(
            state_by_id[str(self.future_relationship_id)]
        )
        self.assertFalse(
            state_by_id[str(self.expired_relationship_id)]
        )
        self.assertIn("as_of", body)

    def test_asset_direction_type_search_and_pagination_filters(self):
        upstream_neighbors = self.client.get(
            "/lineage",
            params={
                "asset_id": str(self.middle_id),
                "direction": "upstream",
            },
        )
        self.assertEqual(upstream_neighbors.status_code, 200)
        self.assertEqual(upstream_neighbors.json()["total"], 2)
        self.assertTrue(
            all(
                item["downstream_asset_id"] == str(self.middle_id)
                for item in upstream_neighbors.json()["items"]
            )
        )

        downstream_neighbors = self.client.get(
            "/lineage",
            params={
                "asset_id": str(self.middle_id),
                "direction": "downstream",
                "include_inactive": True,
            },
        )
        self.assertEqual(downstream_neighbors.status_code, 200)
        self.assertEqual(downstream_neighbors.json()["total"], 1)
        self.assertEqual(
            downstream_neighbors.json()["items"][0]["upstream_asset_id"],
            str(self.middle_id),
        )
        self.assertFalse(downstream_neighbors.json()["items"][0]["is_active"])

        both_directions = self.client.get(
            "/lineage",
            params={
                "asset_id": str(self.middle_id),
                "direction": "both",
                "include_inactive": True,
            },
        )
        self.assertEqual(both_directions.json()["total"], 3)

        by_type = self.client.get(
            "/lineage",
            params={
                "search": self.source_system,
                "relationship_type": "copied_from",
            },
        )
        self.assertEqual(by_type.json()["total"], 1)
        self.assertEqual(by_type.json()["items"][0]["relationship_type"], "copied_from")

        by_search = self.client.get(
            "/lineage",
            params={"search": self.upstream_name, "include_inactive": True},
        )
        self.assertEqual(by_search.json()["total"], 3)

        first_page = self.client.get(
            "/lineage",
            params={
                "search": self.source_system,
                "include_inactive": True,
                "limit": 2,
                "offset": 0,
            },
        )
        second_page = self.client.get(
            "/lineage",
            params={
                "search": self.source_system,
                "include_inactive": True,
                "limit": 2,
                "offset": 2,
            },
        )
        self.assertEqual(first_page.json()["total"], 4)
        self.assertEqual(second_page.json()["total"], 4)
        first_ids = {
            item["lineage_relationship_id"] for item in first_page.json()["items"]
        }
        second_ids = {
            item["lineage_relationship_id"] for item in second_page.json()["items"]
        }
        self.assertEqual(len(first_ids), 2)
        self.assertEqual(len(second_ids), 2)
        self.assertTrue(first_ids.isdisjoint(second_ids))

    def test_missing_assets_empty_results_and_invalid_parameters(self):
        empty_result = self.client.get(
            "/lineage",
            params={"asset_id": str(self.isolated_id)},
        )
        self.assertEqual(empty_result.status_code, 200)
        self.assertEqual(empty_result.json()["items"], [])
        self.assertEqual(empty_result.json()["total"], 0)

        self.assertEqual(
            self.client.get("/lineage", params={"asset_id": str(uuid4())}).status_code,
            404,
        )
        self.assertEqual(
            self.client.get("/lineage", params={"asset_id": "not-a-uuid"}).status_code,
            422,
        )
        self.assertEqual(
            self.client.get("/lineage", params={"direction": "sideways"}).status_code,
            422,
        )
        self.assertEqual(
            self.client.get("/lineage", params={"direction": "upstream"}).status_code,
            422,
        )
        self.assertEqual(
            self.client.get(
                "/lineage",
                params={"relationship_type": "invented_type"},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.get("/lineage", params={"limit": 0}).status_code,
            422,
        )

    def test_database_rejects_relationships_with_missing_asset_references(self):
        db = SessionLocal()
        try:
            db.add(
                LineageRelationship(
                    upstream_asset_id=uuid4(),
                    downstream_asset_id=self.middle_id,
                    relationship_type="derived_from",
                    valid_from=self.now - timedelta(days=1),
                    created_by_user_id=self.owner_id,
                )
            )
            with self.assertRaises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()


if __name__ == "__main__":
    unittest.main()
