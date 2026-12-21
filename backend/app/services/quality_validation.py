from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Iterable
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.assets import DataBatch
from app.models.incidents import Incident, IncidentEvidence
from app.models.quality import QualityCheck, QualityResult
from app.models.retail import RetailOrder


FRESHNESS_WARNING_HOURS = 24
FRESHNESS_STALE_HOURS = 72
FRESHNESS_CHECK_CODE = "freshness-validation-v1"
QUALITY_CHECK_CODE = "retail-field-quality-v1"
QUALITY_VERSION = 1
FRESHNESS_EVALUATION_KEY = "freshness-validation-v1"
QUALITY_EVALUATION_KEY = "retail-field-quality-v1"

EXPECTED_RETAIL_SCHEMA_FIELDS = (
    "order_id",
    "customer_id",
    "product_id",
    "order_date",
    "quantity",
    "unit_price",
    "total_amount",
    "region",
    "order_status",
)
VALID_REGIONS = {"Northeast", "Midwest", "South", "West"}
VALID_ORDER_STATUSES = {
    "pending",
    "processing",
    "shipped",
    "delivered",
    "cancelled",
}


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    description: str
    severity: str


@dataclass(frozen=True)
class FreshnessResult:
    status: str
    source_updated_at: datetime | None
    batch_ingestion_at: datetime | None
    evaluated_at: datetime
    delay_hours: float | None
    warning_threshold_hours: int
    stale_threshold_hours: int
    state: str
    issues: list[ValidationIssue]


@dataclass(frozen=True)
class FieldQualityResult:
    status: str
    duplicate_record_count: int
    null_field_count: int
    invalid_value_count: int
    schema_field_count: int
    issues: list[ValidationIssue]
    evaluated_at: datetime


@dataclass(frozen=True)
class QualityValidationResult:
    batch_id: UUID
    batch_key: str
    target_asset_id: UUID
    status: str
    freshness: FreshnessResult
    field_quality: FieldQualityResult
    evaluated_at: datetime


class QualityValidationError(Exception):
    pass


class BatchNotFoundError(QualityValidationError):
    pass


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def batch_ingestion_timestamp(batch: DataBatch) -> datetime | None:
    for timestamp in (batch.completed_at, batch.updated_at, batch.created_at):
        if timestamp is not None:
            return _as_utc(timestamp)
    return None


def validate_freshness(
    source_updated_at: datetime | None,
    batch: DataBatch,
    evaluated_at: datetime,
    warning_threshold_hours: int = FRESHNESS_WARNING_HOURS,
    stale_threshold_hours: int = FRESHNESS_STALE_HOURS,
) -> FreshnessResult:
    if warning_threshold_hours < 0:
        raise ValueError("Warning threshold must be non-negative.")
    if stale_threshold_hours < warning_threshold_hours:
        raise ValueError("Stale threshold must be greater than or equal to warning threshold.")

    evaluated_at = _as_utc(evaluated_at)
    source_updated_at = (
        _as_utc(source_updated_at)
        if source_updated_at is not None
        else None
    )
    ingestion_at = batch_ingestion_timestamp(batch)
    issues: list[ValidationIssue] = []

    if source_updated_at is None:
        status = "failed"
        state = "unknown"
        delay_hours = None
        issues.append(ValidationIssue(
            code="SOURCE_UPDATE_TIMESTAMP_MISSING",
            description="Actual source-data update timestamp is unavailable.",
            severity="critical",
        ))
    else:
        delay = evaluated_at - source_updated_at
        delay_hours = max(delay.total_seconds() / 3600, 0)
        if delay_hours >= stale_threshold_hours:
            status = "failed"
            state = "stale"
            issues.append(ValidationIssue(
                code="STALE_DATA",
                description=(
                    f"Source data is stale by {delay_hours:.2f} hours "
                    f"(stale threshold: {stale_threshold_hours} hours)."
                ),
                severity="critical",
            ))
        elif delay_hours >= warning_threshold_hours:
            status = "warning"
            state = "delayed"
            issues.append(ValidationIssue(
                code="DELAYED_DATA",
                description=(
                    f"Source data is delayed by {delay_hours:.2f} hours "
                    f"(warning threshold: {warning_threshold_hours} hours)."
                ),
                severity="warning",
            ))
        else:
            status = "passed"
            state = "fresh"

    return FreshnessResult(
        status=status,
        source_updated_at=source_updated_at,
        batch_ingestion_at=ingestion_at,
        evaluated_at=evaluated_at,
        delay_hours=delay_hours,
        warning_threshold_hours=warning_threshold_hours,
        stale_threshold_hours=stale_threshold_hours,
        state=state,
        issues=issues,
    )


