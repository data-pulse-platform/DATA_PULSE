from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Session, relationship

from app.database import Base
from app.models.common import created_at_column, uuid_primary_key


class RCAAnalysis(Base):
    __tablename__ = "rca_analysis"

    analysis_id = uuid_primary_key()
    sequence_no = Column(Integer, nullable=False)
    incident_id = Column(
        UUID(as_uuid=True),
        ForeignKey("incident.incident_id", ondelete="RESTRICT"),
        nullable=False,
    )
    rule_version = Column(String(32), nullable=False)
    conclusion = Column(String, nullable=False)
    summary = Column(Text, nullable=False)
    evidence_count = Column(Integer, nullable=False)
    created_at = created_at_column()

    __table_args__ = (
        UniqueConstraint(
            "incident_id",
            "sequence_no",
            name="uq_rca_analysis_sequence",
        ),
        CheckConstraint(
            "sequence_no > 0",
            name="ck_rca_analysis_sequence_positive",
        ),
        CheckConstraint(
            "conclusion IN ('identified', 'inconclusive')",
            name="ck_rca_analysis_conclusion",
        ),
        CheckConstraint(
            "evidence_count >= 0",
            name="ck_rca_analysis_evidence_count_nonnegative",
        ),
        Index(
            "ix_rca_analysis_incident_created",
            "incident_id",
            text("created_at DESC"),
        ),
    )

    incident = relationship("Incident", back_populates="rca_analyses")
    hypotheses = relationship("IncidentHypothesis", back_populates="analysis")
    evidence_links = relationship("RCAAnalysisEvidence", back_populates="analysis")


class RCAAnalysisEvidence(Base):
    __tablename__ = "rca_analysis_evidence"

    analysis_id = Column(
        UUID(as_uuid=True),
        ForeignKey("rca_analysis.analysis_id", ondelete="RESTRICT"),
        primary_key=True,
        nullable=False,
    )
    evidence_id = Column(
        UUID(as_uuid=True),
        ForeignKey("incident_evidence.evidence_id", ondelete="RESTRICT"),
        primary_key=True,
        nullable=False,
    )
    source_type = Column(String, nullable=False)
    source_id = Column(UUID(as_uuid=True), nullable=False)
    evidence_snapshot = Column(JSONB, nullable=False)
    observed_at = Column(DateTime(timezone=True), nullable=False)
    created_at = created_at_column()

    __table_args__ = (
        UniqueConstraint(
            "analysis_id",
            "source_type",
            "source_id",
            name="uq_rca_analysis_evidence_source",
        ),
        CheckConstraint(
            "source_type IN ('job_log', 'data_batch', 'quality_result', "
            "'batch_asset_consumption', 'lineage_relationship')",
            name="ck_rca_analysis_evidence_source_type",
        ),
        CheckConstraint(
            "jsonb_typeof(evidence_snapshot) = 'object'",
            name="ck_rca_analysis_evidence_snapshot_object",
        ),
        Index("ix_rca_analysis_evidence_source", "source_type", "source_id"),
    )

    analysis = relationship("RCAAnalysis", back_populates="evidence_links")
    evidence = relationship("IncidentEvidence")


class RCAReviewDecision(Base):
    __tablename__ = "rca_review_decision"

    review_decision_id = uuid_primary_key()
    hypothesis_id = Column(
        UUID(as_uuid=True),
        ForeignKey("incident_hypothesis.hypothesis_id", ondelete="RESTRICT"),
        nullable=False,
    )
    sequence_no = Column(Integer, nullable=False)
    actor_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=False,
    )
    action = Column(String, nullable=False)
    note = Column(Text, nullable=True)
    created_at = created_at_column()

    __table_args__ = (
        UniqueConstraint(
            "hypothesis_id",
            "sequence_no",
            name="uq_rca_review_decision_sequence",
        ),
        CheckConstraint(
            "sequence_no > 0",
            name="ck_rca_review_decision_sequence_positive",
        ),
        CheckConstraint(
            "action IN ('accepted', 'rejected', 'inconclusive')",
            name="ck_rca_review_decision_action",
        ),
        CheckConstraint(
            "action NOT IN ('rejected', 'inconclusive') "
            "OR (note IS NOT NULL AND length(btrim(note)) > 0)",
            name="ck_rca_review_decision_note_required",
        ),
        Index("ix_rca_review_decision_actor", "actor_user_id"),
    )

    hypothesis = relationship("IncidentHypothesis", back_populates="review_decisions")
    actor = relationship(
        "AppUser",
        back_populates="rca_review_decisions",
        foreign_keys=[actor_user_id],
    )


@event.listens_for(RCAAnalysis, "before_update")
def _prevent_rca_analysis_update(*_):
    raise ValueError("RCA analyses are append-only.")


@event.listens_for(RCAAnalysis, "before_delete")
def _prevent_rca_analysis_delete(*_):
    raise ValueError("RCA analyses are append-only.")


@event.listens_for(RCAAnalysisEvidence, "before_update")
def _prevent_rca_analysis_evidence_update(*_):
    raise ValueError("RCA analysis evidence is append-only.")


@event.listens_for(RCAAnalysisEvidence, "before_delete")
def _prevent_rca_analysis_evidence_delete(*_):
    raise ValueError("RCA analysis evidence is append-only.")


@event.listens_for(RCAReviewDecision, "before_update")
def _prevent_rca_review_decision_update(*_):
    raise ValueError("RCA review decisions are append-only.")


@event.listens_for(RCAReviewDecision, "before_delete")
def _prevent_rca_review_decision_delete(*_):
    raise ValueError("RCA review decisions are append-only.")


@event.listens_for(Session, "do_orm_execute")
def _prevent_rca_review_decision_bulk_mutation(execute_state):
    if not (execute_state.is_update or execute_state.is_delete):
        return

    bind_mapper = execute_state.bind_mapper
    statement_table = getattr(execute_state.statement, "table", None)
    if (
        bind_mapper is not None
        and bind_mapper.class_ is RCAReviewDecision
    ) or statement_table is RCAReviewDecision.__table__:
        raise ValueError("RCA review decisions are append-only.")


@event.listens_for(Session, "do_orm_execute")
def _prevent_rca_history_bulk_mutation(execute_state):
    if not (execute_state.is_update or execute_state.is_delete):
        return

    statement_table = getattr(execute_state.statement, "table", None)
    if statement_table in {
        RCAAnalysis.__table__,
        RCAAnalysisEvidence.__table__,
    }:
        raise ValueError("RCA analyses and evidence snapshots are append-only.")
