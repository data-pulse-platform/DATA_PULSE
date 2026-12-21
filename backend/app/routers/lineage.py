from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.lineage import (
    LineageAssetNotFoundError,
    LineageReadError,
    list_lineage,
)


router = APIRouter()

RelationshipType = Literal[
    "derived_from",
    "copied_from",
    "joins_with",
    "references",
]


class LineageOwnerResponse(BaseModel):
    user_id: UUID
    display_name: str
    email: str


class LineageAssetResponse(BaseModel):
    asset_id: UUID
    qualified_name: str
    asset_type: str
    source_system: str
    description: str | None
    criticality: str | None
    classification: str | None
    owner: LineageOwnerResponse | None


class LineageRelationshipResponse(BaseModel):
    lineage_relationship_id: UUID
    upstream_asset_id: UUID
    upstream_asset: LineageAssetResponse | None
    downstream_asset_id: UUID
    downstream_asset: LineageAssetResponse | None
    relationship_type: RelationshipType
    created_at: datetime
    valid_from: datetime
    valid_to: datetime | None
    is_active: bool


class LineageResponse(BaseModel):
    items: list[LineageRelationshipResponse]
    total: int
    limit: int
    offset: int
    as_of: datetime


@router.get("/lineage", response_model=LineageResponse)
def read_lineage(
    asset_id: UUID | None = None,
    direction: Literal["upstream", "downstream", "both"] = "both",
    relationship_type: RelationshipType | None = None,
    include_inactive: bool = False,
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    if asset_id is None and direction != "both":
        raise HTTPException(
            status_code=422,
            detail="A specific direction requires an asset_id filter.",
        )
    try:
        return list_lineage(
            db,
            asset_id=asset_id,
            direction=direction,
            relationship_type=relationship_type,
            include_inactive=include_inactive,
            search=search,
            limit=limit,
            offset=offset,
        )
    except LineageAssetNotFoundError:
        raise HTTPException(status_code=404, detail="Asset not found.") from None
    except (LineageReadError, SQLAlchemyError):
        raise HTTPException(
            status_code=503,
            detail="Lineage relationships could not be retrieved.",
        ) from None
