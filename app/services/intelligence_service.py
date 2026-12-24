from datetime import date, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import format_local_datetime, format_review_month
from app.models import (
    AthleteContextNote,
    AthleteProfile,
    CoachNotice,
    MonthlyScore,
    ScholarshipDecision,
    TournamentResult,
    UserRole,
    WeeklyProgress,
)
from app.scoring import (
    FLAG_THRESHOLD,
    SCORING_WEIGHTS,
    estimate_live_commitment_signal,
)


def compute_performance_intelligence(
    session: Session, athlete_id: int
) -> dict[str, Any]:
    """Compare monthly performance, identify weak areas, and calculate development trends."""
    monthly_scores = list(
        session.scalars(
            select(MonthlyScore)
            .where(MonthlyScore.athlete_id == athlete_id)
            .order_by(MonthlyScore.review_month.desc())
        )
    )

    if not monthly_scores:
        return {
            "has_data": False,
            "trend_label": "No Data",
            "composite_delta": 0.0,
            "current_score": 0.0,
            "previous_score": None,
            "weaknesses": [],
            "strengths": [],
            "param_deltas": {},
        }

    current_score = monthly_scores[0]
    previous_score = monthly_scores[1] if len(monthly_scores) > 1 else None

    composite_delta = (
        round(
            current_score.composite_score - previous_score.composite_score,
            2,
        )
        if previous_score
        else 0.0
    )

    if previous_score is None:
        trend_label = "Baseline"
    elif composite_delta >= 2.0:
        trend_label = "Improving"
    elif composite_delta <= -2.0:
        trend_label = "Declining"
    else:
        trend_label = "Steady"

    parameter_scores = []
    parameter_deltas = {}

    for parameter, (label, weight) in SCORING_WEIGHTS.items():
        current_value = float(getattr(current_score, parameter))

        previous_value = (
            float(getattr(previous_score, parameter))
            if previous_score
            else current_value
        )

        delta = (
            round(current_value - previous_value, 1)
            if previous_score
            else 0.0
        )

        parameter_deltas[parameter] = {
            "label": label,
            "current": current_value,
            "delta": delta,
            "weight_pct": int(weight * 100),
        }

        parameter_scores.append(
            (parameter, label, current_value, delta)
        )

    sorted_parameters = sorted(
        parameter_scores,
        key=lambda item: item[2],
    )

    weaknesses = [
        {
            "key": parameter,
            "label": label,
            "score": score,
            "delta": delta,
        }
        for parameter, label, score, delta in sorted_parameters[:2]
        if score < 75.0
    ]

    strengths = [
        {
            "key": parameter,
            "label": label,
            "score": score,
            "delta": delta,
        }
        for parameter, label, score, delta in reversed(sorted_parameters[-2:])
    ]

    return {
        "has_data": True,
        "current_month": current_score.review_month,
        "previous_month": previous_score.review_month if previous_score else None,
        "current_score": current_score.composite_score,
        "previous_score": previous_score.composite_score if previous_score else None,
        "composite_delta": composite_delta,
        "trend_label": trend_label,
        "weaknesses": weaknesses,
        "strengths": strengths,
        "param_deltas": parameter_deltas,
        "coach_summary": current_score.coach_summary,
    }


def evaluate_enhanced_early_warning(
    scores_desc: list[MonthlyScore],
) -> dict[str, Any]:
    """Identify performance declines before the scholarship review threshold is reached."""
    if len(scores_desc) < 2:
        return {
            "is_early_warning": False,
            "delta": 0.0,
            "reason": "",
        }

    latest_score = scores_desc[0]
    previous_score = scores_desc[1]

    delta = round(
        latest_score.composite_score - previous_score.composite_score,
        2,
    )

    in_watch_zone_falling = (
        FLAG_THRESHOLD <= latest_score.composite_score < 72.0
        and delta <= -2.0
    )

    sharp_decline = (
        latest_score.composite_score >= FLAG_THRESHOLD
        and delta <= -4.0
    )

    consecutive_drop = False

    if len(scores_desc) >= 3:
        second_previous_score = scores_desc[2]

        if (
            latest_score.composite_score >= FLAG_THRESHOLD
            and latest_score.composite_score
            < previous_score.composite_score
            < second_previous_score.composite_score
        ):
            consecutive_drop = True

    warning_triggered = (
        in_watch_zone_falling or sharp_decline or consecutive_drop
    )

    if not warning_triggered:
        return {
            "is_early_warning": False,
            "delta": delta,
            "reason": "",
        }

    warning_reasons = []

    if in_watch_zone_falling:
        warning_reasons.append(
            f"Score {latest_score.composite_score:.1f} is near 65 threshold "
            f"and falling ({delta:+.1f} pts)"
        )
    elif sharp_decline:
        warning_reasons.append(
            f"Sharp single-month drop of {abs(delta):.1f} pts "
            f"(now {latest_score.composite_score:.1f})"
        )

    if consecutive_drop:
        warning_reasons.append("2 consecutive months of decline")

    return {
        "is_early_warning": True,
        "delta": delta,
        "reason": " • ".join(warning_reasons),
    }


