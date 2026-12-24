
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import format_review_month
from app.models import (
    AthleteProfile,
    AttendanceStatus,
    DailyAttendance,
    DecisionCategory,
    MonthlyScore,
    UserRole,
    WeeklyProgress,
)


SCORING_WEIGHTS: dict[str, tuple[str, float]] = {
    "sporting_performance": (
        "Sporting Performance & Improvement", 0.25
    ),
    "training_commitment": (
        "Training Commitment & Consistency", 0.20
    ),
    "competition_participation": (
        "Competition Participation & Results", 0.15
    ),
    "discipline_accountability": (
        "Discipline & Accountability", 0.15
    ),
    "scholarship_eligibility": (
        "Scholarship Eligibility & Compliance", 0.15
    ),
    "development_potential": (
        "Development & Future Potential", 0.10
    ),
}

FLAG_THRESHOLD = 65.0
EARLY_WARNING_CEILING = 72.0


@dataclass(frozen=True)
class ScoreEvaluation:
    composite_score: float
    is_flagged: bool
    recommended_category: DecisionCategory
    weighted_breakdown: dict[str, float]


def classify_score(composite_score: float) -> DecisionCategory:
    if composite_score > 80.0:
        return DecisionCategory.CONTINUE

    if composite_score >= 65.0:
        return DecisionCategory.DEVELOPMENT_PLAN

    if composite_score >= 50.0:
        return DecisionCategory.CONDITIONAL

    return DecisionCategory.REVIEW


def compute_composite_score(
    sporting_performance: float,
    training_commitment: float,
    competition_participation: float,
    discipline_accountability: float,
    scholarship_eligibility: float,
    development_potential: float,
) -> ScoreEvaluation:

    parameter_scores = {
        "sporting_performance": sporting_performance,
        "training_commitment": training_commitment,
        "competition_participation": competition_participation,
        "discipline_accountability": discipline_accountability,
        "scholarship_eligibility": scholarship_eligibility,
        "development_potential": development_potential,
    }

    for parameter, score in parameter_scores.items():
        if not (0.0 <= score <= 100.0):
            raise ValueError(
                f"Parameter '{parameter}' must be between 0 and 100, got {score}"
            )

    weighted_breakdown = {
        parameter: round(
            parameter_scores[parameter] * weight,
            2,
        )
        for parameter, (_, weight) in SCORING_WEIGHTS.items()
    }

    composite_score = round(sum(weighted_breakdown.values()), 2)
    is_flagged = composite_score < FLAG_THRESHOLD
    recommended_category = classify_score(composite_score)

    return ScoreEvaluation(
        composite_score=composite_score,
        is_flagged=is_flagged,
        recommended_category=recommended_category,
        weighted_breakdown=weighted_breakdown,
    )


def estimate_live_commitment_signal(
    session: Session,
    athlete_id: int,
    reference_date: date | None = None,
) -> dict:

    current_date = reference_date or date.today()
    month_start = current_date.replace(day=1)
    thirty_days_ago = current_date - timedelta(days=30)

    attendances = list(
        session.scalars(
            select(DailyAttendance).where(
                DailyAttendance.athlete_id == athlete_id,
                DailyAttendance.log_date >= thirty_days_ago,
                DailyAttendance.log_date <= current_date,
            )
        )
    )

    weekly_logs = list(
        session.scalars(
            select(WeeklyProgress).where(
                WeeklyProgress.athlete_id == athlete_id,
                WeeklyProgress.week_start_date >= month_start - timedelta(days=7),
            )
        )
    )

    total_logs = len(attendances)

    present_or_excused = sum(
        1
        for attendance in attendances
        if attendance.status in {
            AttendanceStatus.PRESENT,
            AttendanceStatus.EXCUSED,
        }
    )

    late_count = sum(
        1
        for attendance in attendances
        if attendance.status == AttendanceStatus.LATE
    )

    attendance_rate = (
        round(
            ((present_or_excused + 0.7 * late_count) / total_logs) * 100.0,
            1,
        )
        if total_logs > 0
        else 0.0
    )

    avg_rpe = (
        round(
            sum(attendance.rpe_effort for attendance in attendances)
            / total_logs,
            1,
        )
        if total_logs > 0
        else 0.0
    )

    total_minutes = sum(
        attendance.session_minutes
        for attendance in attendances
    )

    avg_weekly_rating = (
        round(
            sum(log.self_rating for log in weekly_logs)
            / len(weekly_logs),
            1,
        )
        if weekly_logs
        else 0.0
    )

    return {
        "attendance_rate_pct": attendance_rate,
        "sessions_logged_30d": total_logs,
        "total_training_hours_30d": round(total_minutes / 60.0, 1),
        "avg_rpe_30d": avg_rpe,
        "weekly_logs_count": len(weekly_logs),
        "avg_weekly_rating": avg_weekly_rating,
    }


