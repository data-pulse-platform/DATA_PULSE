from datetime import datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.reconciliation import (
    BatchNotFoundError,
    ReconciliationError,
    get_reconciliation as get_reconciliation_result,
    reconcile_batch,
)


router = APIRouter()


class ReconciliationAnomalyResponse(BaseModel):
    code: str
    description: str
    severity: str


class ReconciliationRequest(BaseModel):
    incoming_records: list[dict[str, object]] | None = None


class ReconciliationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    reconciliation_status: str
    batch_id: UUID
    batch_key: str
    target_asset_id: UUID
    expected_record_count: int | None
    received_record_count: int
    missing_record_count: int | None
    missing_percentage: Decimal | None
    duplicate_record_count: int
    volume_change_percentage: Decimal | None
    anomalies: list[ReconciliationAnomalyResponse]
    evaluated_at: datetime


@router.post(
    "/batches/{batch_id}/reconciliation",
    response_model=ReconciliationResponse,
)
def run_reconciliation(
    batch_id: UUID,
    request: ReconciliationRequest | None = None,
    db: Session = Depends(get_db),
):
    try:
        incoming_records = (
            request.incoming_records
            if request is not None
            else None
        )
        result = reconcile_batch(db, batch_id, incoming_records)
        return ReconciliationResponse(
            reconciliation_status=result.reconciliation_status,
            batch_id=result.batch_id,
            batch_key=result.batch_key,
            target_asset_id=result.target_asset_id,
            expected_record_count=result.expected_record_count,
            received_record_count=result.received_record_count,
            missing_record_count=result.missing_record_count,
            missing_percentage=result.missing_percentage,
            duplicate_record_count=result.duplicate_record_count,
            volume_change_percentage=result.volume_change_percentage,
            anomalies=[
                ReconciliationAnomalyResponse(
                    code=anomaly.code,
                    description=anomaly.description,
                    severity=anomaly.severity,
                )
                for anomaly in result.anomalies
            ],
            evaluated_at=result.evaluated_at,
        )
    except BatchNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except ReconciliationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None


@router.get(
    "/batches/{batch_id}/reconciliation",
    response_model=ReconciliationResponse,
)
def get_reconciliation(
    batch_id: UUID,
    db: Session = Depends(get_db),
):
    try:
        result = get_reconciliation_result(db, batch_id)
        return ReconciliationResponse(
            reconciliation_status=result.reconciliation_status,
            batch_id=result.batch_id,
            batch_key=result.batch_key,
            target_asset_id=result.target_asset_id,
            expected_record_count=result.expected_record_count,
            received_record_count=result.received_record_count,
            missing_record_count=result.missing_record_count,
            missing_percentage=result.missing_percentage,
            duplicate_record_count=result.duplicate_record_count,
            volume_change_percentage=result.volume_change_percentage,
            anomalies=[
                ReconciliationAnomalyResponse(
                    code=anomaly.code,
                    description=anomaly.description,
                    severity=anomaly.severity,
                )
                for anomaly in result.anomalies
            ],
            evaluated_at=result.evaluated_at,
        )
    except BatchNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except ReconciliationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
