from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.incidents import IncidentHypothesis
from app.models.root_cause import RCAReviewDecision
from app.services.root_cause_analysis import (
    CONFIDENCE_INTERPRETATION,
    AnalysisNotFoundError,
    HypothesisNotFoundError,
    IncidentNotFoundError,
    InvalidReviewError,
    ReviewerNotFoundError,
    RootCauseAnalysisError,
    confidence_label,
    get_analysis_report,
    get_latest_analysis,
    list_analysis_evidence,
    list_hypothesis_reviews,
    list_incident_analyses,
    run_root_cause_analysis,
    submit_review_decision,
)


router = APIRouter()


class RCAEvidenceLinkResponse(BaseModel):
    evidence_id: UUID
    source_type: Literal[
        "job_log",
        "data_batch",
        "quality_result",
        "batch_asset_consumption",
        "lineage_relationship",
    ]
    source_id: UUID
    stance: Literal["supports", "contradicts"]
    weight: Decimal | None


class RCAReviewDecisionResponse(BaseModel):
    review_decision_id: UUID
    hypothesis_id: UUID
    sequence_no: int
    actor_user_id: UUID
    action: Literal["accepted", "rejected", "inconclusive"]
    note: str | None
    created_at: datetime


class RCAFindingResponse(BaseModel):
    hypothesis_id: UUID
    cause_code: str
    explanation: str
    confidence: Decimal
    confidence_label: Literal["low", "medium", "high"]
    confidence_interpretation: str
    automated_state: str
    generated_by: str
    evidence: list[RCAEvidenceLinkResponse]
    latest_review: RCAReviewDecisionResponse | None


class RCAAnalysisResponse(BaseModel):
    analysis_id: UUID
    incident_id: UUID
    sequence_no: int
    rule_version: str
    conclusion: Literal["identified", "inconclusive"]
    summary: str
    evidence_count: int
    created_at: datetime
    confidence_interpretation: str
    findings: list[RCAFindingResponse]


class RCAAnalysisSummaryResponse(BaseModel):
    analysis_id: UUID
    incident_id: UUID
    sequence_no: int
    rule_version: str
    conclusion: Literal["identified", "inconclusive"]
    summary: str
    evidence_count: int
    finding_count: int
    created_at: datetime


class RCAAnalysisEvidenceResponse(BaseModel):
    analysis_id: UUID
    evidence_id: UUID
    source_type: Literal[
        "job_log",
        "data_batch",
        "quality_result",
        "batch_asset_consumption",
        "lineage_relationship",
    ]
    source_id: UUID
    evidence_snapshot: dict[str, Any]
    observed_at: datetime
    created_at: datetime


class RCAReviewRequest(BaseModel):
    reviewer_user_id: UUID
    action: Literal["accepted", "rejected", "inconclusive"]
    note: str | None = Field(default=None, max_length=4000)


def _review_response(decision) -> RCAReviewDecisionResponse:
    return RCAReviewDecisionResponse(
        review_decision_id=decision.review_decision_id,
        hypothesis_id=decision.hypothesis_id,
        sequence_no=decision.sequence_no,
        actor_user_id=decision.actor_user_id,
        action=decision.action,
        note=decision.note,
        created_at=decision.created_at,
    )


def _analysis_response(db: Session, analysis_id: UUID) -> RCAAnalysisResponse:
    report = get_analysis_report(db, analysis_id)
    findings = []
    for finding_report in report.findings:
        hypothesis = finding_report.hypothesis
        findings.append(RCAFindingResponse(
            hypothesis_id=hypothesis.hypothesis_id,
            cause_code=hypothesis.cause_code,
            explanation=hypothesis.explanation,
            confidence=hypothesis.confidence,
            confidence_label=confidence_label(hypothesis.confidence),
            confidence_interpretation=CONFIDENCE_INTERPRETATION,
            automated_state=hypothesis.state,
            generated_by=hypothesis.generated_by,
            evidence=[
                RCAEvidenceLinkResponse(
                    evidence_id=evidence_link.evidence_id,
                    source_type=source_type,
                    source_id=source_id,
                    stance=evidence_link.stance,
                    weight=evidence_link.weight,
                )
                for evidence_link, source_type, source_id in finding_report.evidence_links
            ],
            latest_review=(
                _review_response(finding_report.latest_review)
                if finding_report.latest_review is not None
                else None
            ),
        ))

    return RCAAnalysisResponse(
        analysis_id=report.analysis.analysis_id,
        incident_id=report.analysis.incident_id,
        sequence_no=report.analysis.sequence_no,
        rule_version=report.analysis.rule_version,
        conclusion=report.analysis.conclusion,
        summary=report.analysis.summary,
        evidence_count=report.analysis.evidence_count,
        created_at=report.analysis.created_at,
        confidence_interpretation=CONFIDENCE_INTERPRETATION,
        findings=findings,
    )


