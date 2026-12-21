from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Iterable
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.assets import DataBatch
from app.models.incidents import Incident, IncidentEvidence
from app.models.quality import QualityCheck, QualityResult


MISSING_WARNING_PERCENTAGE = Decimal("10")
MISSING_FAILURE_PERCENTAGE = Decimal("50")
VOLUME_ANOMALY_PERCENTAGE = Decimal("20")
RECONCILIATION_CHECK_CODE = "record-reconciliation"
RECONCILIATION_VERSION = 1
RECONCILIATION_EVALUATION_KEY = "record-reconciliation-v1"


@dataclass(frozen=True)
class ReconciliationAnomaly:
    code: str
    description: str
    severity: str


@dataclass(frozen=True)
class ReconciliationResult:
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
    anomalies: list[ReconciliationAnomaly]
    evaluated_at: datetime


class ReconciliationError(Exception):
    pass


class BatchNotFoundError(ReconciliationError):
    pass


def count_duplicate_identifiers(records: Iterable[dict]) -> int:
    identifier_counts: dict[str, int] = {}
    for record in records:
        identifier = record.get("order_id")
        if identifier is not None:
            identifier_counts[str(identifier)] = identifier_counts.get(str(identifier), 0) + 1
    return sum(count - 1 for count in identifier_counts.values() if count > 1)


def calculate_missing_metrics(
    expected_record_count: int | None,
    received_record_count: int,
) -> tuple[int | None, Decimal | None]:
    if expected_record_count is None:
        return None, None
    missing = max(expected_record_count - received_record_count, 0)
    percentage = (
        Decimal("0")
        if expected_record_count == 0
        else Decimal(missing * 100) / Decimal(expected_record_count)
    )
    return missing, percentage


def calculate_volume_change(
    previous_received_counts: list[int],
    received_record_count: int,
) -> tuple[Decimal | None, str | None]:
    if not previous_received_counts:
        return None, None

    ordered = sorted(previous_received_counts)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        baseline = Decimal(ordered[middle])
    else:
        baseline = (
            Decimal(ordered[middle - 1]) + Decimal(ordered[middle])
        ) / Decimal("2")

    if baseline == 0:
        if received_record_count == 0:
            return Decimal("0"), None
        return None, "VOLUME_INCREASE"

    change = (
        (Decimal(received_record_count) - baseline)
        / baseline
        * Decimal("100")
    )
    if abs(change) <= VOLUME_ANOMALY_PERCENTAGE:
        return change, None
    if change < 0:
        return change, "SIGNIFICANT_VOLUME_DROP"
    return change, "UNEXPECTED_VOLUME_INCREASE"


def _get_or_create_quality_check(
    db: Session,
    batch: DataBatch,
) -> QualityCheck:
    check = (
        db.query(QualityCheck)
        .filter_by(
            asset_id=batch.target_asset_id,
            check_code=RECONCILIATION_CHECK_CODE,
            version=RECONCILIATION_VERSION,
        )
        .one_or_none()
    )
    if check is not None:
        return check

    check = QualityCheck(
        asset_id=batch.target_asset_id,
        check_code=RECONCILIATION_CHECK_CODE,
        name="Record reconciliation",
        check_type="completeness",
        severity="high",
        version=RECONCILIATION_VERSION,
        rule_definition={
            "missing_warning_percentage": str(MISSING_WARNING_PERCENTAGE),
            "missing_failure_percentage": str(MISSING_FAILURE_PERCENTAGE),
            "volume_anomaly_percentage": str(VOLUME_ANOMALY_PERCENTAGE),
            "identifier_field": "order_id",
        },
        is_enabled=True,
    )
    db.add(check)
    db.flush()
    return check


def _get_previous_volume_counts(
    db: Session,
    batch: DataBatch,
) -> list[int]:
    previous_batches = (
        db.query(DataBatch)
        .filter(
            DataBatch.target_asset_id == batch.target_asset_id,
            DataBatch.batch_id != batch.batch_id,
        )
        .order_by(DataBatch.created_at.desc())
        .limit(20)
        .all()
    )
    return [
        previous.received_record_count
        for previous in previous_batches
        if previous.received_record_count is not None
    ]


