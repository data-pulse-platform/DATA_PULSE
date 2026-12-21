from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.routers.ingestion import IngestionJobResponse
from app.routers.quality_validation import (
    QualityValidationResponse,
    quality_validation_to_response,
)
from app.routers.reconciliation import (
    ReconciliationResponse,
    reconciliation_to_response,
)
from app.services.monitoring import (
    MonitoringAssetNotFoundError,
    MonitoringBatchNotFoundError,
    MonitoringReadError,
    get_monitoring_data,
    normalize_datetime,
)


router = APIRouter()


class MonitoringAssetResponse(BaseModel):
    asset_id: UUID
    qualified_name: str
    source_system: str
    asset_type: str


class MonitoringSummaryResponse(BaseModel):
    scope: Literal["global"] = "global"
    total_batches: int
    batch_status_counts: dict[str, int]
    total_jobs: int
    job_status_counts: dict[str, int]


class MonitoringBatchItemResponse(BaseModel):
    batch_id: UUID
    batch_key: str
    status: str
    source_asset: MonitoringAssetResponse | None
    target_asset: MonitoringAssetResponse | None
    expected_record_count: int | None
    received_record_count: int
    missing_record_count: int | None
    shortfall_percentage: float | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    latest_job: IngestionJobResponse | None
    reconciliation: ReconciliationResponse | None
    reconciliation_state: Literal["available", "unevaluated"]
    quality_validation: QualityValidationResponse | None
    quality_validation_state: Literal["available", "unevaluated", "incomplete"]


class MonitoringResponse(BaseModel):
    generated_at: datetime
    summary: MonitoringSummaryResponse
    items: list[MonitoringBatchItemResponse]
    total: int
    limit: int
    offset: int


def _asset_response(asset) -> MonitoringAssetResponse | None:
    if asset is None:
        return None
    return MonitoringAssetResponse(
        asset_id=asset.asset_id,
        qualified_name=asset.qualified_name,
        source_system=asset.source_system,
        asset_type=asset.asset_type,
    )


@router.get("/monitoring", response_model=MonitoringResponse)
def get_monitoring(
    search: str | None = Query(default=None, max_length=200),
    batch_id: UUID | None = None,
    asset_id: UUID | None = None,
    batch_status: Literal["pending", "ingesting", "completed", "partial", "failed"] | None = None,
    job_status: Literal[
        "queued", "running", "succeeded", "partial", "failed", "cancelled"
    ] | None = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    normalized_start = normalize_datetime(start_at)
    normalized_end = normalize_datetime(end_at)
    if (
        normalized_start is not None
        and normalized_end is not None
        and normalized_start > normalized_end
    ):
        raise HTTPException(
            status_code=422,
            detail="start_at must be earlier than or equal to end_at.",
        )
    try:
        summary, items, total = get_monitoring_data(
            db,
            search=search,
            batch_id=batch_id,
            asset_id=asset_id,
            batch_status=batch_status,
            job_status=job_status,
            start_at=start_at,
            end_at=end_at,
            limit=limit,
            offset=offset,
        )
    except MonitoringBatchNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except MonitoringAssetNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except MonitoringReadError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None

    response_items = []
    for item in items:
        batch = item.batch
        response_items.append(
            MonitoringBatchItemResponse(
                batch_id=batch.batch_id,
                batch_key=batch.batch_key,
                status=batch.status,
                source_asset=_asset_response(item.source_asset),
                target_asset=_asset_response(item.target_asset),
                expected_record_count=batch.expected_record_count,
                received_record_count=batch.received_record_count,
                missing_record_count=item.missing_record_count,
                shortfall_percentage=item.shortfall_percentage,
                created_at=batch.created_at,
                started_at=batch.started_at,
                completed_at=batch.completed_at,
                latest_job=(
                    IngestionJobResponse.model_validate(item.latest_job)
                    if item.latest_job is not None
                    else None
                ),
                reconciliation=(
                    reconciliation_to_response(item.reconciliation)
                    if item.reconciliation is not None
                    else None
                ),
                reconciliation_state=item.reconciliation_state,
                quality_validation=(
                    quality_validation_to_response(item.quality_validation)
                    if item.quality_validation is not None
                    else None
                ),
                quality_validation_state=item.quality_validation_state,
            )
        )

    return MonitoringResponse(
        generated_at=datetime.now(timezone.utc),
        summary=MonitoringSummaryResponse(**summary),
        items=response_items,
        total=total,
        limit=limit,
        offset=offset,
    )