def count_duplicate_identifiers(records: Iterable[dict]) -> int:
    identifiers: dict[str, int] = {}
    for record in records:
        identifier = record.get("order_id")
        if identifier is not None:
            key = str(identifier).strip()
            if key:
                identifiers[key] = identifiers.get(key, 0) + 1
    return sum(count - 1 for count in identifiers.values() if count > 1)


def validate_retail_record(record: dict) -> list[str]:
    issues: list[str] = []

    for field in EXPECTED_RETAIL_SCHEMA_FIELDS:
        value = record.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            issues.append(f"NULL_OR_EMPTY:{field}")

    region = record.get("region")
    if region is not None and str(region) not in VALID_REGIONS:
        issues.append("INVALID_REGION")

    status = record.get("order_status")
    if status is not None and str(status) not in VALID_ORDER_STATUSES:
        issues.append("INVALID_ORDER_STATUS")

    quantity: int | None = None
    try:
        quantity_value = Decimal(str(record.get("quantity")))
        if (
            not quantity_value.is_finite()
            or quantity_value != quantity_value.to_integral_value()
        ):
            issues.append("INVALID_QUANTITY")
        else:
            quantity = int(quantity_value)
            if quantity <= 0:
                issues.append("INVALID_QUANTITY")
    except (InvalidOperation, TypeError, ValueError):
        issues.append("INVALID_QUANTITY")

    try:
        unit_price = Decimal(str(record.get("unit_price")))
        total_amount = Decimal(str(record.get("total_amount")))
        if (
            not unit_price.is_finite()
            or unit_price < 0
            or unit_price.quantize(Decimal("0.01")) != unit_price
        ):
            issues.append("INVALID_UNIT_PRICE")
        if (
            not total_amount.is_finite()
            or total_amount < 0
            or total_amount.quantize(Decimal("0.01")) != total_amount
        ):
            issues.append("INVALID_TOTAL_AMOUNT")
        if (
            quantity is not None
            and unit_price.is_finite()
            and total_amount.is_finite()
            and total_amount != unit_price * quantity
        ):
            issues.append("INVALID_TOTAL_CALCULATION")
    except (InvalidOperation, TypeError, ValueError):
        issues.append("INVALID_MONETARY_VALUE")

    try:
        order_date = record.get("order_date")
        if isinstance(order_date, datetime):
            order_date = order_date.date()
        if isinstance(order_date, str):
            date.fromisoformat(order_date)
        elif not isinstance(order_date, date):
            issues.append("INVALID_ORDER_DATE")
    except ValueError:
        issues.append("INVALID_ORDER_DATE")

    return issues