def _determine_status(
    missing_percentage: Decimal | None,
    duplicate_count: int,
    volume_anomaly_code: str | None,
) -> tuple[str, list[ReconciliationAnomaly]]:
    anomalies: list[ReconciliationAnomaly] = []

    if missing_percentage is not None:
        if missing_percentage >= MISSING_FAILURE_PERCENTAGE:
            anomalies.append(ReconciliationAnomaly(
                code="HIGH_MISSING_RECORD_PERCENTAGE",
                description=(
                    f"{missing_percentage:.2f}% of expected records are missing."
                ),
                severity="critical",
            ))
        elif missing_percentage >= MISSING_WARNING_PERCENTAGE:
            anomalies.append(ReconciliationAnomaly(
                code="MISSING_RECORDS",
                description=(
                    f"{missing_percentage:.2f}% of expected records are missing."
                ),
                severity="warning",
            ))

    if duplicate_count > 0:
        anomalies.append(ReconciliationAnomaly(
            code="DUPLICATE_RECORDS",
            description=f"{duplicate_count} duplicate record identifier(s) detected.",
            severity="warning",
        ))

    if volume_anomaly_code == "SIGNIFICANT_VOLUME_DROP":
        anomalies.append(ReconciliationAnomaly(
            code=volume_anomaly_code,
            description="Received record volume dropped significantly against recent batches.",
            severity="warning",
        ))
    elif volume_anomaly_code in {"UNEXPECTED_VOLUME_INCREASE", "VOLUME_INCREASE"}:
        anomalies.append(ReconciliationAnomaly(
            code=volume_anomaly_code,
            description="Received record volume increased unexpectedly against recent batches.",
            severity="warning",
        ))

    if any(anomaly.severity == "critical" for anomaly in anomalies):
        return "failed", anomalies
    if anomalies:
        return "warning", anomalies
    return "passed", anomalies


def reconcile_batch(
    db: Session,
    batch_id: UUID,
    incoming_records: Iterable[dict] | None = None,
) -> ReconciliationResult:
    managed_transaction = not db.in_transaction()
    transaction = db.begin() if managed_transaction else None
    try:
        batch = db.query(DataBatch).filter_by(batch_id=batch_id).one_or_none()
        if batch is None:
            raise BatchNotFoundError("Batch not found.")

        evaluated_at = datetime.now(timezone.utc)
        expected = batch.expected_record_count
        received = batch.received_record_count
        missing, missing_percentage = calculate_missing_metrics(expected, received)

        duplicate_count = (
            count_duplicate_identifiers(incoming_records)
            if incoming_records is not None
            else 0
        )

        previous_counts = _get_previous_volume_counts(db, batch)
        volume_change, volume_anomaly_code = calculate_volume_change(
            previous_counts,
            received,
        )
        status, anomalies = _determine_status(
            missing_percentage,
            duplicate_count,
            volume_anomaly_code,
        )

        result = ReconciliationResult(
            reconciliation_status=status,
            batch_id=batch.batch_id,
            batch_key=batch.batch_key,
            target_asset_id=batch.target_asset_id,
            expected_record_count=expected,
            received_record_count=received,
            missing_record_count=missing,
            missing_percentage=missing_percentage,
            duplicate_record_count=duplicate_count,
            volume_change_percentage=volume_change,
            anomalies=anomalies,
            evaluated_at=evaluated_at,
        )

        check = _get_or_create_quality_check(db, batch)
        existing = (
            db.query(QualityResult)
            .filter_by(
                batch_id=batch.batch_id,
                quality_check_id=check.quality_check_id,
                evaluation_key=RECONCILIATION_EVALUATION_KEY,
            )
            .one_or_none()
        )

        observed_value = {
            "expected_record_count": expected,
            "received_record_count": received,
            "missing_record_count": missing,
            "missing_percentage": (
                str(missing_percentage) if missing_percentage is not None else None
            ),
            "duplicate_record_count": duplicate_count,
            "volume_change_percentage": (
                str(volume_change) if volume_change is not None else None
            ),
            "anomalies": [asdict(anomaly) for anomaly in anomalies],
        }
        expected_value = {
            "reconciliation_status": "passed",
            "missing_warning_percentage": str(MISSING_WARNING_PERCENTAGE),
            "missing_failure_percentage": str(MISSING_FAILURE_PERCENTAGE),
            "volume_anomaly_percentage": str(VOLUME_ANOMALY_PERCENTAGE),
        }

        if existing is None:
            quality_result = QualityResult(
                batch_id=batch.batch_id,
                quality_check_id=check.quality_check_id,
                evaluation_key=RECONCILIATION_EVALUATION_KEY,
                outcome=status,
                observed_value=observed_value,
                expected_value=expected_value,
                details=_result_details(result),
                evaluated_at=evaluated_at,
            )
            db.add(quality_result)
        else:
            existing.outcome = status
            existing.observed_value = observed_value
            existing.expected_value = expected_value
            existing.details = _result_details(result)
            existing.evaluated_at = evaluated_at
            quality_result = existing

        if anomalies:
            db.flush()
            incident = _store_or_update_incident(db, batch, result)
            db.flush()
            _store_or_update_incident_evidence(
                db,
                batch,
                incident,
                quality_result,
                result,
            )
        else:
            _resolve_existing_incident(db, batch, evaluated_at)

        if managed_transaction:
            transaction.commit()
        return result
    except BatchNotFoundError:
        if managed_transaction:
            transaction.rollback()
        raise
    except SQLAlchemyError as error:
        if managed_transaction:
            transaction.rollback()
        raise ReconciliationError("Reconciliation could not be persisted.") from error


