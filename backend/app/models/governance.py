from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    event,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Session, relationship

from app.database import Base
from app.models.common import created_at_column, updated_at_column, uuid_primary_key


class TrustScore(Base):
    __tablename__ = "trust_score"

    trust_score_id = uuid_primary_key()
    batch_id = Column(
        UUID(as_uuid=True),
        ForeignKey("data_batch.batch_id", ondelete="RESTRICT"),
        nullable=False,
    )
    score = Column(Numeric(5, 2), nullable=False)
    component_scores = Column(JSONB, nullable=False)
    model_version = Column(Text, nullable=False)
    calculated_at = Column(DateTime(timezone=True), nullable=False)
    created_at = created_at_column()

    __table_args__ = (
        CheckConstraint("score BETWEEN 0 AND 100", name="ck_trust_score_range"),
        CheckConstraint(
            "jsonb_typeof(component_scores) = 'object' "
            "AND component_scores ?& ARRAY['freshness', 'quality', 'lineage', 'governance'] "
            "AND component_scores - ARRAY['freshness', 'quality', 'lineage', 'governance'] = '{}'::jsonb "
            "AND (component_scores ->> 'freshness')::numeric BETWEEN 0 AND 100 "
            "AND (component_scores ->> 'quality')::numeric BETWEEN 0 AND 100 "
            "AND (component_scores ->> 'lineage')::numeric BETWEEN 0 AND 100 "
            "AND (component_scores ->> 'governance')::numeric BETWEEN 0 AND 100 "
            "AND score = ROUND(((component_scores ->> 'freshness')::numeric "
            "+ (component_scores ->> 'quality')::numeric "
            "+ (component_scores ->> 'lineage')::numeric "
            "+ (component_scores ->> 'governance')::numeric) / 4, 2)",
            name="ck_trust_score_components_and_average",
        ),
        Index("ix_trust_score_batch_calculated", "batch_id", text("calculated_at DESC")),
    )

    batch = relationship("DataBatch", back_populates="trust_scores")


class GovernanceReview(Base):
    __tablename__ = "governance_review"

    governance_review_id = uuid_primary_key()
    consumption_id = Column(
        UUID(as_uuid=True),
        ForeignKey("batch_asset_consumption.consumption_id", ondelete="RESTRICT"),
        nullable=False,
    )
    requested_by_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=False,
    )
    assigned_to_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=True,
    )
    status = Column(String, nullable=False)
    reason = Column(Text, nullable=False)
    due_at = Column(DateTime(timezone=True), nullable=True)
    created_at = created_at_column()
    updated_at = updated_at_column()

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'in_review', 'resolved', 'cancelled')",
            name="ck_governance_review_status",
        ),
        Index(
            "ix_governance_review_status_assignee_created",
            "status",
            "assigned_to_user_id",
            text("created_at DESC"),
        ),
        Index("ix_governance_review_consumption", "consumption_id"),
        Index("ix_governance_review_requester", "requested_by_user_id"),
        Index("ix_governance_review_assignee", "assigned_to_user_id"),
    )

    consumption = relationship("BatchAssetConsumption", back_populates="governance_reviews")
    requested_by = relationship(
        "AppUser",
        back_populates="requested_governance_reviews",
        foreign_keys=[requested_by_user_id],
    )
    assigned_to = relationship(
        "AppUser",
        back_populates="assigned_governance_reviews",
        foreign_keys=[assigned_to_user_id],
    )
    decisions = relationship("GovernanceDecision", back_populates="review")


class GovernanceDecision(Base):
    __tablename__ = "governance_decision"

    governance_decision_id = uuid_primary_key()
    governance_review_id = Column(
        UUID(as_uuid=True),
        ForeignKey("governance_review.governance_review_id", ondelete="RESTRICT"),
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
            "governance_review_id",
            "sequence_no",
            name="uq_governance_decision_sequence",
        ),
        CheckConstraint("sequence_no > 0", name="ck_governance_decision_sequence_positive"),
        CheckConstraint(
            "action IN ('approved', 'rejected', 'flagged', 'reopened', 'commented')",
            name="ck_governance_decision_action",
        ),
        CheckConstraint(
            "action NOT IN ('rejected', 'flagged') "
            "OR (note IS NOT NULL AND length(btrim(note)) > 0)",
            name="ck_governance_decision_note_required",
        ),
        Index("ix_governance_decision_actor", "actor_user_id"),
    )

    review = relationship("GovernanceReview", back_populates="decisions")
    actor = relationship(
        "AppUser",
        back_populates="governance_decisions",
        foreign_keys=[actor_user_id],
    )


@event.listens_for(GovernanceDecision, "before_update")
def _prevent_governance_decision_update(mapper, connection, target):
    raise ValueError("Governance decisions are append-only.")


@event.listens_for(GovernanceDecision, "before_delete")
def _prevent_governance_decision_delete(mapper, connection, target):
    raise ValueError("Governance decisions are append-only.")


@event.listens_for(Session, "do_orm_execute")
def _prevent_governance_decision_bulk_mutation(execute_state):
    if not (execute_state.is_update or execute_state.is_delete):
        return

    bind_mapper = execute_state.bind_mapper
    statement_table = getattr(execute_state.statement, "table", None)
    if (
        bind_mapper is not None
        and bind_mapper.class_ is GovernanceDecision
    ) or statement_table is GovernanceDecision.__table__:
        raise ValueError("Governance decisions are append-only.")