def get_flagged_scores(
    session: Session,
    review_month: str,
) -> list[MonthlyScore]:

    return list(
        session.scalars(
            select(MonthlyScore)
            .where(
                MonthlyScore.review_month == review_month,
                MonthlyScore.is_flagged.is_(True),
            )
            .order_by(MonthlyScore.composite_score.asc())
        )
    )


def evaluate_early_warning(scores_desc: list[MonthlyScore]) -> dict:
    if len(scores_desc) < 2:
        return {
            "is_early_warning": False,
            "delta": 0.0,
            "reason": "",
        }

    latest_score, previous_score = scores_desc[0], scores_desc[1]

    score_change = round(
        latest_score.composite_score - previous_score.composite_score,
        2,
    )

    is_falling_near_threshold = (
        FLAG_THRESHOLD <= latest_score.composite_score < EARLY_WARNING_CEILING
        and score_change <= -2.0
    )

    reason = (
        f"Score is {latest_score.composite_score:.1f} "
        f"(down {abs(score_change):.1f} pts from {previous_score.review_month})"
        if is_falling_near_threshold
        else ""
    )

    return {
        "is_early_warning": is_falling_near_threshold,
        "delta": score_change,
        "reason": reason,
    }


def detect_missing_data_alerts(
    session: Session,
    review_month: str,
    reference_date: date | None = None,
) -> list[dict]:

    current_date = reference_date or date.today()
    seven_days_ago = current_date - timedelta(days=7)
    fourteen_days_ago = current_date - timedelta(days=14)

    athletes = list(
        session.scalars(
            select(AthleteProfile).order_by(AthleteProfile.id.asc())
        )
    )

    alerts: list[dict] = []

    for athlete in athletes:
        if athlete.enrollment_date and (current_date - athlete.enrollment_date).days < 7:
            continue

        missing_items: list[str] = []

        monthly_score = session.scalar(
            select(MonthlyScore.id).where(
                MonthlyScore.athlete_id == athlete.id,
                MonthlyScore.review_month == review_month,
            )
        )

        if monthly_score is None:
            missing_items.append(
                f"Coach monthly 6-parameter score "
                f"({format_review_month(review_month)})"
            )

        coach_weekly_feedback = session.scalar(
            select(WeeklyProgress.id).where(
                WeeklyProgress.athlete_id == athlete.id,
                WeeklyProgress.author_role == UserRole.COACH,
                WeeklyProgress.week_start_date >= fourteen_days_ago,
            )
        )

        if coach_weekly_feedback is None:
            missing_items.append("Coach weekly feedback (last 14 days)")

        recent_attendance = session.scalar(
            select(DailyAttendance.id).where(
                DailyAttendance.athlete_id == athlete.id,
                DailyAttendance.log_date >= seven_days_ago,
            )
        )

        if recent_attendance is None:
            missing_items.append("Athlete daily attendance (last 7 days)")

        if missing_items:
            alerts.append(
                {
                    "athlete_id": athlete.id,
                    "athlete_name": athlete.user.full_name,
                    "sport": athlete.sport,
                    "missing_items": missing_items,
                }
            )

    return alerts


def get_parameter_evidence(
    session: Session,
    athlete_id: int,
    param_key: str,
    review_month: str,
) -> dict:

    signals = estimate_live_commitment_signal(session, athlete_id)

    monthly_score = session.scalar(
        select(MonthlyScore).where(
            MonthlyScore.athlete_id == athlete_id,
            MonthlyScore.review_month == review_month,
        )
    )

    weekly_logs = list(
        session.scalars(
            select(WeeklyProgress)
            .where(WeeklyProgress.athlete_id == athlete_id)
            .order_by(WeeklyProgress.week_start_date.desc())
            .limit(4)
        )
    )

    label, weight = SCORING_WEIGHTS[param_key]

    raw_score = (
        float(getattr(monthly_score, param_key))
        if monthly_score
        else 0.0
    )

    return {
        "label": label,
        "weight_pct": int(weight * 100),
        "raw_score": raw_score,
        "weighted_points": round(raw_score * weight, 2),
        "attendance_rate_pct": signals["attendance_rate_pct"],
        "training_hours_30d": signals["total_training_hours_30d"],
        "avg_rpe_30d": signals["avg_rpe_30d"],
        "coach_summary": (
            monthly_score.coach_summary
            if monthly_score
            else "No monthly summary yet."
        ),
        "weekly_evidence": [
            {
                "week": log.week_start_date.strftime("%d/%m/%Y"),
                "by": log.author_role.value.title(),
                "milestones": log.milestones_achieved,
                "notes": log.feedback_notes,
            }
            for log in weekly_logs
        ],
    }
