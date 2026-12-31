
from datetime import date, datetime, timezone
from enum import Enum as PyEnum

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UserRole(str, PyEnum):
    ATHLETE = "athlete"
    COACH = "coach"
    COMMITTEE = "committee"
    PARENT = "parent"


class AttendanceStatus(str, PyEnum):
    PRESENT = "Present"
    LATE = "Late"
    EXCUSED = "Excused"
    ABSENT = "Absent"


class DecisionCategory(str, PyEnum):
    CONTINUE = "Continue Scholarship"
    DEVELOPMENT_PLAN = "Continue with Development Plan"
    CONDITIONAL = "Conditional Continuation (60–90 day improvement plan)"
    REVIEW = "Scholarship Review (formal committee assessment)"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
    )
    email: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False, index=True
    )
    full_name: Mapped[str] = mapped_column(
        String(255), nullable=False
    )
    password_hash: Mapped[str] = mapped_column(
        String(255), nullable=False
    )
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole), nullable=False, index=True
    )
    sport: Mapped[str | None] = mapped_column(
        String(120), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    athlete_profile: Mapped["AthleteProfile | None"] = relationship(
        "AthleteProfile",
        back_populates="user",
        foreign_keys="AthleteProfile.user_id",
        uselist=False,
    )
    coached_athletes: Mapped[list["AthleteProfile"]] = relationship(
        "AthleteProfile",
        back_populates="coach",
        foreign_keys="AthleteProfile.coach_id",
    )
    children_profiles: Mapped[list["AthleteProfile"]] = relationship(
        "AthleteProfile",
        back_populates="parent",
        foreign_keys="AthleteProfile.parent_id",
    )


class AthleteProfile(Base):
    __tablename__ = "athlete_profiles"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    coach_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    requested_parent_name: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )

    sport: Mapped[str] = mapped_column(
        String(120), nullable=False
    )
    age_group: Mapped[str] = mapped_column(
        String(64), nullable=False
    )
    scholarship_tier: Mapped[str] = mapped_column(
        String(64), default="Full Scholarship", nullable=False
    )
    enrollment_date: Mapped[date] = mapped_column(
        Date, nullable=False
    )

    user: Mapped["User"] = relationship(
        "User", back_populates="athlete_profile", foreign_keys=[user_id]
    )
    coach: Mapped["User | None"] = relationship(
        "User", back_populates="coached_athletes", foreign_keys=[coach_id]
    )
    parent: Mapped["User | None"] = relationship(
        "User", back_populates="children_profiles", foreign_keys=[parent_id]
    )

    daily_attendances: Mapped[list["DailyAttendance"]] = relationship(
        "DailyAttendance",
        back_populates="athlete",
        cascade="all, delete-orphan",
    )
    weekly_progress_logs: Mapped[list["WeeklyProgress"]] = relationship(
        "WeeklyProgress",
        back_populates="athlete",
        cascade="all, delete-orphan",
    )
    monthly_scores: Mapped[list["MonthlyScore"]] = relationship(
        "MonthlyScore",
        back_populates="athlete",
        cascade="all, delete-orphan",
    )
    decisions: Mapped[list["ScholarshipDecision"]] = relationship(
        "ScholarshipDecision",
        back_populates="athlete",
        cascade="all, delete-orphan",
    )
    context_notes: Mapped[list["AthleteContextNote"]] = relationship(
        "AthleteContextNote",
        back_populates="athlete",
        cascade="all, delete-orphan",
    )
    improvement_plans: Mapped[list["ImprovementPlanItem"]] = relationship(
        "ImprovementPlanItem",
        back_populates="athlete",
        cascade="all, delete-orphan",
    )


