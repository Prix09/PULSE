
import pandas as pd
import streamlit as st
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import Permission, hash_password, require_permission, verify_password
from app.config import format_local_datetime, format_review_month, split_grade_position_score
from app.models import (
    AthleteProfile,
    DailyAttendance,
    ImprovementPlanItem,
    MonthlyScore,
    ScholarshipDecision,
    Tournament,
    TournamentEntry,
    User,
    UserRole,
    WeeklyProgress,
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

    nav_page = st.sidebar.radio(
        "Navigation",
        [
            "Overview",
            "Attendance",
            "Tournaments",
            "Plan & Decisions",
            "Change Password",
        ],
        key="parent_nav",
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

    if nav_page == "Overview":
        coach_name = (
            selected_child.coach.full_name
            if selected_child.coach
            else "Unassigned"
        )
        kpi_r1_c1, kpi_r1_c2, kpi_r1_c3 = st.columns(3)
        kpi_r1_c1.metric(
            "Composite Score",
            f"{selected_score.composite_score:.1f} / 100"
            if selected_score
            else "Pending",
        )
        kpi_r1_c2.metric(
            "30-Day Attendance",
            f"{commitment_signals['attendance_rate_pct']:.1f}%",
        )
        kpi_r1_c3.metric("Assigned Coach", coach_name)

        kpi_r2_c1, kpi_r2_c2 = st.columns(2)
        kpi_r2_c1.metric("Scholarship Tier", selected_child.scholarship_tier)

        with kpi_r2_c2:
            render_status_badge(
                selected_score,
                early_warning["is_early_warning"],
            )

        if selected_score:
            chart_col1, chart_col2 = st.columns(2)

            with chart_col1:
                st.plotly_chart(
                    build_points_earned_vs_possible_bars(selected_score),
                    width="stretch",
                    theme=None,
                    config={"displayModeBar": False},
                )

            with chart_col2:
                st.plotly_chart(
                    build_monthly_trend_chart(monthly_scores),
                    width="stretch",
                    theme=None,
                )
        else:
            st.info(f"No evaluation recorded for {format_review_month(review_month)} yet.")

    elif nav_page == "Attendance":
        all_attendance = list(
            session.scalars(
                select(DailyAttendance)
                .where(DailyAttendance.athlete_id == selected_child.id)
                .order_by(DailyAttendance.log_date.desc())
            )
        )

        if all_attendance:
            st.plotly_chart(
                build_attendance_calendar(all_attendance[:35], days=28),
                width="stretch",
                theme=None,
            )

            with st.expander("📅 Attendance Details by Month", expanded=True):
                att_months = sorted(
                    {a.log_date.strftime("%Y-%m") for a in all_attendance} | {review_month},
                    reverse=True,
                )
                att_month_map = {format_review_month(m): m for m in att_months}
                f_att_col1, f_att_col2 = st.columns(2)
                with f_att_col1:
                    chosen_att_label = st.selectbox(
                        "Select Attendance Month",
                        list(att_month_map.keys()),
                        key="parent_att_month",
                    )
                with f_att_col2:
                    chosen_att_status = st.selectbox(
                        "Filter by Status",
                        ["All", "Present", "Late", "Excused", "Absent"],
                        key="parent_att_status_filter",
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
                    filtered_month_att = [
                        a for a in month_att
                        if chosen_att_status == "All" or a.status.value == chosen_att_status
                    ]
                    if filtered_month_att:
                        att_df = pd.DataFrame(
                            [
                                {
                                    "Date": a.log_date.strftime("%d/%m/%Y"),
                                    "Status": a.status.value,
                                    "Minutes": a.session_minutes,
                                    "Notes": a.notes or "—",
                                }
                                for a in filtered_month_att
                            ]
                        )
                        st.dataframe(att_df, width="stretch", hide_index=True)
                    else:
                        st.info(f"No '{chosen_att_status}' attendance logs for {chosen_att_label}.")
                else:
                    st.info(f"No attendance logs for {chosen_att_label}.")
        else:
            st.info("No attendance logs recorded yet.")

    elif nav_page == "Tournaments":
        if child_entries:
            st.subheader("🏆 Tournament Participation & Outcomes")
            tourn_rows = []
            for e in child_entries:
                pos_text, score_text = split_grade_position_score(e.grade, e.withdrawn)
                tourn_rows.append(
                    {
                        "Tournament": e.tournament.name,
                        "Date": e.tournament.tournament_date.strftime("%d/%m/%Y"),
                        "Field": e.selected_field or e.tournament.field,
                        "Status": "Withdrawn" if e.withdrawn else "Joined",
                        "Position": pos_text,
                        "Score": score_text,
                        "Remarks": (
                            e.withdraw_reason
                            if e.withdrawn and e.withdraw_reason
                            else (e.remarks or "—")
                        ),
                    }
                )
            render_wrapped_table(
                tourn_rows,
                columns=[
                    ("Tournament", "Tournament"),
                    ("Date", "Date"),
                    ("Field", "Field"),
                    ("Status", "Status"),
                    ("Position", "Position"),
                    ("Score", "Score"),
                    ("Remarks", "Remarks"),
                ],
            )
        else:
            st.info("No tournament participation records yet.")

    elif nav_page == "Plan & Decisions":
        tab_plan, tab_reviews, tab_decisions = st.tabs(
            ["🎯 Improvement Plan", "📝 Coach Reviews", "🏛️ Committee Decisions"]
        )

        with tab_plan:
            improvement_plans = list(
                session.scalars(
                    select(ImprovementPlanItem)
                    .where(ImprovementPlanItem.athlete_id == selected_child.id)
                    .order_by(ImprovementPlanItem.deadline.asc())
                )
            )

            if improvement_plans:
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
            else:
                st.caption("No improvement plan goals assigned yet.")

        with tab_reviews:
            st.subheader("Monthly Coach Reviews")
            if monthly_scores:
                monthly_review_rows = [
                    {
                        "month": format_review_month(s.review_month),
                        "score": f"{s.composite_score:.1f} / 100",
                        "summary": s.coach_summary or "—",
                    }
                    for s in monthly_scores
                ]
                render_wrapped_table(
                    monthly_review_rows,
                    columns=[
                        ("month", "Month"),
                        ("score", "Composite Score"),
                        ("summary", "Coach Summary"),
                    ],
                )
            else:
                st.caption("No monthly coach reviews recorded yet.")

            st.subheader("Weekly Coach Reviews")
            weekly_coach_reviews = list(
                session.scalars(
                    select(WeeklyProgress)
                    .where(
                        WeeklyProgress.athlete_id == selected_child.id,
                        WeeklyProgress.author_role == UserRole.COACH,
                    )
                    .order_by(WeeklyProgress.week_start_date.desc())
                )
            )
            if weekly_coach_reviews:
                weekly_review_rows = [
                    {
                        "week": w.week_start_date.strftime("%d/%m/%Y"),
                        "hours": f"{w.training_load_hours:.1f} hrs",
                        "rating": f"{w.self_rating} / 10",
                        "milestones": w.milestones_achieved or "—",
                        "feedback": w.feedback_notes,
                    }
                    for w in weekly_coach_reviews
                ]
                render_wrapped_table(
                    weekly_review_rows,
                    columns=[
                        ("week", "Week Starting"),
                        ("hours", "Training Load"),
                        ("rating", "Coach Rating"),
                        ("milestones", "Milestones"),
                        ("feedback", "Coach Feedback"),
                    ],
                )
            else:
                st.caption("No weekly coach reviews recorded yet.")

        with tab_decisions:
            decisions = list(
                session.scalars(
                    select(ScholarshipDecision)
                    .where(ScholarshipDecision.athlete_id == selected_child.id)
                    .order_by(ScholarshipDecision.review_month.desc())
                )
            )

            if decisions:
                render_decision_table(decisions)
            else:
                st.caption("No committee decisions recorded yet.")

    elif nav_page == "Change Password":
        st.subheader("🔑 Change Password")
        with st.form("parent_change_password_form"):
            cur_pass = st.text_input("Current Password", type="password", placeholder="••••••••")
            new_pass = st.text_input("New Password (min 6 chars)", type="password", placeholder="••••••••")
            conf_pass = st.text_input("Confirm New Password", type="password", placeholder="••••••••")
            if st.form_submit_button("Update Password", type="primary"):
                parent_user = session.get(User, auth_user.user_id)
                if parent_user is None or not verify_password(cur_pass, parent_user.password_hash):
                    st.error("Current password is incorrect.")
                elif len(new_pass) < 6:
                    st.error("New password must be at least 6 characters.")
                elif new_pass != conf_pass:
                    st.error("New passwords do not match.")
                else:
                    parent_user.password_hash = hash_password(new_pass)
                    session.commit()
                    st.success("Password updated successfully!")