def validate_field_quality(
    db: Session,
    batch: DataBatch,
    incoming_records: Iterable[dict] | None = None,
    schema_fields: Iterable[str] | None = None,
    evaluated_at: datetime | None = None,
) -> FieldQualityResult:
    evaluated_at = _as_utc(evaluated_at or datetime.now(timezone.utc))
    records = incoming_records

    if records is None:
        stored_records = db.query(RetailOrder).filter_by(batch_id=batch.batch_id).all()
        records = [
            {
                "order_id": record.order_id,
                "customer_id": record.customer_id,
                "product_id": record.product_id,
                "order_date": record.order_date,
                "quantity": record.quantity,
                "unit_price": record.unit_price,
                "total_amount": record.total_amount,
                "region": record.region,
                "order_status": record.order_status,
            }
            for record in stored_records
        ]
    else:
        records = list(records)

    duplicate_count = count_duplicate_identifiers(records)
    null_field_count = 0
    invalid_codes: dict[str, int] = {}
    record_schema_differences = 0

    for record in records:
        record_issues = validate_retail_record(record)
        for issue in record_issues:
            if issue.startswith("NULL_OR_EMPTY:"):
                null_field_count += 1
            else:
                invalid_codes[issue] = invalid_codes.get(issue, 0) + 1
        if records and set(record) != set(records[0]):
            record_schema_differences += len(set(record) ^ set(records[0]))

    issues: list[ValidationIssue] = []
    if null_field_count:
        issues.append(ValidationIssue(
            code="NULL_OR_EMPTY_FIELDS",
            description=f"{null_field_count} required-field null or empty value(s) found.",
            severity="critical",
        ))
    if duplicate_count:
        issues.append(ValidationIssue(
            code="DUPLICATE_RECORDS",
            description=f"{duplicate_count} duplicate retail order identifier(s) found.",
            severity="warning",
        ))
    if invalid_codes:
        for code, count in sorted(invalid_codes.items()):
            issues.append(ValidationIssue(
                code=code,
                description=f"{count} retail record(s) have {code.lower().replace('_', ' ')}.",
                severity="critical",
            ))

    schema_field_count = 0
    if schema_fields is None and incoming_records is not None and records:
        schema_fields = set().union(*(set(record) for record in records))

    if schema_fields is not None:
        actual_fields = set(schema_fields)
        expected_fields = set(EXPECTED_RETAIL_SCHEMA_FIELDS)
        missing = sorted(expected_fields - actual_fields)
        unexpected = sorted(actual_fields - expected_fields)
        if missing:
            schema_field_count += len(missing)
            issues.append(ValidationIssue(
                code="SCHEMA_FIELDS_MISSING",
                description=f"Missing expected schema fields: {', '.join(missing)}.",
                severity="critical",
            ))
        if unexpected:
            schema_field_count += len(unexpected)
            issues.append(ValidationIssue(
                code="SCHEMA_FIELDS_UNEXPECTED",
                description=f"Unexpected schema fields: {', '.join(unexpected)}.",
                severity="warning",
            ))
    if record_schema_differences:
        schema_field_count += record_schema_differences
        issues.append(ValidationIssue(
            code="RECORD_SCHEMA_INCONSISTENT",
            description=(
                f"Input records have {record_schema_differences} field-level "
                "schema difference(s) between rows."
            ),
            severity="critical",
        ))

    invalid_value_count = sum(invalid_codes.values())
    if any(issue.severity == "critical" for issue in issues):
        status = "failed"
    elif issues:
        status = "warning"
    else:
        status = "passed"

    return FieldQualityResult(
        status=status,
        duplicate_record_count=duplicate_count,
        null_field_count=null_field_count,
        invalid_value_count=invalid_value_count,
        schema_field_count=schema_field_count,
        issues=issues,
        evaluated_at=evaluated_at,
    )


def _get_or_create_check(
    db: Session,
    batch: DataBatch,
    check_code: str,
    name: str,
    check_type: str,
    rule_definition: dict,
) -> QualityCheck:
    check = (
        db.query(QualityCheck)
        .filter_by(
            asset_id=batch.target_asset_id,
            check_code=check_code,
            version=QUALITY_VERSION,
        )
        .one_or_none()
    )
    if check is not None:
        return check
    check = QualityCheck(
        asset_id=batch.target_asset_id,
        check_code=check_code,
        name=name,
        check_type=check_type,
        severity="high",
        version=QUALITY_VERSION,
        rule_definition=rule_definition,
        is_enabled=True,
    )
    db.add(check)
    db.flush()
    return check


def _store_quality_result(
    db: Session,
    batch: DataBatch,
    check: QualityCheck,
    evaluation_key: str,
    status: str,
    observed_value: dict,
    expected_value: dict,
    details: str,
    evaluated_at: datetime,
) -> QualityResult:
    result = (
        db.query(QualityResult)
        .filter_by(
            batch_id=batch.batch_id,
            quality_check_id=check.quality_check_id,
            evaluation_key=evaluation_key,
        )
        .one_or_none()
    )
    if result is None:
        result = QualityResult(
            batch_id=batch.batch_id,
            quality_check_id=check.quality_check_id,
            evaluation_key=evaluation_key,
            outcome=status,
            observed_value=observed_value,
            expected_value=expected_value,
            details=details,
            evaluated_at=evaluated_at,
        )
        db.add(result)
    else:
        result.outcome = status
        result.observed_value = observed_value
        result.expected_value = expected_value
        result.details = details
        result.evaluated_at = evaluated_at
    db.flush()
    return result