def get_reconciliation(
    db: Session,
    batch_id: UUID,
) -> ReconciliationResult:
    batch = db.query(DataBatch).filter_by(batch_id=batch_id).one_or_none()
    if batch is None:
        raise BatchNotFoundError("Batch not found.")

    check = (
        db.query(QualityCheck)
        .filter_by(
            asset_id=batch.target_asset_id,
            check_code=RECONCILIATION_CHECK_CODE,
            version=RECONCILIATION_VERSION,
        )
        .one_or_none()
    )
    if check is None:
        raise ReconciliationError("Reconciliation has not been run for this batch.")

    result_row = (
        db.query(QualityResult)
        .filter_by(
            batch_id=batch.batch_id,
            quality_check_id=check.quality_check_id,
            evaluation_key=RECONCILIATION_EVALUATION_KEY,
        )
        .one_or_none()
    )
    if result_row is None:
        raise ReconciliationError("Reconciliation has not been run for this batch.")

    return reconciliation_from_result(batch, result_row)


def reconciliation_from_result(
    batch: DataBatch,
    result_row: QualityResult,
) -> ReconciliationResult:
    observed = result_row.observed_value or {}
    missing_percentage = (
        Decimal(str(observed["missing_percentage"]))
        if observed.get("missing_percentage") is not None
        else None
    )
    volume_change = (
        Decimal(str(observed["volume_change_percentage"]))
        if observed.get("volume_change_percentage") is not None
        else None
    )
    anomalies = [
        ReconciliationAnomaly(
            code=item["code"],
            description=item["description"],
            severity=item["severity"],
        )
        for item in observed.get("anomalies", [])
    ]
    return ReconciliationResult(
        reconciliation_status=result_row.outcome,
        batch_id=batch.batch_id,
        batch_key=batch.batch_key,
        target_asset_id=batch.target_asset_id,
        expected_record_count=observed.get("expected_record_count"),
        received_record_count=observed.get(
            "received_record_count",
            batch.received_record_count,
        ),
        missing_record_count=observed.get("missing_record_count"),
        missing_percentage=missing_percentage,
        duplicate_record_count=observed.get("duplicate_record_count", 0),
        volume_change_percentage=volume_change,
        anomalies=anomalies,
        evaluated_at=result_row.evaluated_at,
    )


def _result_details(result: ReconciliationResult) -> str:
    if not result.anomalies:
        return "Record reconciliation passed with no detected anomalies."
    return " ".join(anomaly.description for anomaly in result.anomalies)


def _store_or_update_incident(
    db: Session,
    batch: DataBatch,
    result: ReconciliationResult,
) -> Incident:
    title = f"Record reconciliation anomaly: {batch.batch_key}"
    incident = (
        db.query(Incident)
        .filter_by(
            batch_id=batch.batch_id,
            category="record_shortfall",
            title=title,
        )
        .one_or_none()
    )
    description = _result_details(result)
    severity = (
        "critical"
        if result.reconciliation_status == "failed"
        else "medium"
    )
    detected_at = result.evaluated_at

    if incident is None:
        incident = Incident(
            batch_id=batch.batch_id,
            category="record_shortfall",
            severity=severity,
            status="open",
            title=title,
            description=description,
            detected_at=detected_at,
        )
        db.add(incident)
        db.flush()
    else:
        incident.severity = severity
        incident.status = "open"
        incident.description = description
        incident.detected_at = detected_at
        incident.resolved_at = None
    return incident


def _store_or_update_incident_evidence(
    db: Session,
    batch: DataBatch,
    incident: Incident,
    quality_result: QualityResult,
    result: ReconciliationResult,
) -> None:
    evidence = (
        db.query(IncidentEvidence)
        .filter_by(
            incident_id=incident.incident_id,
            quality_result_id=quality_result.quality_result_id,
        )
        .one_or_none()
    )
    snapshot = {
        "batch_id": str(batch.batch_id),
        "batch_key": batch.batch_key,
        "reconciliation_status": result.reconciliation_status,
        "missing_record_count": result.missing_record_count,
        "missing_percentage": (
            str(result.missing_percentage)
            if result.missing_percentage is not None
            else None
        ),
        "duplicate_record_count": result.duplicate_record_count,
        "volume_change_percentage": (
            str(result.volume_change_percentage)
            if result.volume_change_percentage is not None
            else None
        ),
        "anomalies": [asdict(anomaly) for anomaly in result.anomalies],
    }
    if evidence is None:
        db.add(IncidentEvidence(
            incident=incident,
            quality_result=quality_result,
            evidence_role="reconciliation_result",
            relevance_score=Decimal("1"),
            evidence_snapshot=snapshot,
            observed_at=result.evaluated_at,
        ))
    else:
        evidence.relevance_score = Decimal("1")
        evidence.evidence_snapshot = snapshot
        evidence.observed_at = result.evaluated_at
    db.flush()


def _resolve_existing_incident(
    db: Session,
    batch: DataBatch,
    resolved_at: datetime,
) -> None:
    title = f"Record reconciliation anomaly: {batch.batch_key}"
    incident = (
        db.query(Incident)
        .filter_by(
            batch_id=batch.batch_id,
            category="record_shortfall",
            title=title,
        )
        .one_or_none()
    )
    if incident is not None and incident.status != "resolved":
        incident.status = "resolved"
        incident.resolved_at = resolved_at
