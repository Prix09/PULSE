
import streamlit as st
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import Permission, require_permission
from app.config import format_local_datetime, format_review_month
from app.models import (
    AthleteProfile,
    DailyAttendance,
    ImprovementPlanItem,
    MonthlyScore,
    ScholarshipDecision,
    TournamentResult,
)
from app.schemas import AuthenticatedUser
from app.scoring import estimate_live_commitment_signal, evaluate_early_warning
from app.services.intelligence_service import get_active_coach_notices
from app.ui.charts import (
    build_attendance_calendar,
    build_monthly_trend_chart,
    build_points_earned_vs_possible_bars,
)
from app.ui.styles import (
    render_decision_table,
    render_hero,
    render_status_badge,
    render_tournament_table,
    render_wrapped_table,
)


def render_parent_view(session: Session, auth_user: AuthenticatedUser) -> None:
    require_permission(auth_user, Permission.VIEW_CHILD_STATUS)

    render_hero(
        "Parent & Guardian Scholarship Portal",
        f"Read-only view for {auth_user.full_name}",
    )

    children = list(
        session.scalars(
            select(AthleteProfile).where(
                AthleteProfile.parent_id == auth_user.user_id
            )
        )
    )

    if not children:
        st.info("No athlete profiles are linked to your parent/guardian account.")
        return

    child_options = {
        f"{child.user.full_name} ({child.sport})": child
        for child in children
    }
    selected_name = st.selectbox("Select Athlete", list(child_options.keys()))
    selected_child = child_options[selected_name]

    coach_notices = get_active_coach_notices(
        session,
        athlete_id=selected_child.id,
    )

    for notice in coach_notices:
        st.warning(
            f"📢 **Committee Notice to Coach "
            f"({format_review_month(notice.review_month)}):** "
            f"{notice.message} "
            f"*(Issued {format_local_datetime(notice.created_at)})*"
        )

    commitment_signals = estimate_live_commitment_signal(
        session,
        selected_child.id,
    )

    monthly_scores = list(
        session.scalars(
            select(MonthlyScore)
            .where(MonthlyScore.athlete_id == selected_child.id)
            .order_by(MonthlyScore.review_month.desc())
        )
    )

    latest_score = monthly_scores[0] if monthly_scores else None
    early_warning = evaluate_early_warning(monthly_scores)

    metric_col1, metric_col2, metric_col3, metric_col4 = st.columns(4)

    metric_col1.metric(
        "Latest Composite Score",
        f"{latest_score.composite_score:.1f} / 100"
        if latest_score
        else "Pending",
    )
    metric_col2.metric(
        "30-Day Attendance",
        f"{commitment_signals['attendance_rate_pct']:.1f}%",
    )
    metric_col3.metric("Scholarship Tier", selected_child.scholarship_tier)

    with metric_col4:
        render_status_badge(
            latest_score,
            early_warning["is_early_warning"],
        )

    if latest_score:
        chart_col1, chart_col2 = st.columns(2)

        with chart_col1:
            st.plotly_chart(
                build_points_earned_vs_possible_bars(latest_score),
                use_container_width=True,
                theme=None,
            )

        with chart_col2:
            st.plotly_chart(
                build_monthly_trend_chart(monthly_scores),
                use_container_width=True,
                theme=None,
            )

        st.subheader(
            f"Coach Evaluation Summary "
            f"({format_review_month(latest_score.review_month)})"
        )
        st.info(latest_score.coach_summary or "No coach summary recorded yet.")

    attendance_records = list(
        session.scalars(
            select(DailyAttendance)
            .where(DailyAttendance.athlete_id == selected_child.id)
            .order_by(DailyAttendance.log_date.desc())
            .limit(35)
        )
    )

    if attendance_records:
        st.plotly_chart(
            build_attendance_calendar(attendance_records, days=28),
            use_container_width=True,
            theme=None,
        )

    improvement_plans = list(
        session.scalars(
            select(ImprovementPlanItem)
            .where(ImprovementPlanItem.athlete_id == selected_child.id)
            .order_by(ImprovementPlanItem.deadline.asc())
        )
    )

    if improvement_plans:
        st.subheader("Development / Improvement Plan Goals")

        plan_records = [
            {
                "goal": plan.goal_title,
                "area": plan.target_area,
                "deadline": f"Due {plan.deadline.strftime('%d/%m/%Y')}",
                "status": plan.status,
                "checkin": plan.latest_checkin or "No check-in yet.",
            }
            for plan in improvement_plans
        ]

        render_wrapped_table(
            plan_records,
            columns=[
                ("goal", "Goal"),
                ("area", "Target Area"),
                ("deadline", "Deadline"),
                ("status", "Status"),
                ("checkin", "Latest Check-in"),
            ],
        )

    decisions = list(
        session.scalars(
            select(ScholarshipDecision)
            .where(ScholarshipDecision.athlete_id == selected_child.id)
            .order_by(ScholarshipDecision.review_month.desc())
        )
    )

    st.subheader("Official Committee Decision Record")

    if decisions:
        render_decision_table(decisions)
    else:
        st.caption("No committee decisions recorded yet.")

    tournament_results = list(
        session.scalars(
            select(TournamentResult)
            .where(TournamentResult.athlete_id == selected_child.id)
            .order_by(TournamentResult.game_date.desc())
        )
    )

    if tournament_results:
        st.subheader("Tournament & Game Scores")
        render_tournament_table(tournament_results)
