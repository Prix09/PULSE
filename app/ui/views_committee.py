
from datetime import date, datetime, timedelta, timezone

import streamlit as st
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import Permission, require_permission
from app.config import format_local_datetime, format_review_month, split_grade_position_score
from app.models import (
    AthleteProfile,
    AttendanceStatus,
    Complaint,
    DailyAttendance,
    DecisionCategory,
    ImprovementPlanItem,
    MonthlyScore,
    ScholarshipDecision,
    Tournament,
    TournamentEntry,
    User,
    UserRole,
    AthleteContextNote,
    WeeklyProgress,
)
from app.schemas import AuthenticatedUser, CreateUserInput, ScholarshipDecisionInput
from app.scoring import classify_score, detect_missing_data_alerts, estimate_live_commitment_signal
from app.services.ai_service import generate_committee_brief
from app.services.export_service import generate_committee_excel_report
from app.services.intelligence_service import (
    build_athlete_development_timeline,
    build_automated_committee_review_packet,
    get_active_coach_notices,
    issue_coach_notice,
)
from app.services.user_service import (
    create_platform_user,
    list_users_by_role,
    list_users_directory,
)
from app.services.vector_service import vector_service
from app.ui.charts import (
    build_attendance_calendar,
    build_attendance_comparison_chart,
    build_cohort_comparison_chart,
    build_monthly_trend_chart,
    build_team_performance_trend_chart,
    build_weekly_improvement_chart,
)
from app.ui.styles import (
    render_decision_table,
    render_hero,
    render_month_selector_sidebar,
    render_wrapped_table,
)


