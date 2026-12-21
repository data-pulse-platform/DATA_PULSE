from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.routers.quality_validation import (
    QualityValidationResponse,
    _to_response as quality_validation_to_response,
)
from app.routers.reconciliation import (
    ReconciliationResponse,
    reconciliation_to_response,
)
from app.services.assets import (
    AssetNotFoundError,
    AssetReadError,
    get_asset_detail,
    list_assets,
)


router = APIRouter()


class AssetOwnerResponse(BaseModel):
    user_id: UUID
    display_name: str
    email: str


class AssetMetadataResponse(BaseModel):
    asset_id: UUID
    asset_type: Literal["source_dataset", "table", "view", "report", "file", "stream"]
    qualified_name: str
    source_system: str
    description: str | None
    criticality: Literal["low", "medium", "high", "critical"] | None
    classification: Literal["public", "internal", "confidential", "restricted"] | None
    created_at: datetime
    updated_at: datetime
    owner: AssetOwnerResponse


class AssetListItemResponse(AssetMetadataResponse):
    latest_batch_id: UUID | None
    latest_batch_status: Literal["pending", "ingesting", "completed", "partial", "failed"] | None
    latest_batch_created_at: datetime | None


class AssetListResponse(BaseModel):
    items: list[AssetListItemResponse]
    total: int
    limit: int
    offset: int


class AssetBatchResponse(BaseModel):
    batch_id: UUID
    source_asset_id: UUID | None
    target_asset_id: UUID
    asset_role: Literal["source", "target", "source_and_target"]
    batch_key: str
    source_snapshot_key: str | None
    source_scope_key: str | None
    expected_record_count: int | None
    received_record_count: int
    status: Literal["pending", "ingesting", "completed", "partial", "failed"]
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class LatestIngestionJobResponse(BaseModel):
    ingestion_job_id: UUID
    batch_id: UUID
    batch_key: str
    attempt_no: int
    status: Literal["queued", "running", "succeeded", "partial", "failed", "cancelled"]
    queued_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    records_read_count: int
    records_written_count: int
    failure_code: str | None
    failure_summary: str | None


class AssetDetailResponse(AssetMetadataResponse):
    latest_batch_id: UUID | None
    latest_batch_status: Literal["pending", "ingesting", "completed", "partial", "failed"] | None
    latest_batch_created_at: datetime | None
    batches: list[AssetBatchResponse]
    batches_total: int
    batches_limit: int
    batches_offset: int
    latest_ingestion_job: LatestIngestionJobResponse | None
    latest_reconciliation: ReconciliationResponse | None
    latest_quality_validation: QualityValidationResponse | None


@router.get("/assets", response_model=AssetListResponse)
def read_assets(
    search: str | None = Query(default=None, max_length=200),
    asset_type: Literal["source_dataset", "table", "view", "report", "file", "stream"] | None = None,
    source_system: str | None = Query(default=None, min_length=1, max_length=200),
    criticality: Literal["low", "medium", "high", "critical"] | None = None,
    classification: Literal["public", "internal", "confidential", "restricted"] | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    try:
        return list_assets(
            db,
            search=search,
            asset_type=asset_type,
            source_system=source_system,
            criticality=criticality,
            classification=classification,
            limit=limit,
            offset=offset,
        )
    except AssetReadError:
        raise HTTPException(
            status_code=503,
            detail="Asset inventory could not be retrieved.",
        ) from None
    except SQLAlchemyError:
        raise HTTPException(
            status_code=503,
            detail="Asset inventory could not be retrieved.",
        ) from None


@router.get("/assets/{asset_id}", response_model=AssetDetailResponse)
def read_asset_detail(
    asset_id: UUID,
    batch_limit: int = Query(default=10, ge=1, le=100),
    batch_offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    try:
        detail = get_asset_detail(
            db,
            asset_id,
            batch_limit=batch_limit,
            batch_offset=batch_offset,
        )
        reconciliation = detail["latest_reconciliation"]
        if reconciliation is not None:
            detail["latest_reconciliation"] = reconciliation_to_response(reconciliation)
        quality_validation = detail["latest_quality_validation"]
        if quality_validation is not None:
            detail["latest_quality_validation"] = quality_validation_to_response(
                quality_validation
            )
        return detail
    except AssetNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except AssetReadError:
        raise HTTPException(
            status_code=503,
            detail="Asset details could not be retrieved.",
        ) from None
    except SQLAlchemyError:
        raise HTTPException(
            status_code=503,
            detail="Asset details could not be retrieved.",
        ) from None
