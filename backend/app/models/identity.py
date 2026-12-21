from sqlalchemy import Boolean, CheckConstraint, Column, ForeignKey, Index, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.common import created_at_column, updated_at_column, uuid_primary_key


class AppUser(Base):
    __tablename__ = "app_user"

    user_id = uuid_primary_key()
    email = Column(Text, nullable=False)
    display_name = Column(Text, nullable=False)
    auth_subject = Column(Text, nullable=True, unique=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    created_at = created_at_column()
    updated_at = updated_at_column()

    owned_assets = relationship(
        "DataAsset",
        back_populates="owner",
        foreign_keys="DataAsset.owner_user_id",
    )
    role_assignments = relationship("UserRole", back_populates="user", foreign_keys="UserRole.user_id")
    granted_roles = relationship(
        "UserRole",
        back_populates="granted_by",
        foreign_keys="UserRole.granted_by_user_id",
    )
    initiated_jobs = relationship(
        "IngestionJob",
        back_populates="initiated_by",
        foreign_keys="IngestionJob.initiated_by_user_id",
    )
    started_asset_runs = relationship(
        "AssetRun",
        back_populates="started_by",
        foreign_keys="AssetRun.started_by_user_id",
    )
    created_lineage_relationships = relationship(
        "LineageRelationship",
        back_populates="created_by",
        foreign_keys="LineageRelationship.created_by_user_id",
    )
    reported_incidents = relationship(
        "Incident",
        back_populates="reporter",
        foreign_keys="Incident.reporter_user_id",
    )
    assigned_incidents = relationship(
        "Incident",
        back_populates="assignee",
        foreign_keys="Incident.assigned_user_id",
    )
    created_hypotheses = relationship(
        "IncidentHypothesis",
        back_populates="created_by",
        foreign_keys="IncidentHypothesis.created_by_user_id",
    )
    requested_governance_reviews = relationship(
        "GovernanceReview",
        back_populates="requested_by",
        foreign_keys="GovernanceReview.requested_by_user_id",
    )
    assigned_governance_reviews = relationship(
        "GovernanceReview",
        back_populates="assigned_to",
        foreign_keys="GovernanceReview.assigned_to_user_id",
    )
    governance_decisions = relationship(
        "GovernanceDecision",
        back_populates="actor",
        foreign_keys="GovernanceDecision.actor_user_id",
    )
    rca_review_decisions = relationship(
        "RCAReviewDecision",
        back_populates="actor",
        foreign_keys="RCAReviewDecision.actor_user_id",
    )


Index("uq_app_user_email_lower", func.lower(AppUser.email), unique=True)


class UserRole(Base):
    __tablename__ = "user_role"

    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        primary_key=True,
        nullable=False,
    )
    role_code = Column(Text, primary_key=True, nullable=False)
    granted_by_user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=True,
    )
    granted_at = created_at_column()

    __table_args__ = (
        CheckConstraint(
            "role_code IN ('admin', 'data_engineer', 'data_owner', 'report_owner', 'viewer')",
            name="ck_user_role_code",
        ),
        Index("ix_user_role_role_code", "role_code"),
        Index("ix_user_role_granted_by", "granted_by_user_id"),
    )

    user = relationship("AppUser", back_populates="role_assignments", foreign_keys=[user_id])
    granted_by = relationship(
        "AppUser",
        back_populates="granted_roles",
        foreign_keys=[granted_by_user_id],
    )