def generate_smart_recommendations(
    session: Session, athlete_id: int
) -> list[dict[str, str]]:
    """Generate measurable recommendations with High, Medium, and Low priorities."""
    intelligence = compute_performance_intelligence(session, athlete_id)
    commitment_signals = estimate_live_commitment_signal(session, athlete_id)

    recommendation_candidates: list[tuple[int, dict[str, str]]] = []

    attendance_rate = commitment_signals["attendance_rate_pct"]

    if attendance_rate < 85.0:
        target_sessions = 18

        if attendance_rate < 70.0:
            priority, severity = "High", 100
        else:
            priority, severity = "Medium", 60

        recommendation_candidates.append(
            (
                severity,
                {
                    "area": "Training Commitment & Attendance",
                    "priority": priority,
                    "recommendation": (
                        f"30-day attendance is {attendance_rate:.1f}%. "
                        f"Target ≥ 85% attendance "
                        f"(at least {target_sessions} of your next 20 sessions) "
                        f"to recover Training Commitment (20%) & Discipline (15%)."
                    ),
                },
            )
        )

    if intelligence["has_data"]:
        for parameter, details in intelligence["param_deltas"].items():
            current_value = details["current"]
            score_delta = details["delta"]
            weight_percentage = details["weight_pct"]

            if current_value >= 78.0 and score_delta > -3.0:
                continue

            if current_value < 55.0 or (
                current_value < 65.0 and weight_percentage >= 20
            ):
                priority = "High"
                severity = 95 - int(current_value) + weight_percentage

            elif current_value < 70.0 or score_delta <= -3.0:
                priority = "Medium"
                severity = 70 - int(current_value) + (weight_percentage // 2)

            else:
                priority = "Low"
                severity = 35 - int(current_value - 70)

            target_score = min(100, int(current_value + 10))

            if parameter == "sporting_performance":
                recommendation = (
                    f"Score is {current_value:.0f}/100 ({score_delta:+.1f}). "
                    f"Schedule 2 targeted technical review drills/week with your "
                    f"coach to reach {target_score}/100."
                )

            elif parameter == "competition_participation":
                recommendation = (
                    f"Score is {current_value:.0f}/100 ({score_delta:+.1f}). "
                    f"Register for at least 1 sanctioned meet or time-trial "
                    f"this month to lift competition points."
                )

            elif parameter == "scholarship_eligibility":
                recommendation = (
                    f"Score is {current_value:.0f}/100 ({score_delta:+.1f}). "
                    f"Complete academic & compliance check-ins before month-end "
                    f"to secure all 15% eligibility points."
                )

            elif parameter == "discipline_accountability":
                recommendation = (
                    f"Score is {current_value:.0f}/100 ({score_delta:+.1f}). "
                    f"Arrive 15 min early for all sessions and log daily "
                    f"attendance within 24h for the next 14 days."
                )

            elif parameter == "development_potential":
                recommendation = (
                    f"Score is {current_value:.0f}/100 ({score_delta:+.1f}). "
                    f"Set 2 measurable skill milestones with your coach "
                    f"in the Plan Tracker."
                )

            else:
                recommendation = (
                    f"Score is {current_value:.0f}/100 ({score_delta:+.1f}). "
                    f"Maintain consistent weekly training load hours "
                    f"to reach {target_score}/100."
                )

            recommendation_candidates.append(
                (
                    severity,
                    {
                        "area": details["label"],
                        "priority": priority,
                        "recommendation": recommendation,
                    },
                )
            )

    if not recommendation_candidates:
        return [
            {
                "area": "Sustained Excellence",
                "priority": "Low",
                "recommendation": (
                    "All parameters and attendance metrics are on track. "
                    "Maintain ≥ 90% attendance and log weekly milestones."
                ),
            }
        ]

    recommendation_candidates.sort(
        key=lambda item: item[0],
        reverse=True,
    )

    return [
        recommendation
        for _, recommendation in recommendation_candidates[:5]
    ]


def _to_local_date(dt) -> date:
    """Convert a UTC or naive-UTC datetime into the local calendar date."""
    aware_datetime = (
        dt.replace(tzinfo=timezone.utc)
        if dt.tzinfo is None
        else dt
    )

    return aware_datetime.astimezone().date()


def build_athlete_development_timeline(
    session: Session,
    athlete_id: int,
    viewer_role: UserRole,
) -> list[dict[str, str]]:
    """Build a chronological timeline of scores, milestones, notes, and decisions."""
    events: list[dict[str, str]] = []

    monthly_scores = session.scalars(
        select(MonthlyScore).where(
            MonthlyScore.athlete_id == athlete_id
        )
    )

    for monthly_score in monthly_scores:
        events.append(
            {
                "_sort": f"{monthly_score.review_month}-28",
                "date": f"28/{format_review_month(monthly_score.review_month)}",
                "type": "Monthly Score",
                "title": (
                    f"Composite Score: {monthly_score.composite_score:.1f}/100 "
                    f"({monthly_score.recommended_category})"
                ),
                "details": (
                    monthly_score.coach_summary
                    or "Monthly 6-parameter evaluation recorded."
                ),
            }
        )

    weekly_progress = session.scalars(
        select(WeeklyProgress).where(
            WeeklyProgress.athlete_id == athlete_id
        )
    )

    for progress in weekly_progress:
        if progress.milestones_achieved or progress.feedback_notes:
            events.append(
                {
                    "_sort": str(progress.week_start_date),
                    "date": progress.week_start_date.strftime("%d/%m/%Y"),
                    "type": f"{progress.author_role.value.title()} Milestone",
                    "title": (
                        progress.milestones_achieved or "Weekly Check-In"
                    ),
                    "details": progress.feedback_notes,
                }
            )

    scholarship_decisions = session.scalars(
        select(ScholarshipDecision).where(
            ScholarshipDecision.athlete_id == athlete_id
        )
    )

    for decision in scholarship_decisions:
        decision_date = _to_local_date(decision.decided_at)

        events.append(
            {
                "_sort": decision_date.strftime("%Y-%m-%d"),
                "date": decision_date.strftime("%d/%m/%Y"),
                "type": f"Committee Decision ({decision.period_type})",
                "title": (
                    f"{decision.decision_category.value} "
                    f"(Score: {decision.composite_score_at_decision:.1f})"
                ),
                "details": decision.reason,
            }
        )

    if viewer_role in {
        UserRole.ATHLETE,
        UserRole.COACH,
        UserRole.COMMITTEE,
    }:
        context_notes = session.scalars(
            select(AthleteContextNote).where(
                AthleteContextNote.athlete_id == athlete_id
            )
        )

        for context_note in context_notes:
            context_date = _to_local_date(context_note.created_at)

            events.append(
                {
                    "_sort": context_date.strftime("%Y-%m-%d"),
                    "date": context_date.strftime("%d/%m/%Y"),
                    "type": f"Context ({context_note.category})",
                    "title": f"Athlete Note — {context_note.category}",
                    "details": context_note.note,
                }
            )

    tournament_results = session.scalars(
        select(TournamentResult).where(
            TournamentResult.athlete_id == athlete_id
        )
    )

    for tournament in tournament_results:
        event_label = (
            f" ({tournament.opponent_or_event})"
            if tournament.opponent_or_event
            else ""
        )

        events.append(
            {
                "_sort": tournament.game_date.strftime("%Y-%m-%d"),
                "date": tournament.game_date.strftime("%d/%m/%Y"),
                "type": "Tournament",
                "title": (
                    f"{tournament.tournament_name}{event_label} — "
                    f"{tournament.result_outcome} "
                    f"(Score: {tournament.game_score:.1f}/100)"
                ),
                "details": tournament.coach_feedback,
            }
        )

    events.sort(
        key=lambda event: event["_sort"],
        reverse=True,
    )

    for event in events:
        event.pop("_sort", None)

    return events


def build_automated_committee_review_packet(
    session: Session,
    review_month: str,
) -> dict[str, Any]:
    """Prepare the monthly committee review data, including scores, trends, and flagged cases."""
    athletes = list(
        session.scalars(
            select(AthleteProfile).order_by(AthleteProfile.id.asc())
        )
    )

    review_rows: list[dict[str, Any]] = []
    review_cases: list[dict[str, Any]] = []

    for athlete in athletes:
        monthly_scores = list(
            session.scalars(
                select(MonthlyScore)
                .where(MonthlyScore.athlete_id == athlete.id)
                .order_by(MonthlyScore.review_month.desc())
            )
        )

        current_score = next(
            (
                score
                for score in monthly_scores
                if score.review_month == review_month
            ),
            None,
        )

        if current_score is None:
            continue

        previous_score = next(
            (
                score
                for score in monthly_scores
                if score.review_month < review_month
            ),
            None,
        )

        month_delta = (
            round(
                current_score.composite_score
                - previous_score.composite_score,
                2,
            )
            if previous_score
            else 0.0
        )

        early_warning = evaluate_enhanced_early_warning(monthly_scores)

        committee_decision = session.scalar(
            select(ScholarshipDecision).where(
                ScholarshipDecision.athlete_id == athlete.id,
                ScholarshipDecision.review_month == review_month,
                ScholarshipDecision.period_type == "Monthly",
            )
        )

        context_note = session.scalar(
            select(AthleteContextNote)
            .where(
                AthleteContextNote.athlete_id == athlete.id,
                AthleteContextNote.review_month == review_month,
            )
            .order_by(AthleteContextNote.created_at.desc())
        )

        row = {
            "athlete_id": athlete.id,
            "athlete_name": athlete.user.full_name,
            "sport": athlete.sport,
            "age_group": athlete.age_group,
            "sporting_performance": current_score.sporting_performance,
            "training_commitment": current_score.training_commitment,
            "competition_participation": current_score.competition_participation,
            "discipline_accountability": current_score.discipline_accountability,
            "scholarship_eligibility": current_score.scholarship_eligibility,
            "development_potential": current_score.development_potential,
            "composite_score": current_score.composite_score,
            "mom_delta": month_delta,
            "is_flagged": current_score.is_flagged,
            "is_early_warning": early_warning["is_early_warning"],
            "early_warning_reason": early_warning["reason"],
            "trend_series": [
                round(score.composite_score, 1)
                for score in reversed(monthly_scores)
            ],
            "athlete_context": (
                f"[{context_note.category}] {context_note.note}"
                if context_note
                else ""
            ),
            "recommended_category": current_score.recommended_category,
            "decision_category": (
                committee_decision.decision_category.value
                if committee_decision
                else "Pending"
            ),
            "decision_reason": (
                committee_decision.reason
                if committee_decision
                else ""
            ),
            "decided_at": (
                format_local_datetime(committee_decision.decided_at)
                if committee_decision
                else ""
            ),
            "coach_summary": current_score.coach_summary,
        }

        review_rows.append(row)

        if current_score.is_flagged or early_warning["is_early_warning"]:
            review_cases.append(row)

    review_rows.sort(
        key=lambda row: row["composite_score"]
    )

    return {
        "review_month": review_month,
        "generated_date": str(date.today()),
        "total_reviewed": len(review_rows),
        "critical_flagged_count": sum(
            1 for row in review_rows if row["is_flagged"]
        ),
        "early_warning_count": sum(
            1
            for row in review_rows
            if row["is_early_warning"] and not row["is_flagged"]
        ),
        "rows": review_rows,
        "recommended_review_cases": review_cases,
    }


def issue_coach_notice(
    session: Session,
    athlete_id: int,
    coach_id: int | None,
    issued_by_id: int,
    review_month: str,
    message: str,
) -> CoachNotice:
    """Create a persistent committee notice for a coach about missing data."""
    notice = CoachNotice(
        athlete_id=athlete_id,
        coach_id=coach_id,
        issued_by_id=issued_by_id,
        review_month=review_month,
        message=message.strip(),
        is_resolved=False,
    )

    session.add(notice)
    session.flush()

    return notice


def get_active_coach_notices(
    session: Session,
    athlete_id: int | None = None,
) -> list[CoachNotice]:
    """Retrieve unresolved committee notices, optionally filtered by athlete."""
    statement = select(CoachNotice).where(
        CoachNotice.is_resolved.is_(False)
    )

    if athlete_id is not None:
        statement = statement.where(
            CoachNotice.athlete_id == athlete_id
        )

    return list(
        session.scalars(
            statement.order_by(CoachNotice.created_at.desc())
        )
    )