from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.assets import DataAsset, DataBatch
from app.models.incidents import Incident, IncidentEvidence
from app.models.ingestion import IngestionJob, JobLog


EvidenceSourceType = Literal[
    "job_log",
    "data_batch",
    "quality_result",
    "batch_asset_consumption",
    "lineage_relationship",
]
CreateEvidenceSourceType = Literal["job_log", "data_batch"]


class IngestionLogError(Exception):
    pass


class BatchNotFoundError(IngestionLogError):
    pass


class IncidentNotFoundError(IngestionLogError):
    pass


class JobLogNotFoundError(IngestionLogError):
    pass


class DataBatchEvidenceNotFoundError(IngestionLogError):
    pass


class InvalidEvidenceAssociationError(IngestionLogError):
    pass


def _asset_context(asset: DataAsset | None) -> dict[str, Any] | None:
    if asset is None:
        return None
    return {
        "asset_id": str(asset.asset_id),
        "qualified_name": asset.qualified_name,
        "source_system": asset.source_system,
        "asset_type": asset.asset_type,
    }


def build_ingestion_context(
    batch: DataBatch,
    *,
    attempt_no: int,
    records_read_count: int | None = None,
    records_written_count: int | None = None,
    duration_seconds: float | None = None,
    failure_code: str | None = None,
) -> dict[str, Any]:
    context: dict[str, Any] = {
        "batch_id": str(batch.batch_id),
        "batch_key": batch.batch_key,
        "attempt_no": attempt_no,
        "source": _asset_context(batch.source_asset),
        "target": _asset_context(batch.target_asset),
        "expected_record_count": batch.expected_record_count,
        "received_record_count": batch.received_record_count,
    }
    if records_read_count is not None:
        context["records_read_count"] = records_read_count
    if records_written_count is not None:
        context["records_written_count"] = records_written_count
    if duration_seconds is not None:
        context["duration_seconds"] = duration_seconds
    if failure_code is not None:
        context["failure_code"] = failure_code
    return context


def log_ingestion_event(
    db: Session,
    *,
    job: IngestionJob,
    severity: str,
    event_code: str,
    message: str,
    context: dict[str, Any],
    occurred_at: datetime | None = None,
) -> JobLog:
    occurred_at = occurred_at or datetime.now(timezone.utc)
    log_entry = (
        db.query(JobLog)
        .filter_by(
            ingestion_job_id=job.ingestion_job_id,
            event_code=event_code,
        )
        .one_or_none()
    )
    if log_entry is not None:
        return log_entry

    log_entry = JobLog(
        ingestion_job_id=job.ingestion_job_id,
        severity=severity,
        event_code=event_code,
        message=message,
        context=context,
        occurred_at=occurred_at,
    )
    db.add(log_entry)
    db.flush()
    return log_entry


def create_ingestion_failure_evidence(
    db: Session,
    *,
    batch: DataBatch,
    job: IngestionJob,
    job_log: JobLog,
    failure_code: str,
    failure_summary: str,
    occurred_at: datetime,
) -> Incident:
    title = f"Ingestion failure: {batch.batch_key}"
    incident = (
        db.query(Incident)
        .filter_by(
            batch_id=batch.batch_id,
            category="ingestion_failure",
            title=title,
        )
        .filter(Incident.status.notin_(("resolved", "closed")))
        .one_or_none()
    )
    if incident is None:
        incident = Incident(
            batch_id=batch.batch_id,
            asset_id=batch.target_asset_id,
            category="ingestion_failure",
            severity="high",
            status="open",
            title=title,
            description=f"{failure_code}: {failure_summary}",
            detected_at=occurred_at,
        )
        db.add(incident)
    else:
        incident.severity = "high"
        incident.status = "open"
        incident.description = f"{failure_code}: {failure_summary}"
        incident.detected_at = occurred_at
        incident.resolved_at = None
    db.flush()

    evidence = (
        db.query(IncidentEvidence)
        .filter_by(
            incident_id=incident.incident_id,
            job_log_id=job_log.job_log_id,
        )
        .one_or_none()
    )
    snapshot = {
        "source_type": "job_log",
        "job_log_id": str(job_log.job_log_id),
        "ingestion_job_id": str(job.ingestion_job_id),
        "batch_id": str(batch.batch_id),
        "failure_code": failure_code,
    }
    if evidence is None:
        evidence = IncidentEvidence(
            incident=incident,
            job_log=job_log,
            evidence_role="ingestion_failure",
            relevance_score=Decimal("1"),
            evidence_snapshot=snapshot,
            observed_at=occurred_at,
        )
        db.add(evidence)
    else:
        evidence.evidence_snapshot = snapshot
        evidence.observed_at = occurred_at
    db.flush()
    return incident


def resolve_ingestion_failure_incident(
    db: Session,
    batch: DataBatch,
    resolved_at: datetime,
) -> None:
    title = f"Ingestion failure: {batch.batch_key}"
    incident = (
        db.query(Incident)
        .filter_by(
            batch_id=batch.batch_id,
            category="ingestion_failure",
            title=title,
        )
        .filter(Incident.status.notin_(("resolved", "closed")))
        .one_or_none()
    )
    if incident is not None:
        incident.status = "resolved"
        incident.resolved_at = resolved_at