def _issue_details(issues: list[ValidationIssue]) -> str:
    if not issues:
        return "No reliability issues detected."
    return " ".join(issue.description for issue in issues)


def _upsert_incident(
    db: Session,
    batch: DataBatch,
    category: str,
    title: str,
    description: str,
    severity: str,
    detected_at: datetime,
) -> Incident:
    incident = (
        db.query(Incident)
        .filter_by(
            batch_id=batch.batch_id,
            category=category,
            title=title,
        )
        .filter(Incident.status != "resolved")
        .filter(Incident.status != "closed")
        .one_or_none()
    )
    if incident is None:
        incident = Incident(
            batch_id=batch.batch_id,
            category=category,
            severity=severity,
            status="open",
            title=title,
            description=description,
            detected_at=detected_at,
        )
        db.add(incident)
    else:
        incident.severity = severity
        incident.description = description
        incident.detected_at = detected_at
        incident.status = "open"
        incident.resolved_at = None
    db.flush()
    return incident


def _resolve_incident(
    db: Session,
    batch: DataBatch,
    category: str,
    title: str,
    resolved_at: datetime,
) -> None:
    incident = (
        db.query(Incident)
        .filter_by(
            batch_id=batch.batch_id,
            category=category,
            title=title,
        )
        .filter(Incident.status != "resolved")
        .filter(Incident.status != "closed")
        .one_or_none()
    )
    if incident is not None:
        incident.status = "resolved"
        incident.resolved_at = resolved_at


def _link_evidence(
    db: Session,
    incident: Incident,
    quality_result: QualityResult,
    result: QualityValidationResult,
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
        "batch_id": str(result.batch_id),
        "batch_key": result.batch_key,
        "overall_status": result.status,
        "freshness_status": result.freshness.status,
        "field_quality_status": result.field_quality.status,
        "freshness": {
            "source_updated_at": (
                result.freshness.source_updated_at.isoformat()
                if result.freshness.source_updated_at is not None
                else None
            ),
            "batch_ingestion_at": (
                result.freshness.batch_ingestion_at.isoformat()
                if result.freshness.batch_ingestion_at is not None
                else None
            ),
            "delay_hours": result.freshness.delay_hours,
        },
    }
    if evidence is None:
        db.add(IncidentEvidence(
            incident=incident,
            quality_result=quality_result,
            evidence_role="quality_validation",
            relevance_score=Decimal("1"),
            evidence_snapshot=snapshot,
            observed_at=result.evaluated_at,
        ))
    else:
        evidence.evidence_snapshot = snapshot
        evidence.observed_at = result.evaluated_at
        evidence.relevance_score = Decimal("1")


