from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.trust import (
    TrustAssetNotFoundError,
    TrustReadError,
    get_trust_asset_detail,
    get_trust_summary,
    list_trust_assets,
)


router = APIRouter()

AssetType = Literal["source_dataset", "table", "view", "report", "file", "stream"]
TrustClassification = Literal[
    "high_trust",
    "needs_attention",
    "insufficient_information",
]
DimensionStatus = Literal[
    "passed",
    "warning",
    "failed",
    "unknown",
    "unavailable",
    "available",
]


class TrustOwnerResponse(BaseModel):
    user_id: UUID
    display_name: str
    email: str
    is_active: bool


class TrustEvidenceResponse(BaseModel):
    type: Literal[
        "quality_result",
        "lineage_relationship",
        "asset_owner",
        "governance_review",
        "governance_decision",
    ]
    id: UUID | None
    batch_id: UUID | None
    observed_at: datetime | None
    status: str | None
    summary: str


class TrustDimensionResponse(BaseModel):
    score: float | None
    status: DimensionStatus
    last_evaluated_at: datetime | None
    explanation: str
    evidence: list[TrustEvidenceResponse] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class TrustDimensionsResponse(BaseModel):
    freshness: TrustDimensionResponse
    quality: TrustDimensionResponse
    lineage: TrustDimensionResponse
    governance: TrustDimensionResponse


class TrustSummaryResponse(BaseModel):
    scope: Literal["global"]
    total_assets: int
    evaluated_assets: int
    high_trust_assets: int
    assets_requiring_attention: int
    assets_with_insufficient_information: int
    classification_policy: str


class TrustAssetListItemResponse(BaseModel):
    asset_id: UUID
    asset_type: AssetType
    qualified_name: str
    source_system: str
    description: str | None
    criticality: Literal["low", "medium", "high", "critical"] | None
    asset_classification: Literal[
        "public",
        "internal",
        "confidential",
        "restricted",
    ] | None
    created_at: datetime
    updated_at: datetime
    owner: TrustOwnerResponse
    score: float | None
    trust_classification: TrustClassification
    trust_score_id: UUID | None
    assessment_batch_id: UUID | None
    model_version: str | None
    last_evaluated_at: datetime | None
    dimensions: TrustDimensionsResponse
    missing_information: list[str]
    calculation_explanation: str


class TrustAssetListResponse(BaseModel):
    items: list[TrustAssetListItemResponse]
    total: int
    limit: int
    offset: int


class TrustAssetDetailResponse(TrustAssetListItemResponse):
    pass


@router.get("/trust/summary", response_model=TrustSummaryResponse)
def read_trust_summary(db: Session = Depends(get_db)):
    try:
        return get_trust_summary(db)
    except (TrustReadError, SQLAlchemyError):
        raise HTTPException(
            status_code=503,
            detail="Trust summary could not be retrieved.",
        ) from None


@router.get("/trust/assets", response_model=TrustAssetListResponse)
def read_trust_assets(
    search: str | None = Query(default=None, max_length=200),
    asset_type: AssetType | None = None,
    classification: TrustClassification | None = None,
    freshness_status: Literal[
        "passed",
        "warning",
        "failed",
        "unknown",
        "unavailable",
    ] | None = None,
    quality_status: Literal[
        "passed",
        "warning",
        "failed",
        "unknown",
        "unavailable",
    ] | None = None,
    lineage_status: Literal["available", "unknown", "unavailable"] | None = None,
    governance_status: Literal["available", "unknown", "unavailable"] | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    try:
        return list_trust_assets(
            db,
            search=search,
            asset_type=asset_type,
            trust_classification=classification,
            freshness_status=freshness_status,
            quality_status=quality_status,
            lineage_status=lineage_status,
            governance_status=governance_status,
            limit=limit,
            offset=offset,
        )
    except (TrustReadError, SQLAlchemyError):
        raise HTTPException(
            status_code=503,
            detail="Trust asset inventory could not be retrieved.",
        ) from None


@router.get("/trust/assets/{asset_id}", response_model=TrustAssetDetailResponse)
def read_trust_asset_detail(asset_id: UUID, db: Session = Depends(get_db)):
    try:
        return get_trust_asset_detail(db, asset_id)
    except TrustAssetNotFoundError:
        raise HTTPException(status_code=404, detail="Asset not found.") from None
    except (TrustReadError, SQLAlchemyError):
        raise HTTPException(
            status_code=503,
            detail="Trust asset details could not be retrieved.",
        ) from None
