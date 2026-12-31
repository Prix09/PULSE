
from datetime import datetime, date
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models import AttendanceStatus, DecisionCategory, UserRole


class DailyAttendanceInput(BaseModel):
    athlete_id: int
    log_date: date
    status: AttendanceStatus
    session_minutes: int = Field(ge=0, le=600)
    rpe_effort: int = Field(ge=1, le=10)
    notes: str = Field(default="", max_length=1000)


class WeeklyProgressInput(BaseModel):
    athlete_id: int
    author_id: int
    author_role: UserRole
    week_start_date: date
    training_load_hours: float = Field(ge=0.0, le=60.0)
    self_rating: int = Field(ge=1, le=10)
    milestones_achieved: str = Field(default="", max_length=1000)
    feedback_notes: str = Field(min_length=3, max_length=2000)


class MonthlyScoreInput(BaseModel):
    athlete_id: int
    coach_id: int
    review_month: str = Field(pattern=r"^\d{4}-\d{2}$")

    sporting_performance: float = Field(ge=0.0, le=100.0)
    training_commitment: float = Field(ge=0.0, le=100.0)
    competition_participation: float = Field(ge=0.0, le=100.0)
    discipline_accountability: float = Field(ge=0.0, le=100.0)
    scholarship_eligibility: float = Field(ge=0.0, le=100.0)
    development_potential: float = Field(ge=0.0, le=100.0)

    coach_summary: str = Field(default="", max_length=2500)


class ScholarshipDecisionInput(BaseModel):
    athlete_id: int
    committee_member_id: int
    review_month: str = Field(pattern=r"^\d{4}-\d{2}$")
    period_type: Literal["Monthly", "6-Month", "1-Year"] = "Monthly"
    decision_category: DecisionCategory
    reason: str = Field(min_length=5, max_length=2500)


class AuthenticatedUser(BaseModel):
    user_id: int
    email: str
    full_name: str
    role: UserRole
    exp: datetime | None = None

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class AthleteContextNoteInput(BaseModel):
    athlete_id: int
    review_month: str = Field(pattern=r"^\d{4}-\d{2}$")
    category: str = Field(min_length=2, max_length=64)
    note: str = Field(min_length=5, max_length=1500)


class ImprovementPlanInput(BaseModel):
    athlete_id: int
    goal_title: str = Field(min_length=3, max_length=200)
    target_area: str = Field(min_length=2, max_length=120)
    deadline: date
    status: str = Field(default="In Progress")
    latest_checkin: str = Field(default="", max_length=1000)


class CreateUserInput(BaseModel):
    full_name: str = Field(min_length=2, max_length=255)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    role: UserRole

    sport: str = Field(default="Badminton", max_length=120)
    age_group: str = Field(default="U18", max_length=64)
    scholarship_tier: str = Field(
        default="Full Scholarship",
        max_length=64,
    )

    coach_id: int | None = None
    parent_id: int | None = None
    requested_parent_name: str | None = Field(default=None, max_length=255)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned_email = value.strip().lower()

        if "@" not in cleaned_email or "." not in cleaned_email.split("@")[-1]:
            raise ValueError("Please enter a valid email address.")

        return cleaned_email


class TournamentResultInput(BaseModel):
    athlete_id: int
    coach_id: int
    tournament_name: str = Field(min_length=2, max_length=200)
    game_date: date
    opponent_or_event: str = Field(default="", max_length=160)
    result_outcome: str = Field(min_length=2, max_length=80)
    game_score: float = Field(ge=0.0, le=100.0)
    coach_feedback: str = Field(min_length=3, max_length=2000)