def render_committee_view(session: Session, auth_user: AuthenticatedUser) -> None:
    require_permission(auth_user, Permission.RECORD_SCHOLARSHIP_DECISION)
    render_hero("Scholarship Committee Governance Console", "")

    available_months = list(
        session.scalars(
            select(MonthlyScore.review_month).distinct()
        )
    )
    review_month = render_month_selector_sidebar(
        available_months,
        label="Governance Month",
    )

    nav_page = st.sidebar.radio(
        "Navigation",
        [
            "Governance Overview",
            "Decision Record",
            "Plan Tracker",
            "Tournament",
            "Complaints",
            "Athletes Details",
            "User Management",
            "AI Governance Brief",
            "Exports",
        ],
        key="committee_nav",
    )

    packet = build_automated_committee_review_packet(session, review_month)
    rows = packet["rows"]

    flagged = [row for row in rows if row["is_flagged"]]
    early_warnings = [
        row
        for row in rows
        if row["is_early_warning"] and not row["is_flagged"]
    ]
    pending_count = sum(
        1 for row in rows if row["decision_category"] == "Pending"
    )

    committee_pending_athletes = list(
        session.scalars(
            select(User)
            .where(
                User.role == UserRole.ATHLETE,
                User.is_active.is_(False),
            )
            .order_by(User.created_at.desc())
        )
    )
    committee_missing_alerts = detect_missing_data_alerts(session, review_month)
    committee_context_notes = list(
        session.scalars(
            select(AthleteContextNote)
            .where(AthleteContextNote.review_month == review_month)
            .order_by(AthleteContextNote.created_at.desc())
        )
    )
    committee_complaints = list(
        session.scalars(
            select(Complaint)
            .where(
                Complaint.send_to_committee.is_(True),
                Complaint.status == "Open",
            )
            .order_by(Complaint.created_at.desc())
        )
    )
    notifs = []
    for p_user in committee_pending_athletes:
        notifs.append(("info", f"⏳ **Pending Athlete Approval:** {p_user.full_name} ({p_user.email})"))
    for comp in committee_complaints:
        notifs.append(("warning", f"📣 **Complaint — {comp.athlete.user.full_name} ({comp.category}):** {comp.subject}"))
    for alert in committee_missing_alerts:
        missing_items = " | ".join(alert["missing_items"])
        notifs.append(("warning", f"⚠️ **{alert['athlete_name']}** ({alert['sport']}): {missing_items}"))
    st.session_state["pulse_notifications"] = notifs

    if nav_page == "Governance Overview":
        active_notices = get_active_coach_notices(session)

        notified_ids = {
            notice.athlete_id
            for notice in active_notices
            if notice.review_month == review_month
        }

        missing_alerts = [
            alert
            for alert in detect_missing_data_alerts(session, review_month)
            if alert["athlete_id"] not in notified_ids
        ]

        if committee_complaints:
            with st.expander(
                f"📣 Escalated Athlete Complaints ({len(committee_complaints)})",
                expanded=True,
            ):
                if st.button("Mark All as Read", key="comm_ov_mark_complaints_read"):
                    for c in committee_complaints:
                        c.status = "Read"
                    session.commit()
                    st.rerun()
                for c in committee_complaints:
                    st.warning(
                        f"**{c.athlete.user.full_name}** "
                        f"({c.category} • {c.created_at.strftime('%d/%m/%Y')}): "
                        f"**{c.subject}** — {c.description}"
                    )

        if missing_alerts:
            with st.expander(
                f"⚠️ Missing Data Alerts "
                f"({len(missing_alerts)} athletes incomplete)",
                expanded=True,
            ):
                for alert in missing_alerts:
                    alert_col, action_col = st.columns([4.5, 1.3])
                    missing_text = " | ".join(alert["missing_items"])

                    with alert_col:
                        st.warning(
                            f"**{alert['athlete_name']}** "
                            f"({alert['sport']}): {missing_text}"
                        )

                    with action_col:
                        if st.button(
                            "📢 Notify Coach",
                            key=f"notify_coach_{alert['athlete_id']}",
                            width="stretch",
                        ):
                            athlete = session.get(
                                AthleteProfile,
                                alert["athlete_id"],
                            )

                            issue_coach_notice(
                                session,
                                athlete_id=alert["athlete_id"],
                                coach_id=athlete.coach_id if athlete else None,
                                issued_by_id=auth_user.user_id,
                                review_month=review_month,
                                message=f"Please complete missing data: {missing_text}",
                            )

                            session.commit()
                            st.success(
                                f"Notice sent to coach for "
                                f"{alert['athlete_name']}."
                            )
                            st.rerun()

        athletes = list_users_by_role(session, UserRole.ATHLETE)
        coaches = list_users_by_role(session, UserRole.COACH)
        sports_count = len(
            {
                s.strip().lower()
                for s in (
                    [a.athlete_profile.sport for a in athletes if a.athlete_profile and a.athlete_profile.sport]
                    + [c.sport for c in coaches if c.sport]
                )
                if s.strip()
            }
        )
        kpi_r1_c1, kpi_r1_c2, kpi_r1_c3 = st.columns(3)
        kpi_r1_c1.metric("Number of Athletes", len(athletes))
        kpi_r1_c2.metric("Number of Coaches", len(coaches))
        kpi_r1_c3.metric("Number of Sports", sports_count)

        kpi_r2_c1, kpi_r2_c2, kpi_r2_c3 = st.columns(3)
        kpi_r2_c1.metric("Critical Flagged", len(flagged))
        kpi_r2_c2.metric("Early Warning", len(early_warnings))
        kpi_r2_c3.metric("Pending Decisions", pending_count)

        if flagged or early_warnings:
            st.subheader("🚨 Pre-Meeting Watchlist")
            watchlist_rows = []

            for row in flagged:
                notes_parts = []

                if row["coach_summary"]:
                    notes_parts.append(f"Coach: {row['coach_summary']}")

                if row["athlete_context"]:
                    notes_parts.append(f"Athlete: {row['athlete_context']}")

                watchlist_rows.append(
                    {
                        "status": "Critical (<65)",
                        "athlete": (
                            f"{row['athlete_name']} "
                            f"({row['sport']} • {row['age_group']})"
                        ),
                        "score": f"{row['composite_score']:.1f}",
                        "tier": row["recommended_category"],
                        "decision": row["decision_category"],
                        "context": " | ".join(notes_parts) or "—",
                    }
                )

            for row in early_warnings:
                notes_parts = [row["early_warning_reason"]]

                if row["coach_summary"]:
                    notes_parts.append(f"Coach: {row['coach_summary']}")

                if row["athlete_context"]:
                    notes_parts.append(f"Athlete: {row['athlete_context']}")

                watchlist_rows.append(
                    {
                        "status": "Early Warning",
                        "athlete": (
                            f"{row['athlete_name']} "
                            f"({row['sport']} • {row['age_group']})"
                        ),
                        "score": f"{row['composite_score']:.1f}",
                        "tier": row["recommended_category"],
                        "decision": row["decision_category"],
                        "context": " | ".join(notes_parts),
                    }
                )

            render_wrapped_table(
                watchlist_rows,
                columns=[
                    ("status", "Status"),
                    ("athlete", "Athlete"),
                    ("score", "Score"),
                    ("tier", "Recommended Tier"),
                    ("decision", "Decision"),
                    ("context", "Coach & Athlete Context"),
                ],
            )
        else:
            st.success(
                "No athletes are flagged or in early warning for this review month."
            )

        all_athletes = list(
            session.scalars(
                select(AthleteProfile).order_by(AthleteProfile.id.asc())
            )
        )
        scored_names = {row["athlete_name"] for row in rows}
        chart_rows = list(rows)
        att_chart_rows = []
        scores_by_athlete: dict[str, list[MonthlyScore]] = {}

        for a in all_athletes:
            if a.user.full_name not in scored_names:
                chart_rows.append(
                    {
                        "athlete_name": a.user.full_name,
                        "composite_score": 0.0,
                        "is_flagged": False,
                    }
                )
            commitment_signal = estimate_live_commitment_signal(session, a.id)
            att_chart_rows.append(
                {
                    "athlete_name": a.user.full_name,
                    "attendance_pct": commitment_signal["attendance_rate_pct"],
                }
            )
            ath_scores_desc = list(
                session.scalars(
                    select(MonthlyScore)
                    .where(MonthlyScore.athlete_id == a.id)
                    .order_by(MonthlyScore.review_month.desc())
                )
            )
            if ath_scores_desc:
                scores_by_athlete[a.user.full_name] = ath_scores_desc

        if chart_rows:
            ov_c1, ov_c2 = st.columns(2)
            with ov_c1:
                st.plotly_chart(
                    build_cohort_comparison_chart(chart_rows),
                    width="stretch",
                    theme=None,
                    config={"displayModeBar": False},
                )
            with ov_c2:
                st.plotly_chart(
                    build_attendance_comparison_chart(att_chart_rows),
                    width="stretch",
                    theme=None,
                    config={"displayModeBar": False},
                )

        if scores_by_athlete:
            st.plotly_chart(
                build_team_performance_trend_chart(scores_by_athlete),
                width="stretch",
                theme=None,
                config={"displayModeBar": False},
            )

    elif nav_page == "Athletes Details":
        all_athletes = list(
            session.scalars(
                select(AthleteProfile).order_by(AthleteProfile.id.asc())
            )
        )
        if not all_athletes:
            st.info("No athletes registered yet.")
        else:
            ath_options = {
                f"{a.user.full_name} ({a.sport} • {a.age_group})": a
                for a in all_athletes
            }
            selected_ath_label = st.selectbox(
                "Select Athlete",
                list(ath_options.keys()),
                key="comm_ath_details_select",
            )
            ath = ath_options[selected_ath_label]

            coach_name = ath.coach.full_name if ath.coach else "Unassigned"
            parent_name = ath.parent.full_name if ath.parent else "Unassigned"
            with st.expander("👤 Assigned Coach & Parent / Guardian", expanded=False):
                st.markdown(
                    f"<span style='font-size:0.9rem;'><strong>Assigned Coach:</strong> {coach_name} &nbsp;•&nbsp; "
                    f"<strong>Parent / Guardian:</strong> {parent_name}</span>",
                    unsafe_allow_html=True,
                )

            t_att, t_trends, t_tourn, t_plan, t_timeline = st.tabs(
                [
                    "📅 Attendance",
                    "📈 Weekly & Monthly Trends",
                    "🏆 Tournaments",
                    "🎯 Improvement Plan",
                    "📋 Development Timeline",
                ]
            )

            with t_att:
                ath_att = list(
                    session.scalars(
                        select(DailyAttendance)
                        .where(DailyAttendance.athlete_id == ath.id)
                        .order_by(DailyAttendance.log_date.desc())
                    )
                )
                st.plotly_chart(
                    build_attendance_calendar(ath_att[:35], days=28),
                    width="stretch",
                    theme=None,
                )
                if ath_att:
                    with st.expander("📖 Attendance Details", expanded=False):
                        p1, p2, p3, p4 = st.columns(4)
                        p1.metric("Present Days", sum(1 for a in ath_att if a.status == AttendanceStatus.PRESENT))
                        p2.metric("Late Days", sum(1 for a in ath_att if a.status == AttendanceStatus.LATE))
                        p3.metric("Excused Days", sum(1 for a in ath_att if a.status == AttendanceStatus.EXCUSED))
                        p4.metric("Absent Days", sum(1 for a in ath_att if a.status == AttendanceStatus.ABSENT))

                        f_col1, f_col2 = st.columns([1, 2])
                        with f_col1:
                            status_filter = st.selectbox(
                                "Filter by Status",
                                ["All", "Absent", "Excused", "Late", "Present"],
                                key="comm_ath_tab_att_status_filter",
                            )
                        filtered_att = [
                            a for a in ath_att
                            if status_filter == "All" or a.status.value == status_filter
                        ]
                        if filtered_att:
                            with f_col2:
                                day_options = {
                                    f"{a.log_date.strftime('%d/%m/%Y')} — {a.status.value}": a for a in filtered_att
                                }
                                chosen_day_label = st.selectbox(
                                    "Select a Date to View Specific Reason & Details",
                                    list(day_options.keys()),
                                    key="comm_ath_tab_att_day_picker",
                                )
                            chosen_rec = day_options[chosen_day_label]
                            confirm_label = "Confirmed by Coach" if chosen_rec.is_confirmed else "Pending Coach Approval"
                            st.markdown(
                                f"""
                                <div class="pulse-card" style="padding: 0.9rem 1.15rem;">
                                    <strong>{ath.user.full_name}</strong> • <strong>{chosen_rec.log_date.strftime('%d/%m/%Y')}</strong> •
                                    Status: <strong>{chosen_rec.status.value}</strong> ({confirm_label}) •
                                    Duration: <strong>{chosen_rec.session_minutes} min</strong><br/>
                                    <span style="font-size:0.93rem;"><strong>Reason / Session Notes:</strong> {chosen_rec.notes or 'No notes recorded.'}</span>
                                </div>
                                """,
                                unsafe_allow_html=True,
                            )
                else:
                    st.info("No attendance logs recorded yet.")

            with t_trends:
                ath_monthly = list(
                    session.scalars(
                        select(MonthlyScore)
                        .where(MonthlyScore.athlete_id == ath.id)
                        .order_by(MonthlyScore.review_month.asc())
                    )
                )
                ath_weekly = list(
                    session.scalars(
                        select(WeeklyProgress)
                        .where(WeeklyProgress.athlete_id == ath.id)
                        .order_by(WeeklyProgress.week_start_date.asc())
                    )
                )
                tr1, tr2 = st.columns(2)
                with tr1:
                    if ath_monthly:
                        st.plotly_chart(
                            build_monthly_trend_chart(ath_monthly),
                            width="stretch",
                            theme=None,
                            config={"displayModeBar": False},
                        )
                    else:
                        st.info("No monthly scores yet.")
                with tr2:
                    if ath_weekly:
                        st.plotly_chart(
                            build_weekly_improvement_chart(ath_weekly),
                            width="stretch",
                            theme=None,
                            config={"displayModeBar": False},
                        )
                    else:
                        st.info("No weekly progress entries yet.")

            with t_tourn:
                ath_entries = list(
                    session.scalars(
                        select(TournamentEntry).where(
                            TournamentEntry.athlete_id == ath.id
                        )
                    )
                )
                if ath_entries:
                    st.subheader("Committee Tournaments")
                    t_rows = []
                    for e in ath_entries:
                        pos_text, score_text = split_grade_position_score(e.grade, e.withdrawn)
                        t_rows.append(
                            {
                                "Tournament": e.tournament.name,
                                "Date": e.tournament.tournament_date.strftime("%d/%m/%Y"),
                                "Status": "Withdrawn" if e.withdrawn else "Joined",
                                "Position": pos_text,
                                "Score": score_text,
                                "Remarks": e.withdraw_reason if e.withdrawn and e.withdraw_reason else (e.remarks or "—"),
                            }
                        )
                    render_wrapped_table(
                        t_rows,
                        columns=[
                            ("Tournament", "Tournament"),
                            ("Date", "Date"),
                            ("Status", "Status"),
                            ("Position", "Position"),
                            ("Score", "Score"),
                            ("Remarks", "Remarks"),
                        ],
                    )
                else:
                    st.info("No tournament records yet.")

            with t_plan:
                ath_plans = list(
                    session.scalars(
                        select(ImprovementPlanItem)
                        .where(ImprovementPlanItem.athlete_id == ath.id)
                        .order_by(ImprovementPlanItem.deadline.asc())
                    )
                )
                if ath_plans:
                    plan_rows = [
                        {
                            "goal": p.goal_title,
                            "area": p.target_area,
                            "deadline": f"Due {p.deadline.strftime('%d/%m/%Y')}",
                            "status": p.status,
                            "checkin": p.latest_checkin or "No check-in yet.",
                        }
                        for p in ath_plans
                    ]
                    render_wrapped_table(
                        plan_rows,
                        columns=[
                            ("goal", "Goal"),
                            ("area", "Target Area"),
                            ("deadline", "Deadline"),
                            ("status", "Status"),
                            ("checkin", "Latest Check-in"),
                        ],
                    )
                else:
                    st.info("No improvement plan goals assigned yet.")

            with t_timeline:
                timeline = build_athlete_development_timeline(
                    session,
                    ath.id,
                    auth_user.role,
                )

                if timeline:
                    tf1, tf2, tf3 = st.columns(3)
                    with tf1:
                        type_opts = ["All"] + sorted({row["type"] for row in timeline})
                        chosen_type = st.selectbox("Filter by Type", type_opts, key="comm_tl_type")
                    with tf2:
                        date_opts = ["All"] + sorted({row["date"] for row in timeline}, reverse=True)
                        chosen_date = st.selectbox("Filter by Date", date_opts, key="comm_tl_date")
                    with tf3:
                        source_opts = ["All", "Coach", "Athlete", "Committee"]
                        chosen_source = st.selectbox("Filter by Role", source_opts, key="comm_tl_role")

                    filtered_tl = [
                        row
                        for row in timeline
                        if (chosen_type == "All" or row["type"] == chosen_type)
                        and (chosen_date == "All" or row["date"] == chosen_date)
                        and (
                            chosen_source == "All"
                            or chosen_source.lower() in row["type"].lower()
                            or chosen_source.lower() in row["title"].lower()
                            or (chosen_source == "Coach" and row["type"] == "Monthly Score")
                        )
                    ]
                    if filtered_tl:
                        render_wrapped_table(
                            filtered_tl,
                            columns=[
                                ("date", "Date"),
                                ("type", "Type"),
                                ("title", "Event"),
                                ("details", "Details"),
                            ],
                        )
                    else:
                        st.info("No timeline entries match the selected filters.")
                else:
                    st.info("No development timeline events recorded yet.")

    elif nav_page == "Decision Record":
        if not rows:
            st.info("No monthly scores found for this month yet.")
        else:
            selection_col, period_col = st.columns([2, 1])

            with selection_col:
                athlete_options = {
                    f"{row['athlete_name']} "
                    f"(Monthly Score: {row['composite_score']:.1f})": row
                    for row in rows
                }

                selected_label = st.selectbox(
                    "Select Athlete for Official Decision",
                    list(athlete_options.keys()),
                )
                selected = athlete_options[selected_label]

            with period_col:
                period_type = st.selectbox(
                    "Review Period",
                    ["Monthly", "6-Month", "1-Year"],
                )

            window_limit = (
                1 if period_type == "Monthly"
                else 6 if period_type == "6-Month"
                else 12
            )

            window_scores = list(
                session.scalars(
                    select(MonthlyScore)
                    .where(
                        MonthlyScore.athlete_id == selected["athlete_id"],
                        MonthlyScore.review_month <= review_month,
                    )
                    .order_by(MonthlyScore.review_month.desc())
                    .limit(window_limit)
                )
            )

            period_score = (
                round(
                    sum(score.composite_score for score in window_scores)
                    / len(window_scores),
                    2,
                )
                if window_scores
                else selected["composite_score"]
            )

            period_recommended = classify_score(period_score).value

            st.caption(
                f"**{period_type} Window "
                f"({len(window_scores)} mo ending "
                f"{format_review_month(review_month)}):** "
                f"Average Score = **{period_score:.1f}** • "
                f"Recommended Tier = **{period_recommended}**"
            )

            tab_record, tab_history = st.tabs(
                ["📝 Record Decision", "📜 Decision History"]
            )

            with tab_record:
                existing_decision = session.scalar(
                    select(ScholarshipDecision).where(
                        ScholarshipDecision.athlete_id == selected["athlete_id"],
                        ScholarshipDecision.review_month == review_month,
                        ScholarshipDecision.period_type == period_type,
                    )
                )

                with st.form("committee_decision_form"):
                    category_values = [category.value for category in DecisionCategory]

                    target_category = (
                        existing_decision.decision_category.value
                        if existing_decision
                        else period_recommended
                    )

                    default_index = (
                        category_values.index(target_category)
                        if target_category in category_values
                        else 0
                    )

                    decision_category = st.selectbox(
                        "Official Scholarship Decision",
                        category_values,
                        index=default_index,
                    )

                    reason = st.text_area(
                        "Decision Reason & Conditions (Required)",
                        value=existing_decision.reason if existing_decision else "",
                        placeholder=(
                            "Document the committee rationale, "
                            "60-90 day milestones, or review conditions..."
                        ),
                    )

                    if st.form_submit_button(
                        f"Record {period_type} Decision",
                        type="primary",
                    ):
                        try:
                            payload = ScholarshipDecisionInput(
                                athlete_id=selected["athlete_id"],
                                committee_member_id=auth_user.user_id,
                                review_month=review_month,
                                period_type=period_type,
                                decision_category=DecisionCategory(decision_category),
                                reason=reason.strip(),
                            )

                            now_utc = datetime.now(timezone.utc)

                            if existing_decision:
                                existing_decision.committee_member_id = (
                                    payload.committee_member_id
                                )
                                existing_decision.composite_score_at_decision = (
                                    period_score
                                )
                                existing_decision.decision_category = (
                                    payload.decision_category
                                )
                                existing_decision.reason = payload.reason
                                existing_decision.decided_at = now_utc
                            else:
                                session.add(
                                    ScholarshipDecision(
                                        athlete_id=payload.athlete_id,
                                        committee_member_id=payload.committee_member_id,
                                        review_month=payload.review_month,
                                        period_type=payload.period_type,
                                        composite_score_at_decision=period_score,
                                        decision_category=payload.decision_category,
                                        reason=payload.reason,
                                        decided_at=now_utc,
                                    )
                                )

                            session.commit()

                            vector_service.index_document(
                                doc_id=(
                                    f"decision_{payload.athlete_id}_"
                                    f"{payload.review_month}_{payload.period_type}"
                                ),
                                text=(
                                    f"Committee {payload.period_type} decision "
                                    f"({payload.review_month}): "
                                    f"{payload.decision_category.value}. "
                                    f"Reason: {payload.reason}"
                                ),
                                metadata={
                                    "athlete_id": payload.athlete_id,
                                    "type": "committee_decision",
                                },
                            )

                            st.success(
                                f"{period_type} decision recorded for "
                                f"{selected['athlete_name']} at "
                                f"{format_local_datetime(now_utc)}."
                            )
                            st.rerun()

                        except Exception as exc:
                            st.error(f"Validation error: {exc}")

            with tab_history:
                all_decisions = list(
                    session.scalars(
                        select(ScholarshipDecision)
                        .where(
                            ScholarshipDecision.athlete_id == selected["athlete_id"]
                        )
                        .order_by(ScholarshipDecision.decided_at.desc())
                    )
                )

                if all_decisions:
                    st.subheader(
                        f"Decision Record History — {selected['athlete_name']}"
                    )
                    render_decision_table(all_decisions)
                else:
                    st.info(f"No decisions recorded for {selected['athlete_name']} yet.")

    elif nav_page == "Plan Tracker":
        st.subheader("Active 60–90 Day Improvement Plans")

        plans = list(
            session.scalars(
                select(ImprovementPlanItem).order_by(
                    ImprovementPlanItem.deadline.asc()
                )
            )
        )

        if plans:
            plan_records = [
                {
                    "athlete": plan.athlete.user.full_name,
                    "goal": plan.goal_title,
                    "area": plan.target_area,
                    "deadline": f"Due {plan.deadline.strftime('%d/%m/%Y')}",
                    "status": plan.status,
                    "checkin": plan.latest_checkin or "No check-in yet.",
                }
                for plan in plans
            ]

            render_wrapped_table(
                plan_records,
                columns=[
                    ("athlete", "Athlete"),
                    ("goal", "Goal"),
                    ("area", "Target Area"),
                    ("deadline", "Deadline"),
                    ("status", "Status"),
                    ("checkin", "Latest Check-in"),
                ],
            )
        else:
            st.info("No improvement plan items logged.")

    elif nav_page == "Tournament":
        tournaments = list(
            session.scalars(
                select(Tournament).order_by(Tournament.tournament_date.desc())
            )
        )
        tab_new, tab_sched, tab_edit = st.tabs(
            ["➕ Schedule Tournament", "🏆 Scheduled & Performances", "✏️ Edit Tournament"]
        )

        with tab_sched:
            if not tournaments:
                st.info("No tournaments scheduled yet.")
            else:
                all_entries = list(session.scalars(select(TournamentEntry)))
                field_options = ["All"] + sorted(
                    {
                        (e.selected_field or e.tournament.field)
                        for e in all_entries
                        if (e.selected_field or e.tournament.field)
                    }
                )
                coach_options = ["All"] + sorted(
                    {
                        (e.coach.full_name if e.coach else (e.athlete.coach.full_name if e.athlete.coach else ""))
                        for e in all_entries
                        if (e.coach or e.athlete.coach)
                    }
                )
                f_col0, f_col1, f_col2, f_col3 = st.columns(4)
                with f_col0:
                    tourn_filter = st.selectbox(
                        "Filter by Tournament",
                        ["All"] + [t.name for t in tournaments],
                        key="comm_tourn_name_filter",
                    )
                with f_col1:
                    field_filter = st.selectbox("Filter by Sport / Field", field_options, key="comm_tourn_field_filter")
                with f_col2:
                    coach_filter = st.selectbox("Filter by Coach", coach_options, key="comm_tourn_coach_filter")
                with f_col3:
                    status_filter = st.selectbox("Filter by Status", ["All", "Joined", "Withdrawn"], key="comm_tourn_status_filter")

                visible_tournaments = [
                    t for t in tournaments
                    if tourn_filter == "All" or t.name == tourn_filter
                ]

                for tournament in visible_tournaments:
                    deadline_date = tournament.registration_deadline or (tournament.tournament_date - timedelta(days=1))
                    auto_closed = date.today() >= deadline_date
                    is_closed = tournament.is_closed or auto_closed
                    entries = [e for e in all_entries if e.tournament_id == tournament.id]
                    participant_count = sum(1 for e in entries if not e.withdrawn)
                    status_text = "Closed" if is_closed else "Open"

                    with st.container(border=True):
                        h_col, btn_col = st.columns([4.5, 1.5])
                        with h_col:
                            st.markdown(
                                f"**{tournament.name}** — {tournament.field}  \n"
                                f"Date: **{tournament.tournament_date.strftime('%d/%m/%Y')}** • "
                                f"Deadline: **{deadline_date.strftime('%d/%m/%Y')}** • "
                                f"Status: **{status_text}** • "
                                f"Participants: **{participant_count}**"
                            )
                        with btn_col:
                            if not auto_closed:
                                btn_label = "Reopen" if tournament.is_closed else "Close Registration"
                                if st.button(btn_label, key=f"toggle_tourn_{tournament.id}", width="stretch"):
                                    tournament.is_closed = not tournament.is_closed
                                    session.commit()
                                    st.rerun()

                        filtered_entries = []
                        for e in entries:
                            entry_field = e.selected_field or tournament.field
                            entry_coach = e.coach.full_name if e.coach else (e.athlete.coach.full_name if e.athlete.coach else "—")
                            entry_status = "Withdrawn" if e.withdrawn else "Joined"
                            if field_filter != "All" and entry_field != field_filter:
                                continue
                            if coach_filter != "All" and entry_coach != coach_filter:
                                continue
                            if status_filter != "All" and entry_status != status_filter:
                                continue
                            filtered_entries.append(e)

                        if filtered_entries:
                            entry_rows = []
                            for e in filtered_entries:
                                pos_text, score_text = split_grade_position_score(e.grade, e.withdrawn)
                                entry_coach = e.coach.full_name if e.coach else (e.athlete.coach.full_name if e.athlete.coach else "—")
                                entry_rows.append(
                                    {
                                        "Athlete": e.athlete.user.full_name,
                                        "Field": e.selected_field or tournament.field,
                                        "Coach": entry_coach,
                                        "Status": "Withdrawn" if e.withdrawn else "Joined",
                                        "Position": pos_text,
                                        "Score": score_text,
                                        "Remarks": e.withdraw_reason if e.withdrawn and e.withdraw_reason else (e.remarks or "—"),
                                    }
                                )
                            render_wrapped_table(
                                entry_rows,
                                columns=[
                                    ("Athlete", "Athlete"),
                                    ("Field", "Field"),
                                    ("Coach", "Coach"),
                                    ("Status", "Status"),
                                    ("Position", "Position"),
                                    ("Score", "Score"),
                                    ("Remarks", "Remarks"),
                                ],
                            )
                        elif entries:
                            st.info("No participants match the selected filters.")
                        else:
                            st.info("No athletes have joined this tournament yet.")

        with tab_new:
            st.subheader("Schedule a New Tournament")
            with st.form("committee_tournament_form"):
                t_col1, t_col2, t_col3 = st.columns(3)

                with t_col1:
                    t_name = st.text_input(
                        "Tournament Name",
                        placeholder="e.g., Inter-Academy Cup 2026",
                    )

                with t_col2:
                    t_field = st.text_input(
                        "Fields / Events (comma-separated)",
                        placeholder="e.g., Badminton",
                    )

                with t_col3:
                    t_date = st.date_input(
                        "Tournament Date",
                        value=date.today(),
                        format="DD/MM/YYYY",
                    )

                if st.form_submit_button("Schedule Tournament", type="primary"):
                    fields_clean = ", ".join(
                        [f.strip() for f in t_field.split(",") if f.strip()]
                    )
                    if not t_name.strip() or not fields_clean:
                        st.error("Please enter both tournament name and at least one field.")
                    else:
                        new_tournament = Tournament(
                            name=t_name.strip(),
                            field=fields_clean,
                            tournament_date=t_date,
                            registration_deadline=t_date - timedelta(days=1),
                            is_closed=False,
                            created_by_id=auth_user.user_id,
                        )
                        session.add(new_tournament)
                        session.commit()
                        st.success(
                            f"Scheduled '{new_tournament.name}' ({new_tournament.field}). "
                            "Coaches and athletes have been notified."
                        )
                        st.rerun()

        with tab_edit:
            st.subheader("Edit Scheduled Tournament")
            if not tournaments:
                st.info("No tournaments available to edit.")
            else:
                edit_options = {
                    f"{t.name} ({t.tournament_date.strftime('%d/%m/%Y')})": t
                    for t in tournaments
                }
                chosen_edit_label = st.selectbox(
                    "Select Tournament to Edit",
                    list(edit_options.keys()),
                    key="comm_edit_tourn_select",
                )
                target_tourn = edit_options[chosen_edit_label]
                target_deadline = target_tourn.registration_deadline or (target_tourn.tournament_date - timedelta(days=1))

                with st.form(f"edit_tourn_form_{target_tourn.id}"):
                    ec1, ec2 = st.columns(2)
                    with ec1:
                        edit_t_name = st.text_input("Tournament Name", value=target_tourn.name)
                        edit_t_date = st.date_input(
                            "Tournament Date",
                            value=target_tourn.tournament_date,
                            format="DD/MM/YYYY",
                        )
                    with ec2:
                        edit_t_field = st.text_input("Fields / Events", value=target_tourn.field)
                        edit_t_deadline = st.date_input(
                            "Registration Deadline",
                            value=target_deadline,
                            format="DD/MM/YYYY",
                        )
                    if st.form_submit_button("Save Tournament Changes", type="primary"):
                        if not edit_t_name.strip() or not edit_t_field.strip():
                            st.error("Tournament name and field are required.")
                        else:
                            target_tourn.name = edit_t_name.strip()
                            target_tourn.field = edit_t_field.strip()
                            target_tourn.tournament_date = edit_t_date
                            target_tourn.registration_deadline = edit_t_deadline
                            session.commit()
                            st.success(f"Updated '{target_tourn.name}'.")
                            st.rerun()

    elif nav_page == "Complaints":
        st.subheader("📣 Athlete Complaints (Escalated to Committee)")
        comm_complaints = list(
            session.scalars(
                select(Complaint)
                .where(Complaint.send_to_committee.is_(True))
                .order_by(Complaint.created_at.desc())
            )
        )
        if comm_complaints:
            all_ath_names = sorted(
                {a.user.full_name for a in session.scalars(select(AthleteProfile))}
            )
            cf1, cf2, cf3 = st.columns(3)
            with cf1:
                ath_filter = st.selectbox(
                    "Filter by Athlete",
                    ["All"] + all_ath_names,
                    key="comm_comp_ath",
                )
            with cf2:
                cat_filter = st.selectbox(
                    "Filter by Category",
                    ["All"] + sorted({c.category for c in comm_complaints}),
                    key="comm_comp_cat",
                )
            with cf3:
                date_filter = st.date_input(
                    "Filter by Date",
                    value=None,
                    format="DD/MM/YYYY",
                    key="comm_comp_date",
                )
            filtered_comm = [
                c for c in comm_complaints
                if (ath_filter == "All" or c.athlete.user.full_name == ath_filter)
                and (cat_filter == "All" or c.category == cat_filter)
                and (date_filter is None or c.created_at.date() == date_filter)
            ]
            for c in filtered_comm:
                with st.expander(
                    f"{c.athlete.user.full_name} — {c.subject} • {c.created_at.strftime('%d/%m/%Y')}",
                    expanded=False,
                ):
                    st.write(c.description)
        else:
            st.info("No complaints escalated to the committee.")

    elif nav_page == "User Management":
        require_permission(auth_user, Permission.MANAGE_USERS)
        st.subheader("Add New Platform Member")

        role_label_map = {
            "Athlete": UserRole.ATHLETE,
            "Coach": UserRole.COACH,
            "Committee": UserRole.COMMITTEE,
            "Parent / Guardian": UserRole.PARENT,
        }

        selected_role_label = st.selectbox(
            "Member Role",
            list(role_label_map.keys()),
            key="comm_new_user_role",
        )
        selected_role = role_label_map[selected_role_label]

        coaches = list_users_by_role(session, UserRole.COACH)
        parents = list_users_by_role(session, UserRole.PARENT)
        all_athletes_list = list(
            session.scalars(
                select(AthleteProfile).order_by(AthleteProfile.id.asc())
            )
        )
        athlete_link_map = {a.user.full_name: a for a in all_athletes_list}

        with st.form("committee_create_user_form"):
            user_col1, user_col2 = st.columns(2)

            with user_col1:
                new_name = st.text_input(
                    "Full Name",
                    placeholder="e.g., Jordan Rivera",
                )
                new_email = st.text_input(
                    "Login Email",
                    placeholder="jordan@pulse.org",
                )

            with user_col2:
                new_password = st.text_input(
                    "Initial Password (min 6 chars)",
                    type="password",
                    placeholder="Set login password",
                )

                if selected_role in (UserRole.ATHLETE, UserRole.COACH):
                    new_sport = st.text_input("Sport", value="Badminton")
                elif selected_role == UserRole.PARENT:
                    linked_athlete_names = st.multiselect(
                        "Link Athlete(s)",
                        list(athlete_link_map.keys()),
                        key="comm_parent_link_athletes",
                    )

            if selected_role != UserRole.PARENT:
                linked_athlete_names = []

            if selected_role == UserRole.ATHLETE:
                athlete_col1, athlete_col2, athlete_col3, athlete_col4 = (
                    st.columns(4)
                )

                with athlete_col1:
                    new_age = st.text_input("Age Group", value="U18")

                with athlete_col2:
                    new_tier = st.selectbox(
                        "Scholarship Tier",
                        ["Full Scholarship", "Partial Scholarship"],
                    )

                with athlete_col3:
                    coach_map = {"Unassigned": None}

                    for coach in coaches:
                        coach_map[coach.full_name] = coach.id

                    chosen_coach = st.selectbox(
                        "Assigned Coach",
                        list(coach_map.keys()),
                    )

                with athlete_col4:
                    parent_map = {"Unassigned": None}

                    for parent in parents:
                        parent_map[parent.full_name] = parent.id

                    chosen_parent = st.selectbox(
                        "Linked Parent",
                        list(parent_map.keys()),
                    )
            else:
                if selected_role != UserRole.COACH:
                    new_sport = ""
                new_age = "U18"
                new_tier = "Full Scholarship"
                coach_map = {"Unassigned": None}
                chosen_coach = "Unassigned"
                parent_map = {"Unassigned": None}
                chosen_parent = "Unassigned"

            if st.form_submit_button(
                "Create Member Account",
                type="primary",
            ):
                try:
                    chosen_coach_id = coach_map[chosen_coach]
                    chosen_sport = new_sport or "Badminton"
                    if selected_role == UserRole.ATHLETE and chosen_coach_id is not None:
                        existing_athlete = session.scalar(
                            select(AthleteProfile).where(AthleteProfile.coach_id == chosen_coach_id).limit(1)
                        )
                        if existing_athlete and existing_athlete.sport.strip().lower() != chosen_sport.strip().lower():
                            raise ValueError(
                                f"Selected coach already manages '{existing_athlete.sport}'. Each coach can only manage 1 sport."
                            )

                    payload = CreateUserInput(
                        full_name=new_name,
                        email=new_email,
                        password=new_password,
                        role=selected_role,
                        sport=chosen_sport,
                        age_group=new_age,
                        scholarship_tier=new_tier,
                        coach_id=chosen_coach_id,
                        parent_id=parent_map[chosen_parent],
                    )

                    created = create_platform_user(session, payload)
                    if selected_role == UserRole.PARENT and linked_athlete_names:
                        for ath_name in linked_athlete_names:
                            ath_obj = athlete_link_map.get(ath_name)
                            if ath_obj is not None:
                                ath_obj.parent_id = created.id
                    session.commit()

                    st.session_state["last_created_creds"] = {
                        "name": created.full_name,
                        "role": created.role.value.title(),
                        "email": created.email,
                        "password": new_password,
                    }
                    st.rerun()

                except Exception as exc:
                    st.error(f"Could not create account: {exc}")

        if "last_created_creds" in st.session_state:
            credentials = st.session_state.pop("last_created_creds")

            st.success(
                f"Account created for **{credentials['name']}** "
                f"({credentials['role']})! "
                f"Login Email: `{credentials['email']}` | "
                f"Password: `{credentials['password']}`"
            )

        st.subheader("Registered Platform Directory")

        directory_rows = list_users_directory(session)
        dir_col1, dir_col2 = st.columns(2)
        with dir_col1:
            dir_role_filter = st.selectbox(
                "Filter by Role",
                ["All"] + sorted({r["role"] for r in directory_rows}),
                key="comm_dir_role_filter",
            )
        with dir_col2:
            dir_search = st.text_input(
                "Search by Name or Email",
                placeholder="Type a name or email...",
                key="comm_dir_search",
            ).strip().lower()

        filtered_directory = [
            r for r in directory_rows
            if (dir_role_filter == "All" or r["role"] == dir_role_filter)
            and (
                not dir_search
                or dir_search in r["name"].lower()
                or dir_search in r["email"].lower()
                or dir_search in r["details"].lower()
            )
        ]

        render_wrapped_table(
            filtered_directory,
            columns=[
                ("name", "Name"),
                ("role", "Role"),
                ("email", "Email"),
                ("details", "Profile & Linkages"),
                ("joined", "Joined"),
            ],
        )

    elif nav_page == "AI Governance Brief":
        if st.button(
            "Generate Executive Committee Brief",
            type="primary",
        ):
            with st.spinner(
                "Synthesizing cohort scores and flagged watchlist..."
            ):
                brief = generate_committee_brief(review_month, rows)

            st.markdown(brief)

    elif nav_page == "Exports":
        require_permission(auth_user, Permission.EXPORT_REPORTS)
        st.subheader("Download Official Governance Report")

        xlsx_bytes = generate_committee_excel_report(review_month, rows)

        st.download_button(
            label="📊 Download Excel Workbook (.xlsx)",
            data=xlsx_bytes,
            file_name=f"PULSE_Governance_{review_month}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
        )