def get_batch_logs(
    db: Session,
    batch_id: UUID,
    *,
    offset: int = 0,
    limit: int = 100,
) -> list[tuple[JobLog, IngestionJob, DataBatch]]:
    batch_exists = db.query(DataBatch.batch_id).filter_by(batch_id=batch_id).first()
    if batch_exists is None:
        raise BatchNotFoundError("Batch not found.")
    return (
        db.query(JobLog, IngestionJob, DataBatch)
        .join(
            IngestionJob,
            JobLog.ingestion_job_id == IngestionJob.ingestion_job_id,
        )
        .join(DataBatch, IngestionJob.batch_id == DataBatch.batch_id)
        .filter(IngestionJob.batch_id == batch_id)
        .order_by(JobLog.occurred_at.asc(), JobLog.job_log_id.asc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def get_incident_evidence(
    db: Session,
    incident_id: UUID,
    *,
    offset: int = 0,
    limit: int = 100,
) -> list[tuple[IncidentEvidence, EvidenceSourceType, UUID]]:
    incident_exists = (
        db.query(Incident.incident_id)
        .filter_by(incident_id=incident_id)
        .first()
    )
    if incident_exists is None:
        raise IncidentNotFoundError("Incident not found.")

    evidence_records = (
        db.query(IncidentEvidence)
        .filter_by(incident_id=incident_id)
        .order_by(
            IncidentEvidence.observed_at.asc(),
            IncidentEvidence.created_at.asc(),
            IncidentEvidence.evidence_id.asc(),
        )
        .offset(offset)
        .limit(limit)
        .all()
    )
    results = []
    for evidence in evidence_records:
        sources = (
            ("data_batch", evidence.data_batch_id),
            ("job_log", evidence.job_log_id),
            ("quality_result", evidence.quality_result_id),
            ("batch_asset_consumption", evidence.batch_asset_consumption_id),
            ("lineage_relationship", evidence.lineage_relationship_id),
        )
        populated = [(source_type, source_id) for source_type, source_id in sources if source_id]
        if len(populated) != 1:
            raise IngestionLogError(
                "Incident evidence contains an invalid evidence source relationship."
            )
        source_type, source_id = populated[0]
        results.append((evidence, source_type, source_id))
    return results


def create_incident_evidence(
    db: Session,
    *,
    incident_id: UUID,
    source_type: CreateEvidenceSourceType,
    source_id: UUID,
    evidence_role: str,
    relevance_score: Decimal | None,
) -> IncidentEvidence:
    managed_transaction = not db.in_transaction()
    transaction = db.begin() if managed_transaction else None
    try:
        incident = (
            db.query(Incident)
            .filter_by(incident_id=incident_id)
            .one_or_none()
        )
        if incident is None:
            raise IncidentNotFoundError("Incident not found.")

        source_log: JobLog | None = None
        source_batch: DataBatch | None = None
        if source_type == "job_log":
            source_log = (
                db.query(JobLog)
                .filter_by(job_log_id=source_id)
                .one_or_none()
            )
            if source_log is None:
                raise JobLogNotFoundError("Ingestion log not found.")
            source_batch = source_log.ingestion_job.batch
        else:
            source_batch = (
                db.query(DataBatch)
                .filter_by(batch_id=source_id)
                .one_or_none()
            )
            if source_batch is None:
                raise DataBatchEvidenceNotFoundError("Batch evidence source not found.")

        associated_asset_ids = {
            asset_id
            for asset_id in (
                source_batch.source_asset_id,
                source_batch.target_asset_id,
            )
            if asset_id is not None
        }
        incident_matches = (
            incident.batch_id == source_batch.batch_id
            or (
                incident.asset_id is not None
                and incident.asset_id in associated_asset_ids
            )
        )
        if not incident_matches:
            raise InvalidEvidenceAssociationError(
                "Evidence source is not associated with the incident batch or asset."
            )

        source_value = (
            source_log.job_log_id
            if source_log is not None
            else source_batch.batch_id
        )
        existing_query = db.query(IncidentEvidence).filter_by(
            incident_id=incident.incident_id,
        )
        if source_log is not None:
            existing_query = existing_query.filter_by(job_log_id=source_value)
        else:
            existing_query = existing_query.filter_by(data_batch_id=source_value)
        evidence = existing_query.one_or_none()

        snapshot = {
            "source_type": source_type,
            "source_id": str(source_value),
            "batch_id": str(source_batch.batch_id),
            "source_asset_id": (
                str(source_batch.source_asset_id)
                if source_batch.source_asset_id is not None
                else None
            ),
            "target_asset_id": str(source_batch.target_asset_id),
        }
        if evidence is None:
            evidence = IncidentEvidence(
                incident=incident,
                job_log=source_log,
                data_batch=source_batch if source_log is None else None,
                evidence_role=evidence_role,
                relevance_score=relevance_score,
                evidence_snapshot=snapshot,
                observed_at=datetime.now(timezone.utc),
            )
            db.add(evidence)
        else:
            evidence.evidence_role = evidence_role
            evidence.relevance_score = relevance_score
            evidence.evidence_snapshot = snapshot
            evidence.observed_at = datetime.now(timezone.utc)
        db.flush()
        if managed_transaction:
            transaction.commit()
        return evidence
    except IngestionLogError:
        if managed_transaction:
            transaction.rollback()
        raise
    except SQLAlchemyError as error:
        if managed_transaction:
            transaction.rollback()
        raise IngestionLogError("Incident evidence could not be persisted.") from error
