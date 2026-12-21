from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.ingestion_logs import (
    BatchNotFoundError,
    CreateEvidenceSourceType,
    DataBatchEvidenceNotFoundError,
    IncidentNotFoundError,
    IngestionLogError,
    InvalidEvidenceAssociationError,
    JobLogNotFoundError,
    create_incident_evidence,
    get_batch_logs,
    get_incident_evidence,
)


router = APIRouter()


class AssetReferenceResponse(BaseModel):
    asset_id: UUID
    qualified_name: str
    source_system: str


class BatchIngestionLogResponse(BaseModel):
    job_log_id: UUID
    ingestion_job_id: UUID
    batch_id: UUID
    batch_key: str
    attempt_no: int
    job_status: str
    severity: str
    event_code: str
    message: str
    context: dict[str, Any] | None
    occurred_at: datetime
    created_at: datetime
    expected_record_count: int | None
    records_read_count: int
    records_written_count: int
    source_asset: AssetReferenceResponse | None
    target_asset: AssetReferenceResponse


class IncidentEvidenceResponse(BaseModel):
    evidence_id: UUID
    incident_id: UUID
    source_type: Literal[
        "job_log",
        "data_batch",
        "quality_result",
        "batch_asset_consumption",
        "lineage_relationship",
    ]
    source_id: UUID
    evidence_role: str
    relevance_score: Decimal | None
    evidence_snapshot: dict[str, Any]
    observed_at: datetime
    created_at: datetime


class IncidentEvidenceCreateRequest(BaseModel):
    source_type: CreateEvidenceSourceType
    source_id: UUID
    evidence_role: str = Field(min_length=1, max_length=100)
    relevance_score: Decimal | None = Field(default=None, ge=0, le=1)


def _asset_reference(asset) -> AssetReferenceResponse | None:
    if asset is None:
        return None
    return AssetReferenceResponse(
        asset_id=asset.asset_id,
        qualified_name=asset.qualified_name,
        source_system=asset.source_system,
    )


@router.get(
    "/batches/{batch_id}/logs",
    response_model=list[BatchIngestionLogResponse],
)
def list_batch_ingestion_logs(
    batch_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    try:
        rows = get_batch_logs(db, batch_id, offset=offset, limit=limit)
    except BatchNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None

    return [
        BatchIngestionLogResponse(
            job_log_id=job_log.job_log_id,
            ingestion_job_id=job.ingestion_job_id,
            batch_id=batch.batch_id,
            batch_key=batch.batch_key,
            attempt_no=job.attempt_no,
            job_status=job.status,
            severity=job_log.severity,
            event_code=job_log.event_code,
            message=job_log.message,
            context=job_log.context,
            occurred_at=job_log.occurred_at,
            created_at=job_log.created_at,
            expected_record_count=batch.expected_record_count,
            records_read_count=job.records_read_count,
            records_written_count=job.records_written_count,
            source_asset=_asset_reference(batch.source_asset),
            target_asset=_asset_reference(batch.target_asset),
        )
        for job_log, job, batch in rows
    ]


@router.get(
    "/incidents/{incident_id}/evidence",
    response_model=list[IncidentEvidenceResponse],
)
def list_incident_evidence(
    incident_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    try:
        rows = get_incident_evidence(
            db,
            incident_id,
            offset=offset,
            limit=limit,
        )
    except IncidentNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except IngestionLogError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None

    return [
        IncidentEvidenceResponse(
            evidence_id=evidence.evidence_id,
            incident_id=evidence.incident_id,
            source_type=source_type,
            source_id=source_id,
            evidence_role=evidence.evidence_role,
            relevance_score=evidence.relevance_score,
            evidence_snapshot=evidence.evidence_snapshot,
            observed_at=evidence.observed_at,
            created_at=evidence.created_at,
        )
        for evidence, source_type, source_id in rows
    ]


@router.post(
    "/incidents/{incident_id}/evidence",
    response_model=IncidentEvidenceResponse,
    status_code=status.HTTP_201_CREATED,
)
def attach_incident_evidence(
    incident_id: UUID,
    request: IncidentEvidenceCreateRequest,
    db: Session = Depends(get_db),
):
    try:
        evidence = create_incident_evidence(
            db,
            incident_id=incident_id,
            source_type=request.source_type,
            source_id=request.source_id,
            evidence_role=request.evidence_role,
            relevance_score=request.relevance_score,
        )
    except IncidentNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except (JobLogNotFoundError, DataBatchEvidenceNotFoundError) as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except InvalidEvidenceAssociationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except IngestionLogError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None

    source_id = (
        evidence.job_log_id
        if evidence.job_log_id is not None
        else evidence.data_batch_id
    )
    return IncidentEvidenceResponse(
        evidence_id=evidence.evidence_id,
        incident_id=evidence.incident_id,
        source_type=request.source_type,
        source_id=source_id,
        evidence_role=evidence.evidence_role,
        relevance_score=evidence.relevance_score,
        evidence_snapshot=evidence.evidence_snapshot,
        observed_at=evidence.observed_at,
        created_at=evidence.created_at,
    )
