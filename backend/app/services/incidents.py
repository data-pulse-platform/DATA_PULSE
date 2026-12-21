from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import String, cast, func, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.models.assets import DataAsset, DataBatch
from app.models.incidents import Incident, IncidentEvidence


class IncidentNotFoundError(Exception):
    pass


class IncidentReadError(Exception):
    pass


IncidentAsset = aliased(DataAsset)
BatchTargetAsset = aliased(DataAsset)


def _normalize_datetime(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _incident_query(
    db: Session,
    *,
    search: str | None,
    severity: str | None,
    status: str | None,
    category: str | None,
    start_at: datetime | None,
    end_at: datetime | None,
):
    query = (
        db.query(Incident)
        .outerjoin(DataBatch, Incident.batch_id == DataBatch.batch_id)
        .outerjoin(IncidentAsset, Incident.asset_id == IncidentAsset.asset_id)
        .outerjoin(
            BatchTargetAsset,
            DataBatch.target_asset_id == BatchTargetAsset.asset_id,
        )
    )
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Incident.title.ilike(pattern),
                Incident.description.ilike(pattern),
                cast(Incident.incident_id, String).ilike(pattern),
                cast(Incident.batch_id, String).ilike(pattern),
                DataBatch.batch_key.ilike(pattern),
                cast(IncidentAsset.asset_id, String).ilike(pattern),
                IncidentAsset.qualified_name.ilike(pattern),
                IncidentAsset.source_system.ilike(pattern),
                cast(BatchTargetAsset.asset_id, String).ilike(pattern),
                BatchTargetAsset.qualified_name.ilike(pattern),
                BatchTargetAsset.source_system.ilike(pattern),
            )
        )
    if severity is not None:
        query = query.filter(Incident.severity == severity)
    if status is not None:
        query = query.filter(Incident.status == status)
    if category is not None:
        query = query.filter(Incident.category == category)

    start_at = _normalize_datetime(start_at)
    end_at = _normalize_datetime(end_at)
    if start_at is not None:
        query = query.filter(Incident.detected_at >= start_at)
    if end_at is not None:
        query = query.filter(Incident.detected_at <= end_at)
    return query


def _batch_fields(batch: DataBatch | None) -> dict | None:
    if batch is None:
        return None
    return {
        "batch_id": batch.batch_id,
        "batch_key": batch.batch_key,
        "status": batch.status,
        "expected_record_count": batch.expected_record_count,
        "received_record_count": batch.received_record_count,
        "created_at": batch.created_at,
        "completed_at": batch.completed_at,
    }


def _asset_fields(asset: DataAsset | None) -> dict | None:
    if asset is None:
        return None
    return {
        "asset_id": asset.asset_id,
        "qualified_name": asset.qualified_name,
        "asset_type": asset.asset_type,
        "source_system": asset.source_system,
    }


def _incident_fields(
    incident: Incident,
    batch: DataBatch | None,
    asset: DataAsset | None,
) -> dict:
    return {
        "incident_id": incident.incident_id,
        "title": incident.title,
        "category": incident.category,
        "severity": incident.severity,
        "status": incident.status,
        "description": incident.description,
        "detected_at": incident.detected_at,
        "resolved_at": incident.resolved_at,
        "created_at": incident.created_at,
        "updated_at": incident.updated_at,
        "reporter_user_id": incident.reporter_user_id,
        "assigned_user_id": incident.assigned_user_id,
        "batch": _batch_fields(batch),
        "asset": _asset_fields(asset),
    }


def _global_summary(db: Session) -> dict:
    row = (
        db.query(
            func.count(Incident.incident_id),
            func.count(Incident.incident_id).filter(Incident.status == "open"),
            func.count(Incident.incident_id).filter(Incident.status == "investigating"),
            func.count(Incident.incident_id).filter(
                Incident.severity.in_(("critical", "high"))
            ),
        )
        .one()
    )
    return {
        "scope": "global",
        "total_incidents": row[0],
        "open_incidents": row[1],
        "investigating_incidents": row[2],
        "critical_or_high_incidents": row[3],
    }


def list_incidents(
    db: Session,
    *,
    search: str | None = None,
    severity: str | None = None,
    status: str | None = None,
    category: str | None = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    limit: int = 25,
    offset: int = 0,
) -> dict:
    try:
        query = _incident_query(
            db,
            search=search,
            severity=severity,
            status=status,
            category=category,
            start_at=start_at,
            end_at=end_at,
        )
        total = query.count()
        rows = (
            query.with_entities(Incident, DataBatch, IncidentAsset, BatchTargetAsset)
            .order_by(Incident.detected_at.desc(), Incident.incident_id.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )
        return {
            "items": [
                _incident_fields(incident, batch, asset or batch_asset)
                for incident, batch, asset, batch_asset in rows
            ],
            "total": total,
            "limit": limit,
            "offset": offset,
            "summary": _global_summary(db),
        }
    except SQLAlchemyError as error:
        raise IncidentReadError("Incident inventory could not be retrieved.") from error


def get_incident_detail(db: Session, incident_id: UUID) -> dict:
    try:
        row = (
            db.query(Incident, DataBatch, IncidentAsset, BatchTargetAsset)
            .outerjoin(DataBatch, Incident.batch_id == DataBatch.batch_id)
            .outerjoin(IncidentAsset, Incident.asset_id == IncidentAsset.asset_id)
            .outerjoin(
                BatchTargetAsset,
                DataBatch.target_asset_id == BatchTargetAsset.asset_id,
            )
            .filter(Incident.incident_id == incident_id)
            .one_or_none()
        )
        if row is None:
            raise IncidentNotFoundError("Incident not found.")

        incident, batch, asset, batch_asset = row
        evidence_count = (
            db.query(func.count(IncidentEvidence.evidence_id))
            .filter(IncidentEvidence.incident_id == incident_id)
            .scalar()
            or 0
        )
        return {
            **_incident_fields(incident, batch, asset or batch_asset),
            "evidence_count": evidence_count,
        }
    except IncidentNotFoundError:
        raise
    except SQLAlchemyError as error:
        raise IncidentReadError("Incident details could not be retrieved.") from error
