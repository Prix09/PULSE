
import pandas as pd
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
    Tournament,
    TournamentEntry,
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
    render_month_selector_sidebar,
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

    available_months = list(
        session.scalars(
            select(MonthlyScore.review_month).distinct()
        )
    )
    review_month = render_month_selector_sidebar(
        available_months,
        label="Review Month",
    )

    coach_notices = get_active_coach_notices(
        session,
        athlete_id=selected_child.id,
    )

    scheduled_tournaments = list(
        session.scalars(
            select(Tournament).order_by(Tournament.tournament_date.desc())
        )
    )
    child_entries = list(
        session.scalars(
            select(TournamentEntry).where(
                TournamentEntry.athlete_id == selected_child.id
            )
        )
    )
    entry_by_tourn = {e.tournament_id: e for e in child_entries}

    notifs = []
    for notice in coach_notices:
        notifs.append((
            "warning",
            f"📢 **Committee Notice to Coach ({format_review_month(notice.review_month)}):** "
            f"{notice.message} *(Issued {format_local_datetime(notice.created_at)})*",
        ))
    for t in scheduled_tournaments:
        e = entry_by_tourn.get(t.id)
        if e and e.withdrawn:
            reason_txt = f" — Reason: {e.withdraw_reason}" if e.withdraw_reason else ""
            notifs.append((
                "warning",
                f"🏆 **{t.name}** ({e.selected_field or t.field}): Withdrawn{reason_txt}",
            ))
        elif e:
            outcome_txt = f" | Outcome: {e.grade}" if e.grade else " | Outcome: Pending"
            review_txt = f" | Coach Review: {e.remarks}" if e.remarks else ""
            notifs.append((
                "info",
                f"🏆 **{t.name}** ({e.selected_field or t.field}): Participating{outcome_txt}{review_txt}",
            ))
        else:
            notifs.append((
                "info",
                f"🏆 **Tournament Scheduled:** {t.name} ({t.field}) on {t.tournament_date.strftime('%d/%m/%Y')}",
            ))
    st.session_state["pulse_notifications"] = notifs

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

    selected_score = next(
        (s for s in monthly_scores if s.review_month == review_month),
        None,
    )
    early_warning = evaluate_early_warning(monthly_scores)

    metric_col1, metric_col2, metric_col3, metric_col4 = st.columns(4)

    metric_col1.metric(
        f"Composite Score ({format_review_month(review_month)})",
        f"{selected_score.composite_score:.1f} / 100"
        if selected_score
        else "Pending",
    )
    metric_col2.metric(
        "30-Day Attendance",
        f"{commitment_signals['attendance_rate_pct']:.1f}%",
    )
    metric_col3.metric("Scholarship Tier", selected_child.scholarship_tier)

    with metric_col4:
        render_status_badge(
            selected_score,
            early_warning["is_early_warning"],
        )

    if selected_score:
        chart_col1, chart_col2 = st.columns(2)

        with chart_col1:
            st.plotly_chart(
                build_points_earned_vs_possible_bars(selected_score),
                use_container_width=True,
                theme=None,
                config={"displayModeBar": False},
            )

        with chart_col2:
            st.plotly_chart(
                build_monthly_trend_chart(monthly_scores),
                use_container_width=True,
                theme=None,
            )

        st.subheader(
            f"Coach Evaluation Summary "
            f"({format_review_month(selected_score.review_month)})"
        )
        st.info(selected_score.coach_summary or "No coach summary recorded yet.")
    else:
        st.info(f"No evaluation recorded for {format_review_month(review_month)} yet.")

    all_attendance = list(
        session.scalars(
            select(DailyAttendance)
            .where(DailyAttendance.athlete_id == selected_child.id)
            .order_by(DailyAttendance.log_date.desc())
        )
    )

    if all_attendance:
        with st.expander("📅 Attendance Details by Month", expanded=False):
            att_months = sorted(
                {a.log_date.strftime("%Y-%m") for a in all_attendance} | {review_month},
                reverse=True,
            )
            att_month_map = {format_review_month(m): m for m in att_months}
            chosen_att_label = st.selectbox(
                "Select Attendance Month",
                list(att_month_map.keys()),
                key="parent_att_month",
            )
            chosen_att_ym = att_month_map[chosen_att_label]
            month_att = [
                a for a in all_attendance
                if a.log_date.strftime("%Y-%m") == chosen_att_ym
            ]
            if month_att:
                a1, a2, a3, a4 = st.columns(4)
                a1.metric("Present", sum(1 for a in month_att if a.status.value == "Present"))
                a2.metric("Late", sum(1 for a in month_att if a.status.value == "Late"))
                a3.metric("Excused", sum(1 for a in month_att if a.status.value == "Excused"))
                a4.metric("Absent", sum(1 for a in month_att if a.status.value == "Absent"))
                att_df = pd.DataFrame(
                    [
                        {
                            "Date": a.log_date.strftime("%d/%m/%Y"),
                            "Status": a.status.value,
                            "Minutes": a.session_minutes,
                            "Notes": a.notes or "—",
                        }
                        for a in month_att
                    ]
                )
                st.dataframe(att_df, use_container_width=True, hide_index=True)
            else:
                st.info(f"No attendance logs for {chosen_att_label}.")

        st.plotly_chart(
            build_attendance_calendar(all_attendance[:35], days=28),
            use_container_width=True,
            theme=None,
        )

    if child_entries:
        st.subheader("🏆 Tournament Participation & Outcomes")
        tourn_rows = [
            {
                "Tournament": e.tournament.name,
                "Date": e.tournament.tournament_date.strftime("%d/%m/%Y"),
                "Field": e.selected_field or e.tournament.field,
                "Status": "Withdrawn" if e.withdrawn else "Joined",
                "Outcome / Grade": "Withdrawn" if e.withdrawn else (e.grade or "Pending"),
                "Coach Review / Reason": (
                    e.withdraw_reason
                    if e.withdrawn and e.withdraw_reason
                    else (e.remarks or "—")
                ),
            }
            for e in child_entries
        ]
        st.dataframe(pd.DataFrame(tourn_rows), use_container_width=True, hide_index=True)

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