class DailyAttendance(Base):
    __tablename__ = "daily_attendances"
    __table_args__ = (
        UniqueConstraint(
            "athlete_id",
            "log_date",
            name="uq_athlete_daily_date",
        ),
        {"extend_existing": True},
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
    )
    athlete_id: Mapped[int] = mapped_column(
        ForeignKey("athlete_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    log_date: Mapped[date] = mapped_column(
        Date, nullable=False, index=True
    )
    status: Mapped[AttendanceStatus] = mapped_column(
        Enum(AttendanceStatus), nullable=False
    )
    session_minutes: Mapped[int] = mapped_column(
        Integer, default=90, nullable=False
    )
    rpe_effort: Mapped[int] = mapped_column(
        Integer, default=7, nullable=False
    )
    notes: Mapped[str] = mapped_column(
        Text, default="", nullable=False
    )
    is_confirmed: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    athlete: Mapped["AthleteProfile"] = relationship(
        "AthleteProfile", back_populates="daily_attendances"
    )


class WeeklyProgress(Base):
    __tablename__ = "weekly_progress"
    __table_args__ = (
        UniqueConstraint(
            "athlete_id",
            "week_start_date",
            "author_role",
            name="uq_athlete_week_role",
        ),
        {"extend_existing": True},
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
    )
    athlete_id: Mapped[int] = mapped_column(
        ForeignKey("athlete_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    author_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    author_role: Mapped[UserRole] = mapped_column(
        Enum(UserRole), nullable=False
    )
    week_start_date: Mapped[date] = mapped_column(
        Date, nullable=False, index=True
    )
    training_load_hours: Mapped[float] = mapped_column(
        Float, default=10.0, nullable=False
    )
    self_rating: Mapped[int] = mapped_column(
        Integer, default=7, nullable=False
    )
    milestones_achieved: Mapped[str] = mapped_column(
        Text, default="", nullable=False
    )
    feedback_notes: Mapped[str] = mapped_column(
        Text, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    athlete: Mapped["AthleteProfile"] = relationship(
        "AthleteProfile", back_populates="weekly_progress_logs"
    )
    author: Mapped["User"] = relationship("User")


class MonthlyScore(Base):
    __tablename__ = "monthly_scores"
    __table_args__ = (
        UniqueConstraint(
            "athlete_id",
            "review_month",
            name="uq_athlete_review_month",
        ),
        {"extend_existing": True},
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
    )
    athlete_id: Mapped[int] = mapped_column(
        ForeignKey("athlete_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    coach_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    review_month: Mapped[str] = mapped_column(
        String(7), nullable=False, index=True
    )

    sporting_performance: Mapped[float] = mapped_column(
        Float, nullable=False
    )
    training_commitment: Mapped[float] = mapped_column(
        Float, nullable=False
    )
    competition_participation: Mapped[float] = mapped_column(
        Float, nullable=False
    )
    discipline_accountability: Mapped[float] = mapped_column(
        Float, nullable=False
    )
    scholarship_eligibility: Mapped[float] = mapped_column(
        Float, nullable=False
    )
    development_potential: Mapped[float] = mapped_column(
        Float, nullable=False
    )

    composite_score: Mapped[float] = mapped_column(
        Float, nullable=False, index=True
    )
    is_flagged: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, index=True
    )
    recommended_category: Mapped[str] = mapped_column(
        String(120), nullable=False
    )
    coach_summary: Mapped[str] = mapped_column(
        Text, default="", nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )

    athlete: Mapped["AthleteProfile"] = relationship(
        "AthleteProfile", back_populates="monthly_scores"
    )
    coach: Mapped["User | None"] = relationship("User")


class ScholarshipDecision(Base):
    __tablename__ = "scholarship_decisions"
    __table_args__ = (
        UniqueConstraint(
            "athlete_id",
            "review_month",
            "period_type",
            name="uq_decision_athlete_month_period",
        ),
        {"extend_existing": True},
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
    )
    athlete_id: Mapped[int] = mapped_column(
        ForeignKey("athlete_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    committee_member_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    review_month: Mapped[str] = mapped_column(
        String(7), nullable=False, index=True
    )
    period_type: Mapped[str] = mapped_column(
        String(20), default="Monthly", nullable=False
    )
    composite_score_at_decision: Mapped[float] = mapped_column(
        Float, nullable=False
    )
    decision_category: Mapped[DecisionCategory] = mapped_column(
        Enum(DecisionCategory), nullable=False
    )
    reason: Mapped[str] = mapped_column(
        Text, nullable=False
    )
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    athlete: Mapped["AthleteProfile"] = relationship(
        "AthleteProfile", back_populates="decisions"
    )
    committee_member: Mapped["User | None"] = relationship("User")


class AthleteContextNote(Base):
    __tablename__ = "athlete_context_notes"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
    )
    athlete_id: Mapped[int] = mapped_column(
        ForeignKey("athlete_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    review_month: Mapped[str] = mapped_column(
        String(7), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(
        String(64), nullable=False
    )
    note: Mapped[str] = mapped_column(
        Text, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    athlete: Mapped["AthleteProfile"] = relationship(
        "AthleteProfile", back_populates="context_notes"
    )


class ImprovementPlanItem(Base):
    __tablename__ = "improvement_plan_items"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
    )
    athlete_id: Mapped[int] = mapped_column(
        ForeignKey("athlete_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    goal_title: Mapped[str] = mapped_column(
        String(200), nullable=False
    )
    target_area: Mapped[str] = mapped_column(
        String(120), nullable=False
    )
    deadline: Mapped[date] = mapped_column(
        Date, nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(40), default="In Progress", nullable=False
    )
    latest_checkin: Mapped[str] = mapped_column(
        Text, default="", nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )

    athlete: Mapped["AthleteProfile"] = relationship(
        "AthleteProfile", back_populates="improvement_plans"
    )


class CoachNotice(Base):
    __tablename__ = "coach_notices"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
    )
    athlete_id: Mapped[int] = mapped_column(
        ForeignKey("athlete_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    coach_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    issued_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    review_month: Mapped[str] = mapped_column(
        String(7), nullable=False, index=True
    )
    message: Mapped[str] = mapped_column(
        Text, nullable=False
    )
    is_resolved: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    athlete: Mapped["AthleteProfile"] = relationship("AthleteProfile")
    coach: Mapped["User | None"] = relationship(
        "User", foreign_keys=[coach_id]
    )
    issued_by: Mapped["User | None"] = relationship(
        "User", foreign_keys=[issued_by_id]
    )


class AttendanceIssue(Base):
    __tablename__ = "attendance_issues"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
    )
    athlete_id: Mapped[int] = mapped_column(
        ForeignKey("athlete_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    log_date: Mapped[date] = mapped_column(
        Date, nullable=False, index=True
    )
    current_status: Mapped[str] = mapped_column(
        String(32), nullable=False
    )
    requested_status: Mapped[str] = mapped_column(
        String(32), nullable=False
    )
    reason: Mapped[str] = mapped_column(
        Text, nullable=False
    )
    is_resolved: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    athlete: Mapped["AthleteProfile"] = relationship("AthleteProfile")


class TournamentResult(Base):
    __tablename__ = "tournament_results"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
    )
    athlete_id: Mapped[int] = mapped_column(
        ForeignKey("athlete_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    coach_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    tournament_name: Mapped[str] = mapped_column(
        String(200), nullable=False
    )
    game_date: Mapped[date] = mapped_column(
        Date, nullable=False, index=True
    )
    opponent_or_event: Mapped[str] = mapped_column(
        String(160), default="", nullable=False
    )
    result_outcome: Mapped[str] = mapped_column(
        String(80), nullable=False
    )
    game_score: Mapped[float] = mapped_column(
        Float, nullable=False
    )
    coach_feedback: Mapped[str] = mapped_column(
        Text, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    athlete: Mapped["AthleteProfile"] = relationship("AthleteProfile")
    coach: Mapped["User | None"] = relationship("User")


class Tournament(Base):
    __tablename__ = "tournaments"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
    )
    name: Mapped[str] = mapped_column(
        String(200), nullable=False
    )
    field: Mapped[str] = mapped_column(
        String(160), nullable=False
    )
    tournament_date: Mapped[date] = mapped_column(
        Date, nullable=False, index=True
    )
    registration_deadline: Mapped[date | None] = mapped_column(
        Date, nullable=True
    )
    is_closed: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    results_published: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    created_by: Mapped["User | None"] = relationship("User")
    entries: Mapped[list["TournamentEntry"]] = relationship(
        "TournamentEntry",
        back_populates="tournament",
        cascade="all, delete-orphan",
    )


class TournamentEntry(Base):
    __tablename__ = "tournament_entries"
    __table_args__ = (
        UniqueConstraint(
            "tournament_id",
            "athlete_id",
            name="uq_tournament_entry",
        ),
        {"extend_existing": True},
    )

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
    )
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey("tournaments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    athlete_id: Mapped[int] = mapped_column(
        ForeignKey("athlete_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    coach_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    selected_field: Mapped[str] = mapped_column(
        String(160), default="", nullable=False
    )
    grade: Mapped[str] = mapped_column(
        String(40), default="", nullable=False
    )
    remarks: Mapped[str] = mapped_column(
        Text, default="", nullable=False
    )
    withdrawn: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    withdraw_reason: Mapped[str] = mapped_column(
        Text, default="", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    tournament: Mapped["Tournament"] = relationship(
        "Tournament", back_populates="entries"
    )
    athlete: Mapped["AthleteProfile"] = relationship("AthleteProfile")
    coach: Mapped["User | None"] = relationship("User")


class Complaint(Base):
    __tablename__ = "complaints"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True
    )
    athlete_id: Mapped[int] = mapped_column(
        ForeignKey("athlete_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category: Mapped[str] = mapped_column(
        String(80), nullable=False
    )
    subject: Mapped[str] = mapped_column(
        String(200), nullable=False
    )
    description: Mapped[str] = mapped_column(
        Text, nullable=False
    )
    send_to_committee: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(40), default="Open", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    athlete: Mapped["AthleteProfile"] = relationship("AthleteProfile")