def validate_quality(
    db: Session,
    batch_id: UUID,
    source_updated_at: datetime | None = None,
    evaluated_at: datetime | None = None,
    warning_threshold_hours: int = FRESHNESS_WARNING_HOURS,
    stale_threshold_hours: int = FRESHNESS_STALE_HOURS,
    incoming_records: Iterable[dict] | None = None,
    schema_fields: Iterable[str] | None = None,
) -> QualityValidationResult:
    managed_transaction = not db.in_transaction()
    transaction = db.begin() if managed_transaction else None
    try:
        batch = db.query(DataBatch).filter_by(batch_id=batch_id).one_or_none()
        if batch is None:
            raise BatchNotFoundError("Batch not found.")

        evaluated_at = _as_utc(evaluated_at or datetime.now(timezone.utc))
        freshness = validate_freshness(
            source_updated_at,
            batch,
            evaluated_at,
            warning_threshold_hours,
            stale_threshold_hours,
        )
        field_quality = validate_field_quality(
            db,
            batch,
            incoming_records=incoming_records,
            schema_fields=schema_fields,
            evaluated_at=evaluated_at,
        )

        if freshness.status == "failed" or field_quality.status == "failed":
            overall_status = "failed"
        elif freshness.status == "warning" or field_quality.status == "warning":
            overall_status = "warning"
        else:
            overall_status = "passed"

        result = QualityValidationResult(
            batch_id=batch.batch_id,
            batch_key=batch.batch_key,
            target_asset_id=batch.target_asset_id,
            status=overall_status,
            freshness=freshness,
            field_quality=field_quality,
            evaluated_at=evaluated_at,
        )

        freshness_check = _get_or_create_check(
            db,
            batch,
            FRESHNESS_CHECK_CODE,
            "Data freshness validation",
            "freshness",
            {
                "warning_threshold_hours": warning_threshold_hours,
                "stale_threshold_hours": stale_threshold_hours,
                "source_timestamp": "explicit or latest_retail_order_date",
            },
        )
        quality_check = _get_or_create_check(
            db,
            batch,
            QUALITY_CHECK_CODE,
            "Retail field quality validation",
            "validity",
            {
                "expected_schema_fields": list(EXPECTED_RETAIL_SCHEMA_FIELDS),
                "valid_regions": sorted(VALID_REGIONS),
                "valid_order_statuses": sorted(VALID_ORDER_STATUSES),
                "identifier_field": "order_id",
            },
        )

        freshness_result = _store_quality_result(
            db,
            batch,
            freshness_check,
            FRESHNESS_EVALUATION_KEY,
            freshness.status,
            {
                "source_updated_at": (
                    freshness.source_updated_at.isoformat()
                    if freshness.source_updated_at is not None
                    else None
                ),
                "batch_ingestion_at": (
                    freshness.batch_ingestion_at.isoformat()
                    if freshness.batch_ingestion_at is not None
                    else None
                ),
                "delay_hours": freshness.delay_hours,
                "state": freshness.state,
                "issues": [asdict(issue) for issue in freshness.issues],
            },
            {
                "status": "passed",
                "warning_threshold_hours": warning_threshold_hours,
                "stale_threshold_hours": stale_threshold_hours,
            },
            _issue_details(freshness.issues),
            evaluated_at,
        )
        quality_result = _store_quality_result(
            db,
            batch,
            quality_check,
            QUALITY_EVALUATION_KEY,
            field_quality.status,
            {
                "duplicate_record_count": field_quality.duplicate_record_count,
                "null_field_count": field_quality.null_field_count,
                "invalid_value_count": field_quality.invalid_value_count,
                "schema_field_count": field_quality.schema_field_count,
                "issues": [asdict(issue) for issue in field_quality.issues],
            },
            {
                "status": "passed",
                "expected_schema_fields": list(EXPECTED_RETAIL_SCHEMA_FIELDS),
                "valid_regions": sorted(VALID_REGIONS),
                "valid_order_statuses": sorted(VALID_ORDER_STATUSES),
            },
            _issue_details(field_quality.issues),
            evaluated_at,
        )

        freshness_title = f"Freshness issue: {batch.batch_key}"
        if freshness.status in {"warning", "failed"}:
            incident = _upsert_incident(
                db,
                batch,
                "stale_data",
                freshness_title,
                _issue_details(freshness.issues),
                "critical" if freshness.status == "failed" else "medium",
                evaluated_at,
            )
            _link_evidence(db, incident, freshness_result, result)
        else:
            _resolve_incident(
                db,
                batch,
                "stale_data",
                freshness_title,
                evaluated_at,
            )

        quality_title = f"Field quality issue: {batch.batch_key}"
        if field_quality.status == "failed":
            incident = _upsert_incident(
                db,
                batch,
                "quality_violation",
                quality_title,
                _issue_details(field_quality.issues),
                "critical",
                evaluated_at,
            )
            _link_evidence(db, incident, quality_result, result)
        elif field_quality.status == "warning":
            incident = _upsert_incident(
                db,
                batch,
                "quality_violation",
                quality_title,
                _issue_details(field_quality.issues),
                "medium",
                evaluated_at,
            )
            _link_evidence(db, incident, quality_result, result)
        else:
            _resolve_incident(
                db,
                batch,
                "quality_violation",
                quality_title,
                evaluated_at,
            )

        if managed_transaction:
            transaction.commit()
        return result
    except BatchNotFoundError:
        if managed_transaction:
            transaction.rollback()
        raise
    except ValueError as error:
        if managed_transaction:
            transaction.rollback()
        raise
    except SQLAlchemyError as error:
        if managed_transaction:
            transaction.rollback()
        raise QualityValidationError(str(error)) from error


