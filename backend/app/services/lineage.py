from uuid import UUID

from sqlalchemy import and_, cast, func, or_, String
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.models.assets import DataAsset, LineageRelationship
from app.models.identity import AppUser


class LineageAssetNotFoundError(Exception):
    pass


class LineageReadError(Exception):
    pass


def _asset_details(asset: DataAsset | None, owner: AppUser | None) -> dict | None:
    if asset is None:
        return None
    return {
        "asset_id": asset.asset_id,
        "qualified_name": asset.qualified_name,
        "asset_type": asset.asset_type,
        "source_system": asset.source_system,
        "description": asset.description,
        "criticality": asset.criticality,
        "classification": asset.classification,
        "owner": (
            {
                "user_id": owner.user_id,
                "display_name": owner.display_name,
                "email": owner.email,
            }
            if owner is not None
            else None
        ),
    }


def list_lineage(
    db: Session,
    *,
    asset_id: UUID | None = None,
    direction: str = "both",
    relationship_type: str | None = None,
    include_inactive: bool = False,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    try:
        as_of = db.query(func.now()).scalar()
        if asset_id is not None:
            asset_exists = (
                db.query(DataAsset.asset_id)
                .filter(DataAsset.asset_id == asset_id)
                .first()
            )
            if asset_exists is None:
                raise LineageAssetNotFoundError("Asset not found.")

        upstream_asset = aliased(DataAsset)
        downstream_asset = aliased(DataAsset)
        upstream_owner = aliased(AppUser)
        downstream_owner = aliased(AppUser)

        query = (
            db.query(
                LineageRelationship,
                upstream_asset,
                downstream_asset,
                upstream_owner,
                downstream_owner,
            )
            .outerjoin(
                upstream_asset,
                LineageRelationship.upstream_asset_id == upstream_asset.asset_id,
            )
            .outerjoin(
                downstream_asset,
                LineageRelationship.downstream_asset_id
                == downstream_asset.asset_id,
            )
            .outerjoin(
                upstream_owner,
                upstream_asset.owner_user_id == upstream_owner.user_id,
            )
            .outerjoin(
                downstream_owner,
                downstream_asset.owner_user_id == downstream_owner.user_id,
            )
        )

        filters = []
        if not include_inactive:
            filters.append(
                and_(
                    LineageRelationship.valid_from <= as_of,
                    or_(
                        LineageRelationship.valid_to.is_(None),
                        LineageRelationship.valid_to > as_of,
                    ),
                )
            )
        if relationship_type is not None:
            filters.append(
                LineageRelationship.relationship_type == relationship_type
            )
        if asset_id is not None:
            if direction == "upstream":
                filters.append(LineageRelationship.downstream_asset_id == asset_id)
            elif direction == "downstream":
                filters.append(LineageRelationship.upstream_asset_id == asset_id)
            else:
                filters.append(
                    or_(
                        LineageRelationship.upstream_asset_id == asset_id,
                        LineageRelationship.downstream_asset_id == asset_id,
                    )
                )
        if search and search.strip():
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    upstream_asset.qualified_name.ilike(pattern),
                    upstream_asset.source_system.ilike(pattern),
                    cast(LineageRelationship.upstream_asset_id, String).ilike(pattern),
                    downstream_asset.qualified_name.ilike(pattern),
                    downstream_asset.source_system.ilike(pattern),
                    cast(LineageRelationship.downstream_asset_id, String).ilike(
                        pattern
                    ),
                )
            )

        query = query.filter(*filters)
        total = query.order_by(None).count()
        rows = (
            query.order_by(
                LineageRelationship.valid_from.desc(),
                LineageRelationship.lineage_relationship_id.desc(),
            )
            .offset(offset)
            .limit(limit)
            .all()
        )

        items = []
        for relationship, upstream, downstream, upstream_user, downstream_user in rows:
            items.append(
                {
                    "lineage_relationship_id": relationship.lineage_relationship_id,
                    "upstream_asset_id": relationship.upstream_asset_id,
                    "upstream_asset": _asset_details(upstream, upstream_user),
                    "downstream_asset_id": relationship.downstream_asset_id,
                    "downstream_asset": _asset_details(downstream, downstream_user),
                    "relationship_type": relationship.relationship_type,
                    "created_at": relationship.created_at,
                    "valid_from": relationship.valid_from,
                    "valid_to": relationship.valid_to,
                    "is_active": (
                        relationship.valid_from <= as_of
                        and (
                            relationship.valid_to is None
                            or relationship.valid_to > as_of
                        )
                    ),
                }
            )

        return {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
            "as_of": as_of,
        }
    except LineageAssetNotFoundError:
        raise
    except SQLAlchemyError as error:
        raise LineageReadError("Lineage relationships could not be retrieved.") from error