def _analysis_summary(db: Session, analysis) -> RCAAnalysisSummaryResponse:
    finding_count = (
        db.query(IncidentHypothesis)
        .filter_by(analysis_id=analysis.analysis_id)
        .count()
    )
    return RCAAnalysisSummaryResponse(
        analysis_id=analysis.analysis_id,
        incident_id=analysis.incident_id,
        sequence_no=analysis.sequence_no,
        rule_version=analysis.rule_version,
        conclusion=analysis.conclusion,
        summary=analysis.summary,
        evidence_count=analysis.evidence_count,
        finding_count=finding_count,
        created_at=analysis.created_at,
    )


@router.post(
    "/incidents/{incident_id}/rca",
    response_model=RCAAnalysisResponse,
    status_code=status.HTTP_201_CREATED,
)
def run_incident_rca(
    incident_id: UUID,
    db: Session = Depends(get_db),
):
    try:
        analysis_id = run_root_cause_analysis(db, incident_id)
        return _analysis_response(db, analysis_id)
    except IncidentNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except RootCauseAnalysisError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None


@router.get(
    "/incidents/{incident_id}/rca",
    response_model=RCAAnalysisResponse,
)
def get_latest_incident_rca(
    incident_id: UUID,
    db: Session = Depends(get_db),
):
    try:
        analysis = get_latest_analysis(db, incident_id)
        return _analysis_response(db, analysis.analysis_id)
    except (IncidentNotFoundError, AnalysisNotFoundError) as error:
        raise HTTPException(status_code=404, detail=str(error)) from None


@router.get(
    "/incidents/{incident_id}/rca/analyses",
    response_model=list[RCAAnalysisSummaryResponse],
)
def list_incident_rca_analyses(
    incident_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    try:
        analyses = list_incident_analyses(
            db,
            incident_id,
            offset=offset,
            limit=limit,
        )
    except IncidentNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    return [_analysis_summary(db, analysis) for analysis in analyses]


@router.get(
    "/rca/analyses/{analysis_id}",
    response_model=RCAAnalysisResponse,
)
def get_rca_analysis(
    analysis_id: UUID,
    db: Session = Depends(get_db),
):
    try:
        return _analysis_response(db, analysis_id)
    except AnalysisNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None


@router.get(
    "/rca/analyses/{analysis_id}/evidence",
    response_model=list[RCAAnalysisEvidenceResponse],
)
def list_rca_analysis_evidence(
    analysis_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    try:
        records = list_analysis_evidence(
            db,
            analysis_id,
            offset=offset,
            limit=limit,
        )
    except AnalysisNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    return [
        RCAAnalysisEvidenceResponse(
            analysis_id=record.analysis_id,
            evidence_id=record.evidence_id,
            source_type=record.source_type,
            source_id=record.source_id,
            evidence_snapshot=record.evidence_snapshot,
            observed_at=record.observed_at,
            created_at=record.created_at,
        )
        for record in records
    ]


@router.post(
    "/rca/analyses/{analysis_id}/hypotheses/{hypothesis_id}/reviews",
    response_model=RCAReviewDecisionResponse,
    status_code=status.HTTP_201_CREATED,
)
def record_rca_review(
    analysis_id: UUID,
    hypothesis_id: UUID,
    request: RCAReviewRequest,
    db: Session = Depends(get_db),
):
    try:
        decision_id = submit_review_decision(
            db,
            analysis_id=analysis_id,
            hypothesis_id=hypothesis_id,
            reviewer_user_id=request.reviewer_user_id,
            action=request.action,
            note=request.note,
        )
        decision = (
            db.query(RCAReviewDecision)
            .filter_by(review_decision_id=decision_id)
            .one()
        )
        return _review_response(decision)
    except (AnalysisNotFoundError, HypothesisNotFoundError, ReviewerNotFoundError) as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except InvalidReviewError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except RootCauseAnalysisError as error:
        raise HTTPException(status_code=503, detail=str(error)) from None


@router.get(
    "/rca/analyses/{analysis_id}/hypotheses/{hypothesis_id}/reviews",
    response_model=list[RCAReviewDecisionResponse],
)
def list_rca_hypothesis_reviews(
    analysis_id: UUID,
    hypothesis_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    try:
        decisions = list_hypothesis_reviews(
            db,
            analysis_id=analysis_id,
            hypothesis_id=hypothesis_id,
            offset=offset,
            limit=limit,
        )
    except (AnalysisNotFoundError, HypothesisNotFoundError) as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    return [_review_response(decision) for decision in decisions]
