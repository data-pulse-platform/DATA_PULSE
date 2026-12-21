from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.assets import DataAsset, DataBatch
from app.models.ingestion import IngestionJob
from app.services.retail_ingestion import (
    AssetOwnershipConflictError,
    BatchMetadataConflictError,
    DatabasePersistenceError,
    DatasetValidationError,
    OrderConflictError,
    OwnerNotFoundError,
    batch_metrics,
    ingest_retail_scenario,
    register_asset,
)


router = APIRouter()


class AssetRegistrationRequest(BaseModel):
    asset_type: Literal["source_dataset", "table", "view", "report", "file", "stream"]
    qualified_name: str = Field(min_length=1)
    source_system: str = Field(min_length=1)
    owner_user_id: UUID
    description: str | None = None
    criticality: Literal["low", "medium", "high", "critical"] | None = None
    classification: Literal["public", "internal", "confidential", "restricted"] | None = None


class AssetRegistrationResponse(BaseModel):
    asset_id: UUID
    asset_type: str
    qualified_name: str
    source_system: str
    owner_user_id: UUID
    created: bool


class IngestionRequest(BaseModel):
    scenario: Literal["healthy", "interrupted"]
    owner_user_id: UUID


class IngestionResponse(BaseModel):
    scenario: str
    batch_id: UUID
    batch_key: str
    source_asset_id: UUID
    target_asset_id: UUID
    source_snapshot_key: str
    source_scope_key: str
    status: str
    expected_record_count: int
    received_record_count: int
    missing_record_count: int
    shortfall_percentage: float
    ingestion_job_id: UUID
    attempt_no: int
    job_status: str
    records_read_count: int
    records_written_count: int


class BatchDetailsResponse(BaseModel):
    batch_id: UUID
    target_asset_id: UUID
    source_asset_id: UUID | None
    batch_key: str
    source_snapshot_key: str | None
    source_scope_key: str | None
    expected_record_count: int | None
    received_record_count: int
    missing_record_count: int | None
    shortfall_percentage: float | None
    status: str
    started_at: datetime | None
    completed_at: datetime | None


class IngestionJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ingestion_job_id: UUID
    batch_id: UUID
    attempt_no: int
    status: str
    initiated_by_user_id: UUID | None
    queued_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    records_read_count: int
    records_written_count: int
    failure_code: str | None
    failure_summary: str | None


@router.post("/assets", response_model=AssetRegistrationResponse)
def create_or_reuse_asset(
    request: AssetRegistrationRequest,
    db: Session = Depends(get_db),
):
    try:
        with db.begin():
            asset, created = register_asset(
                db,
                asset_type=request.asset_type,
                qualified_name=request.qualified_name,
                source_system=request.source_system,
                owner_user_id=request.owner_user_id,
                description=request.description,
                criticality=request.criticality,
                classification=request.classification,
            )
            response = AssetRegistrationResponse(
                asset_id=asset.asset_id,
                asset_type=asset.asset_type,
                qualified_name=asset.qualified_name,
                source_system=asset.source_system,
                owner_user_id=asset.owner_user_id,
                created=created,
            )
        return response
    except OwnerNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except AssetOwnershipConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except IntegrityError:
        raise HTTPException(
            status_code=409,
            detail="Asset registration conflicts with an existing asset.",
        ) from None
    except SQLAlchemyError:
        raise HTTPException(
            status_code=503,
            detail="Asset registration failed.",
        ) from None


@router.post("/ingestions", response_model=IngestionResponse, status_code=201)
def trigger_ingestion(
    request: IngestionRequest,
    db: Session = Depends(get_db),
):
    try:
        return ingest_retail_scenario(
            db,
            scenario=request.scenario,
            owner_user_id=request.owner_user_id,
        )
    except OwnerNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except (AssetOwnershipConflictError, BatchMetadataConflictError, OrderConflictError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except DatasetValidationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except DatabasePersistenceError:
        raise HTTPException(
            status_code=503,
            detail="Retail ingestion failed.",
        ) from None
    except SQLAlchemyError:
        raise HTTPException(
            status_code=503,
            detail="Retail ingestion failed.",
        ) from None


@router.get("/batches/{batch_id}", response_model=BatchDetailsResponse)
def get_batch_details(
    batch_id: UUID,
    db: Session = Depends(get_db),
):
    batch = db.query(DataBatch).filter_by(batch_id=batch_id).one_or_none()
    if batch is None:
        raise HTTPException(status_code=404, detail="Batch not found.")

    expected = batch.expected_record_count
    missing, shortfall_value = batch_metrics(
        expected,
        batch.received_record_count,
    )
    shortfall = None if shortfall_value is None else float(shortfall_value)
    return BatchDetailsResponse(
        batch_id=batch.batch_id,
        target_asset_id=batch.target_asset_id,
        source_asset_id=batch.source_asset_id,
        batch_key=batch.batch_key,
        source_snapshot_key=batch.source_snapshot_key,
        source_scope_key=batch.source_scope_key,
        expected_record_count=expected,
        received_record_count=batch.received_record_count,
        missing_record_count=missing,
        shortfall_percentage=shortfall,
        status=batch.status,
        started_at=batch.started_at,
        completed_at=batch.completed_at,
    )


@router.get("/ingestion-jobs", response_model=list[IngestionJobResponse])
def list_ingestion_jobs(
    batch_id: UUID | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    query = db.query(IngestionJob)
    if batch_id is not None:
        query = query.filter_by(batch_id=batch_id)
    return query.order_by(IngestionJob.created_at.desc()).limit(limit).all()