def get_quality_validation(db: Session, batch_id: UUID) -> QualityValidationResult:
    batch = db.query(DataBatch).filter_by(batch_id=batch_id).one_or_none()
    if batch is None:
        raise BatchNotFoundError("Batch not found.")

    freshness_check = (
        db.query(QualityCheck)
        .filter_by(
            asset_id=batch.target_asset_id,
            check_code=FRESHNESS_CHECK_CODE,
            version=QUALITY_VERSION,
        )
        .one_or_none()
    )
    quality_check = (
        db.query(QualityCheck)
        .filter_by(
            asset_id=batch.target_asset_id,
            check_code=QUALITY_CHECK_CODE,
            version=QUALITY_VERSION,
        )
        .one_or_none()
    )
    if freshness_check is None or quality_check is None:
        raise QualityValidationError("Quality validation has not been run for this batch.")

    freshness_row = (
        db.query(QualityResult)
        .filter_by(
            batch_id=batch.batch_id,
            quality_check_id=freshness_check.quality_check_id,
            evaluation_key=FRESHNESS_EVALUATION_KEY,
        )
        .one_or_none()
    )
    quality_row = (
        db.query(QualityResult)
        .filter_by(
            batch_id=batch.batch_id,
            quality_check_id=quality_check.quality_check_id,
            evaluation_key=QUALITY_EVALUATION_KEY,
        )
        .one_or_none()
    )
    if freshness_row is None or quality_row is None:
        raise QualityValidationError("Quality validation has not been run for this batch.")

    return quality_validation_from_results(batch, freshness_row, quality_row)


def quality_validation_from_results(
    batch: DataBatch,
    freshness_row: QualityResult | None,
    quality_row: QualityResult | None,
) -> QualityValidationResult:
    if freshness_row is None or quality_row is None:
        raise QualityValidationError("Quality validation has not been run for this batch.")

    freshness_observed = freshness_row.observed_value or {}
    source_updated_at = freshness_observed.get("source_updated_at")
    batch_ingestion_at = freshness_observed.get("batch_ingestion_at")
    freshness = FreshnessResult(
        status=freshness_row.outcome,
        source_updated_at=(
            datetime.fromisoformat(source_updated_at)
            if source_updated_at is not None
            else None
        ),
        batch_ingestion_at=(
            datetime.fromisoformat(batch_ingestion_at)
            if batch_ingestion_at is not None
            else None
        ),
        evaluated_at=freshness_row.evaluated_at,
        delay_hours=(
            float(freshness_observed["delay_hours"])
            if freshness_observed.get("delay_hours") is not None
            else None
        ),
        warning_threshold_hours=freshness_row.expected_value["warning_threshold_hours"],
        stale_threshold_hours=freshness_row.expected_value["stale_threshold_hours"],
        state=freshness_observed.get("state", "unknown"),
        issues=[
            ValidationIssue(
                code=item["code"],
                description=item["description"],
                severity=item["severity"],
            )
            for item in freshness_observed.get("issues", [])
        ],
    )

    quality_observed = quality_row.observed_value or {}
    field_quality = FieldQualityResult(
        status=quality_row.outcome,
        duplicate_record_count=quality_observed.get("duplicate_record_count", 0),
        null_field_count=quality_observed.get("null_field_count", 0),
        invalid_value_count=quality_observed.get("invalid_value_count", 0),
        schema_field_count=quality_observed.get("schema_field_count", 0),
        issues=[
            ValidationIssue(
                code=item["code"],
                description=item["description"],
                severity=item["severity"],
            )
            for item in quality_observed.get("issues", [])
        ],
        evaluated_at=quality_row.evaluated_at,
    )

    if freshness.status == "failed" or field_quality.status == "failed":
        overall_status = "failed"
    elif freshness.status == "warning" or field_quality.status == "warning":
        overall_status = "warning"
    else:
        overall_status = "passed"

    return QualityValidationResult(
        batch_id=batch.batch_id,
        batch_key=batch.batch_key,
        target_asset_id=batch.target_asset_id,
        status=overall_status,
        freshness=freshness,
        field_quality=field_quality,
        evaluated_at=max(freshness.evaluated_at, field_quality.evaluated_at),
    )
