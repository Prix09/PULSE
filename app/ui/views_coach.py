
from datetime import date, timedelta

import pandas as pd
import streamlit as st
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import Permission, require_permission
from app.config import format_local_datetime, format_review_month, split_grade_position_score
from app.models import (
    AthleteContextNote,
    AthleteProfile,
    AttendanceIssue,
    AttendanceStatus,
    Complaint,
    DailyAttendance,
    ImprovementPlanItem,
    MonthlyScore,
    Tournament,
    TournamentEntry,
    TournamentResult,
    User,
    UserRole,
    WeeklyProgress,
)
from app.schemas import (
    AuthenticatedUser,
    DailyAttendanceInput,
    ImprovementPlanInput,
    MonthlyScoreInput,
    TournamentResultInput,
    WeeklyProgressInput,
)
from app.scoring import (
    SCORING_WEIGHTS,
    compute_composite_score,
    detect_missing_data_alerts,
    estimate_live_commitment_signal,
)
from app.services.intelligence_service import (
    build_athlete_development_timeline,
    compute_performance_intelligence,
    evaluate_enhanced_early_warning,
    generate_smart_recommendations,
    get_active_coach_notices,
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
    render_hero,
    render_month_selector_sidebar,
    render_wrapped_table,
)


def _roster_status_label(monthly_score, is_early_warning: bool) -> str:
    if monthly_score and monthly_score.is_flagged:
        return "FLAGGED (<65)"

    if is_early_warning:
        return "EARLY WARNING"

    if monthly_score:
        return "OK"

    return "PENDING"


def render_coach_view(session: Session, auth_user: AuthenticatedUser) -> None:
    require_permission(auth_user, Permission.SUBMIT_MONTHLY_SCORES)

    render_hero(
        "Coach Evaluation & Feedback Hub",
        "Submit weekly feedback, monthly scores & manage plans",
    )

    athletes = list(
        session.scalars(
            select(AthleteProfile)
            .join(User, AthleteProfile.user_id == User.id)
            .where(
                AthleteProfile.coach_id == auth_user.user_id,
                User.is_active.is_(True),
            )
            .order_by(AthleteProfile.id.asc())
        )
    )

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
            "Daily Attendance",
            "Monthly 6-Parameter Scoring",
            "Tournaments",
            "Improvement Plan Tracker",
            "Intelligence & Timeline",
            "Athletes",
        ],
        key="coach_nav",
    )

    athlete_options = {
        athlete.user.full_name: athlete
        for athlete in athletes
    }

    if nav_page in [
        "Monthly 6-Parameter Scoring",
        "Daily Attendance",
        "Improvement Plan Tracker",
        "Intelligence & Timeline",
    ]:
        if not athletes:
            st.info("No athletes assigned to you yet.")
            return
        selected_label = st.selectbox(
            "Select Athlete to Evaluate",
            list(athlete_options.keys()),
        )
        selected_athlete = athlete_options[selected_label]
    else:
        selected_athlete = athletes[0] if athletes else None

    scheduled_tournaments = list(
        session.scalars(
            select(Tournament).order_by(Tournament.tournament_date.desc())
        )
    )
    my_athlete_ids = {a.id for a in athletes}
    active_notices = [
        n
        for n in get_active_coach_notices(session)
        if n.coach_id == auth_user.user_id or n.athlete_id in my_athlete_ids
    ]
    missing_alerts = [
        a
        for a in detect_missing_data_alerts(session, review_month)
        if a["athlete_id"] in my_athlete_ids
    ]
    athlete_side_notes = list(
        session.scalars(
            select(AthleteContextNote)
            .where(AthleteContextNote.athlete_id.in_(my_athlete_ids))
            .order_by(AthleteContextNote.created_at.desc())
            .limit(10)
        )
    ) if my_athlete_ids else []
    pending_att_notifs = list(
        session.scalars(
            select(DailyAttendance)
            .where(
                DailyAttendance.athlete_id.in_(my_athlete_ids),
                DailyAttendance.is_confirmed.is_(False),
            )
            .order_by(DailyAttendance.log_date.desc())
        )
    ) if my_athlete_ids else []
    plan_updates = list(
        session.scalars(
            select(ImprovementPlanItem)
            .where(
                ImprovementPlanItem.athlete_id.in_(my_athlete_ids),
                ImprovementPlanItem.latest_checkin != "",
            )
            .order_by(ImprovementPlanItem.deadline.asc())
            .limit(10)
        )
    ) if my_athlete_ids else []
    open_complaints = list(
        session.scalars(
            select(Complaint)
            .where(
                Complaint.athlete_id.in_(my_athlete_ids),
                Complaint.status == "Open",
            )
            .order_by(Complaint.created_at.desc())
        )
    ) if my_athlete_ids else []
    notifs = []
    for comp in open_complaints:
        notifs.append((
            "warning",
            f"📣 **Complaint — {comp.athlete.user.full_name} ({comp.category}):** {comp.subject}",
        ))
    for att in pending_att_notifs:
        notifs.append((
            "info",
            f"⏳ **Pending Attendance:** {att.athlete.user.full_name} logged "
            f"{att.status.value} on {att.log_date.strftime('%d/%m/%Y')} — confirm in Daily Attendance.",
        ))
    for p_item in plan_updates:
        notifs.append((
            "info",
            f"🎯 **Improvement Update — {p_item.athlete.user.full_name}:** "
            f"{p_item.goal_title} ({p_item.status}): {p_item.latest_checkin}",
        ))
    for t in scheduled_tournaments:
        notifs.append((
            "info",
            f"🏆 **Committee Tournament:** {t.name} ({t.field}) on "
            f"{t.tournament_date.strftime('%d/%m/%Y')}",
        ))
    for notice in active_notices:
        sender = notice.issued_by.full_name if notice.issued_by else "Committee"
        notifs.append((
            "warning",
            f"📢 **{notice.athlete.user.full_name}** "
            f"({format_review_month(notice.review_month)}) — "
            f"{notice.message} "
            f"*(From {sender} • {format_local_datetime(notice.created_at)})*",
        ))
    for alert in missing_alerts:
        missing_items = " | ".join(alert["missing_items"])
        notifs.append((
            "warning",
            f"⚠️ **{alert['athlete_name']}** ({alert['sport']}): {missing_items}",
        ))
    st.session_state["pulse_notifications"] = notifs

    if nav_page == "Overview":
        if not athletes:
            st.info("No athletes assigned to you yet.")
            return

        if pending_att_notifs:
            st.info(
                f"⏳ **{len(pending_att_notifs)} athlete attendance entries** are waiting for your confirmation. "
                "Open **Daily Attendance → Pending Approvals** to mark/confirm them."
            )

        roster_rows = []
        month_scores = []
        att_chart_rows = []
        chart_rows = []
        scores_by_athlete: dict[str, list[MonthlyScore]] = {}
        flagged_count = 0

        for idx, athlete in enumerate(athletes, start=1):
            commitment_signal = estimate_live_commitment_signal(session, athlete.id)
            att_chart_rows.append(
                {
                    "athlete_name": athlete.user.full_name,
                    "attendance_pct": commitment_signal["attendance_rate_pct"],
                }
            )
            scores_desc = list(
                session.scalars(
                    select(MonthlyScore)
                    .where(MonthlyScore.athlete_id == athlete.id)
                    .order_by(MonthlyScore.review_month.desc())
                )
            )
            if scores_desc:
                scores_by_athlete[athlete.user.full_name] = scores_desc
            monthly_score = next(
                (score for score in scores_desc if score.review_month == review_month),
                None,
            )
            early_warning = evaluate_enhanced_early_warning(scores_desc)
            if monthly_score:
                month_scores.append(monthly_score.composite_score)
                if monthly_score.is_flagged:
                    flagged_count += 1
            chart_rows.append(
                {
                    "athlete_name": athlete.user.full_name,
                    "composite_score": monthly_score.composite_score if monthly_score else 0.0,
                    "is_flagged": monthly_score.is_flagged if monthly_score else False,
                }
            )
            roster_rows.append(
                {
                    "ID": idx,
                    "Athlete": athlete.user.full_name,
                    "Parent / Guardian": athlete.parent.full_name if athlete.parent else "Unassigned",
                    "30-Day Training Hours": commitment_signal["total_training_hours_30d"],
                    "Monthly Score": f"{monthly_score.composite_score:.1f}" if monthly_score else "MISSING",
                    "Status": _roster_status_label(monthly_score, early_warning["is_early_warning"]),
                }
            )

        coach_sport = athletes[0].sport

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Assigned Athletes", len(athletes))
        k2.metric("Sport", coach_sport)
        k3.metric("Total Tournaments Held", len(scheduled_tournaments))
        k4.metric("Flagged Below 65", flagged_count)

        ov_c1, ov_c2 = st.columns(2)
        with ov_c1:
            st.plotly_chart(build_cohort_comparison_chart(chart_rows), width="stretch", theme=None, config={"displayModeBar": False})
        with ov_c2:
            st.plotly_chart(build_attendance_comparison_chart(att_chart_rows), width="stretch", theme=None, config={"displayModeBar": False})

        if scores_by_athlete:
            st.plotly_chart(
                build_team_performance_trend_chart(scores_by_athlete),
                width="stretch",
                theme=None,
                config={"displayModeBar": False},
            )

        st.subheader(f"Athlete Roster ({format_review_month(review_month)})")
        st.dataframe(pd.DataFrame(roster_rows), width="stretch", hide_index=True)

    elif nav_page == "Athletes":
        if not athletes:
            st.info("No athletes assigned to you yet.")
            return

        selected_ath_label = st.selectbox(
            "Select Athlete",
            list(athlete_options.keys()),
            key="coach_ath_view_select",
        )
        ath = athlete_options[selected_ath_label]

        t_att, t_trends, t_tourn, t_plan, t_comp = st.tabs(
            ["📅 Attendance", "📈 Weekly & Monthly Trends", "🏆 Tournaments", "🎯 Improvement Plan", "📣 Complaints"]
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
                            key="ath_tab_att_status_filter",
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
                                key="ath_tab_att_day_picker",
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

        with t_comp:
            ath_complaints = list(
                session.scalars(
                    select(Complaint)
                    .where(Complaint.athlete_id == ath.id)
                    .order_by(Complaint.created_at.desc())
                )
            )
            if ath_complaints:
                cf1, cf2 = st.columns(2)
                with cf1:
                    c_cat = st.selectbox(
                        "Filter by Category",
                        ["All"] + sorted({c.category for c in ath_complaints}),
                        key="coach_ath_comp_cat",
                    )
                with cf2:
                    c_date = st.date_input(
                        "Filter by Date",
                        value=None,
                        format="DD/MM/YYYY",
                        key="coach_ath_comp_date",
                    )
                filtered_c = [
                    c for c in ath_complaints
                    if (c_cat == "All" or c.category == c_cat)
                    and (c_date is None or c.created_at.date() == c_date)
                ]
                for c in filtered_c:
                    with st.expander(
                        f"{c.subject} • {c.created_at.strftime('%d/%m/%Y')}",
                        expanded=False,
                    ):
                        st.write(c.description)
            else:
                st.info("No complaints from this athlete.")

    elif nav_page == "Monthly 6-Parameter Scoring":
        feedback_mode = st.selectbox(
            "Evaluation Type",
            ["Monthly 6-Parameter Scoring", "Weekly Coach Feedback"],
            key="coach_eval_mode",
        )

        if feedback_mode == "Monthly 6-Parameter Scoring":
            existing_score = session.scalar(
                select(MonthlyScore).where(
                    MonthlyScore.athlete_id == selected_athlete.id,
                    MonthlyScore.review_month == review_month,
                )
            )

            defaults = {
                key: int(getattr(existing_score, key)) if existing_score else 75
                for key in SCORING_WEIGHTS
            }

            with st.form("coach_monthly_score_form"):
                st.markdown(
                    "Score each parameter from **0 to 100**. "
                    "Composite score & `< 65` flag calculate automatically."
                )

                col1, col2 = st.columns(2)
                inputs = {}
                parameter_keys = list(SCORING_WEIGHTS.keys())

                for index, key in enumerate(parameter_keys):
                    label, weight = SCORING_WEIGHTS[key]
                    target_col = col1 if index < 3 else col2

                    with target_col:
                        inputs[key] = st.number_input(
                            f"{label} ({int(weight * 100)}%)",
                            min_value=0,
                            max_value=100,
                            value=defaults[key],
                            step=1,
                        )

                coach_summary = st.text_area(
                    "Coach Monthly Evaluation Summary",
                    value=existing_score.coach_summary if existing_score else "",
                    placeholder=(
                        "Summarize key progress, attendance consistency, "
                        "and action items..."
                    ),
                )

                preview = compute_composite_score(
                    **{key: float(value) for key, value in inputs.items()}
                )

                st.info(
                    f"**Live Preview:** Composite = "
                    f"**{preview.composite_score:.2f}** | "
                    f"Flagged (<65): "
                    f"**{'YES' if preview.is_flagged else 'NO'}** | "
                    f"Tier: **{preview.recommended_category.value}**"
                )

                if st.form_submit_button(
                    "Save Monthly Evaluation",
                    type="primary",
                ):
                    payload = MonthlyScoreInput(
                        athlete_id=selected_athlete.id,
                        coach_id=auth_user.user_id,
                        review_month=review_month,
                        coach_summary=coach_summary.strip(),
                        **{
                            key: float(value)
                            for key, value in inputs.items()
                        },
                    )

                    evaluation = compute_composite_score(
                        payload.sporting_performance,
                        payload.training_commitment,
                        payload.competition_participation,
                        payload.discipline_accountability,
                        payload.scholarship_eligibility,
                        payload.development_potential,
                    )

                    if existing_score:
                        for key in SCORING_WEIGHTS:
                            setattr(
                                existing_score,
                                key,
                                getattr(payload, key),
                            )

                        existing_score.coach_id = auth_user.user_id
                        existing_score.composite_score = evaluation.composite_score
                        existing_score.is_flagged = evaluation.is_flagged
                        existing_score.recommended_category = (
                            evaluation.recommended_category.value
                        )
                        existing_score.coach_summary = payload.coach_summary
                    else:
                        session.add(
                            MonthlyScore(
                                athlete_id=selected_athlete.id,
                                coach_id=auth_user.user_id,
                                review_month=payload.review_month,
                                sporting_performance=payload.sporting_performance,
                                training_commitment=payload.training_commitment,
                                competition_participation=(
                                    payload.competition_participation
                                ),
                                discipline_accountability=(
                                    payload.discipline_accountability
                                ),
                                scholarship_eligibility=(
                                    payload.scholarship_eligibility
                                ),
                                development_potential=(
                                    payload.development_potential
                                ),
                                composite_score=evaluation.composite_score,
                                is_flagged=evaluation.is_flagged,
                                recommended_category=(
                                    evaluation.recommended_category.value
                                ),
                                coach_summary=payload.coach_summary,
                            )
                        )

                    session.commit()

                    vector_service.index_document(
                        doc_id=(
                            f"monthly_coach_{selected_athlete.id}_"
                            f"{payload.review_month}"
                        ),
                        text=(
                            f"Coach monthly evaluation "
                            f"({payload.review_month}, "
                            f"score={evaluation.composite_score}): "
                            f"{payload.coach_summary}"
                        ),
                        metadata={
                            "athlete_id": selected_athlete.id,
                            "type": "coach_monthly",
                        },
                    )

                    st.success(
                        f"Saved monthly score "
                        f"({evaluation.composite_score:.2f}) for "
                        f"{selected_athlete.user.full_name}."
                    )
                    st.rerun()
        else:
            st.subheader(f"Weekly Coach Feedback — {selected_athlete.user.full_name}")
            default_monday = (
                date.today() - timedelta(days=date.today().weekday())
            )

            with st.form("coach_weekly_feedback_form"):
                week_range = st.date_input(
                    "Select Week (Present Week Only)",
                    value=(default_monday, default_monday + timedelta(days=6)),
                    min_value=default_monday,
                    max_value=default_monday + timedelta(days=6),
                    format="DD/MM/YYYY",
                )
                week_start = week_range[0] if isinstance(week_range, (tuple, list)) and week_range else default_monday

                coach_rating = st.number_input(
                    "Coach Weekly Performance Rating (1–10)",
                    min_value=1,
                    max_value=10,
                    value=7,
                    step=1,
                )

                training_hours = st.number_input(
                    "Observed Training Hours",
                    min_value=0.0,
                    max_value=60.0,
                    value=11.0,
                    step=0.5,
                )

                milestones = st.text_input("Technical / Tactical Focus")

                feedback_notes = st.text_area(
                    "Coach Weekly Feedback",
                    placeholder="Provide actionable weekly feedback...",
                )

                if st.form_submit_button(
                    "Submit Weekly Feedback",
                    type="primary",
                ):
                    try:
                        payload = WeeklyProgressInput(
                            athlete_id=selected_athlete.id,
                            author_id=auth_user.user_id,
                            author_role=UserRole.COACH,
                            week_start_date=week_start,
                            training_load_hours=float(training_hours),
                            self_rating=int(coach_rating),
                            milestones_achieved=milestones.strip(),
                            feedback_notes=feedback_notes.strip(),
                        )

                        existing_weekly = session.scalar(
                            select(WeeklyProgress).where(
                                WeeklyProgress.athlete_id == selected_athlete.id,
                                WeeklyProgress.week_start_date == (
                                    payload.week_start_date
                                ),
                                WeeklyProgress.author_role == UserRole.COACH,
                            )
                        )

                        if existing_weekly:
                            existing_weekly.training_load_hours = (
                                payload.training_load_hours
                            )
                            existing_weekly.self_rating = payload.self_rating
                            existing_weekly.milestones_achieved = (
                                payload.milestones_achieved
                            )
                            existing_weekly.feedback_notes = (
                                payload.feedback_notes
                            )
                        else:
                            session.add(
                                WeeklyProgress(**payload.model_dump())
                            )

                        session.commit()

                        vector_service.index_document(
                            doc_id=(
                                f"weekly_coach_{selected_athlete.id}_"
                                f"{payload.week_start_date}"
                            ),
                            text=(
                                f"Coach weekly feedback "
                                f"({payload.week_start_date}): "
                                f"{payload.milestones_achieved}. "
                                f"{payload.feedback_notes}"
                            ),
                            metadata={
                                "athlete_id": selected_athlete.id,
                                "type": "coach_weekly",
                            },
                        )

                        st.success("Coach weekly feedback saved!")
                        st.rerun()

                    except Exception as exc:
                        st.error(f"Validation error: {exc}")

    elif nav_page == "Daily Attendance":
        require_permission(auth_user, Permission.LOG_DAILY_ATTENDANCE)

        tab_log, tab_pending = st.tabs(
            ["📝 Log / Update Attendance", "⏳ Pending Approvals"]
        )

        with tab_pending:
            unconfirmed_attendance = list(
                session.scalars(
                    select(DailyAttendance)
                    .where(
                        DailyAttendance.athlete_id == selected_athlete.id,
                        DailyAttendance.is_confirmed.is_(False),
                    )
                    .order_by(DailyAttendance.log_date.desc())
                )
            )

            if unconfirmed_attendance:
                st.subheader("⏳ Pending Athlete Attendance Approvals")
                for att in unconfirmed_attendance:
                    att_col, btn_col = st.columns([4.5, 1.5])
                    with att_col:
                        st.info(
                            f"**{att.log_date.strftime('%d/%m/%Y')}** — "
                            f"{att.status.value} ({att.session_minutes} min) | "
                            f"{att.notes or 'No notes'}"
                        )
                    with btn_col:
                        if st.button(
                            "✅ Confirm",
                            key=f"confirm_att_{att.id}",
                            width="stretch",
                        ):
                            att.is_confirmed = True
                            session.commit()
                            st.success("Attendance confirmed.")
                            st.rerun()
            else:
                st.info("No pending athlete attendance approvals.")

        with tab_log:
            st.subheader(
                f"Log / Update Daily Attendance — "
                f"{selected_athlete.user.full_name}"
            )

            with st.form("coach_daily_attendance_form"):
                date_col, status_col, duration_col = st.columns(3)

                with date_col:
                    log_date = st.date_input(
                        "Date",
                        value=date.today(),
                        max_value=date.today(),
                        format="DD/MM/YYYY",
                    )

                with status_col:
                    status = st.selectbox(
                        "Status",
                        [item.value for item in AttendanceStatus],
                    )

                with duration_col:
                    session_minutes = st.number_input(
                        "Session Minutes",
                        min_value=0,
                        max_value=600,
                        value=90,
                        step=15,
                    )

                notes = st.text_area(
                    "Session Notes / Reason (if Late, Excused, or Absent)",
                    placeholder=(
                        "Drills completed, conditioning notes, "
                        "or reason for absence/excusal..."
                    ),
                )

                if st.form_submit_button(
                    "Save Athlete Attendance",
                    type="primary",
                ):
                    payload = DailyAttendanceInput(
                        athlete_id=selected_athlete.id,
                        log_date=log_date,
                        status=AttendanceStatus(status),
                        session_minutes=int(session_minutes),
                        rpe_effort=7,
                        notes=notes.strip(),
                    )

                    existing_attendance = session.scalar(
                        select(DailyAttendance).where(
                            DailyAttendance.athlete_id == selected_athlete.id,
                            DailyAttendance.log_date == payload.log_date,
                        )
                    )

                    if existing_attendance:
                        existing_attendance.status = payload.status
                        existing_attendance.session_minutes = (
                            payload.session_minutes
                        )
                        existing_attendance.rpe_effort = payload.rpe_effort
                        existing_attendance.notes = payload.notes
                        existing_attendance.is_confirmed = True
                    else:
                        session.add(
                            DailyAttendance(**payload.model_dump(), is_confirmed=True)
                        )

                    matching_issues = list(
                        session.scalars(
                            select(AttendanceIssue).where(
                                AttendanceIssue.athlete_id == selected_athlete.id,
                                AttendanceIssue.log_date == payload.log_date,
                                AttendanceIssue.is_resolved.is_(False),
                            )
                        )
                    )

                    for issue in matching_issues:
                        issue.is_resolved = True

                    session.commit()

                    resolved_message = (
                        f" ({len(matching_issues)} issue resolved!)"
                        if matching_issues
                        else ""
                    )

                    st.success(
                        f"Attendance saved for "
                        f"{selected_athlete.user.full_name} on "
                        f"{payload.log_date.strftime('%d/%m/%Y')}"
                        f"{resolved_message}."
                    )
                    st.rerun()

    elif nav_page == "Tournaments":
        st.subheader("🏆 Committee Scheduled Tournaments")

        selected_tourn = None
        my_entries = []

        if scheduled_tournaments:
            tourn_options = {
                f"{t.name} — {t.field} ({t.tournament_date.strftime('%d/%m/%Y')})": t
                for t in scheduled_tournaments
            }
            selected_tourn_label = st.selectbox(
                "Select Committee Tournament",
                list(tourn_options.keys()),
            )
            selected_tourn = tourn_options[selected_tourn_label]

            entries = list(
                session.scalars(
                    select(TournamentEntry).where(
                        TournamentEntry.tournament_id == selected_tourn.id
                    )
                )
            )
            coach_entries = [
                e for e in entries if e.athlete.coach_id == auth_user.user_id
            ]
            my_entries = [
                e for e in coach_entries if not e.withdrawn
            ]

            if coach_entries:
                part_rows = []
                for e in coach_entries:
                    pos_text, score_text = split_grade_position_score(e.grade, e.withdrawn)
                    part_rows.append(
                        {
                            "Athlete": e.athlete.user.full_name,
                            "Status": "Withdrawn" if e.withdrawn else "Joined",
                            "Position": pos_text,
                            "Score": score_text,
                            "Remarks": e.withdraw_reason if e.withdrawn and e.withdraw_reason else (e.remarks or "—"),
                        }
                    )
                render_wrapped_table(
                    part_rows,
                    columns=[
                        ("Athlete", "Athlete"),
                        ("Status", "Status"),
                        ("Position", "Position"),
                        ("Score", "Score"),
                        ("Remarks", "Remarks"),
                    ],
                )
        else:
            st.info("No tournaments scheduled by the committee yet.")

        ungraded_entries = [e for e in my_entries if not e.grade]
        if selected_tourn and ungraded_entries:
            my_athlete_options = {
                e.athlete.user.full_name: e.athlete
                for e in ungraded_entries
            }
            selected_tourn_athlete_label = st.selectbox(
                "Select Athlete to Score",
                list(my_athlete_options.keys()),
                key="tourn_athlete_select",
            )
            selected_athlete = my_athlete_options[selected_tourn_athlete_label]

            st.subheader(
                f"Tournament & Game Scoring — "
                f"{selected_athlete.user.full_name}"
            )

            with st.form("coach_tournament_form"):
                tournament_col, details_col = st.columns(2)

                with tournament_col:
                    tournament_name = st.text_input(
                        "Tournament / Competition Name",
                        value=selected_tourn.name,
                        disabled=True,
                    )
                    event_name = st.text_input(
                        "Game / Heat / Opponent",
                        placeholder="e.g., 400m Final or vs. Central High",
                    )

                with details_col:
                    game_date = st.date_input(
                        "Game Date",
                        value=selected_tourn.tournament_date,
                        format="DD/MM/YYYY",
                        disabled=True,
                    )
                    outcome = st.selectbox(
                        "Game Outcome",
                        [
                            "Win",
                            "Loss",
                            "Draw",
                            "1st Place",
                            "2nd Place",
                            "3rd Place",
                            "Participated",
                        ],
                    )

                game_score = st.number_input(
                    "Coach Game Performance Score (0–100)",
                    min_value=0,
                    max_value=100,
                    value=80,
                    step=1,
                )

                coach_feedback = st.text_area(
                    "Coach Game Feedback",
                    placeholder=(
                        "Evaluate tactical execution, composure under pressure, "
                        "and key takeaways..."
                    ),
                )

                if st.form_submit_button(
                    "Save Tournament Score & Feedback",
                    type="primary",
                ):
                    try:
                        payload = TournamentResultInput(
                            athlete_id=selected_athlete.id,
                            coach_id=auth_user.user_id,
                            tournament_name=selected_tourn.name,
                            game_date=selected_tourn.tournament_date,
                            opponent_or_event=event_name.strip(),
                            result_outcome=outcome,
                            game_score=float(game_score),
                            coach_feedback=coach_feedback.strip(),
                        )

                        session.add(
                            TournamentResult(**payload.model_dump())
                        )
                        matching_entry = session.scalar(
                            select(TournamentEntry).where(
                                TournamentEntry.tournament_id == selected_tourn.id,
                                TournamentEntry.athlete_id == selected_athlete.id,
                            )
                        )
                        if matching_entry:
                            matching_entry.grade = f"{outcome} ({payload.game_score:.0f}/100)"
                            matching_entry.remarks = payload.coach_feedback
                            matching_entry.coach_id = auth_user.user_id
                        session.commit()

                        vector_service.index_document(
                            doc_id=(
                                f"tournament_{selected_athlete.id}_"
                                f"{payload.game_date}_"
                                f"{payload.tournament_name[:20]}"
                            ),
                            text=(
                                f"Tournament ({payload.tournament_name}, "
                                f"{payload.game_date.strftime('%d/%m/%Y')}, "
                                f"score={payload.game_score}): "
                                f"{payload.coach_feedback}"
                            ),
                            metadata={
                                "athlete_id": selected_athlete.id,
                                "type": "tournament",
                            },
                        )

                        st.success(
                            f"Saved tournament score "
                            f"({payload.game_score:.1f}/100) for "
                            f"{selected_athlete.user.full_name}."
                        )
                        st.rerun()

                    except Exception as exc:
                        st.error(f"Validation error: {exc}")
        elif selected_tourn and my_entries:
            st.success("All participating athletes in this tournament have been graded.")
        elif selected_tourn:
            st.info("None of your athletes have joined this tournament yet.")

    elif nav_page == "Improvement Plan Tracker":
        st.subheader(
            f"Improvement Plan Goals — {selected_athlete.user.full_name}"
        )

        area_options = [
            label
            for label, _ in SCORING_WEIGHTS.values()
        ] + ["Other (Custom)"]

        selected_area = st.selectbox(
            "Target Parameter",
            area_options,
            key="coach_plan_area_choice",
        )

        custom_area = ""

        if selected_area == "Other (Custom)":
            custom_area = st.text_input(
                "Custom Target Area",
                placeholder=(
                    "e.g., Nutrition & Sleep Recovery, "
                    "Mental Conditioning..."
                ),
                key="coach_plan_custom_area",
            )

        with st.form("coach_add_plan_form"):
            goal_title = st.text_input(
                "Goal Title",
                placeholder="e.g., Complete 90% morning conditioning sessions",
            )

            deadline = st.date_input(
                "Target Deadline",
                value=date.today() + timedelta(days=30),
                format="DD/MM/YYYY",
            )

            initial_checkin = st.text_input("Initial Check-in Note")

            if st.form_submit_button(
                "Add Improvement Goal",
                type="primary",
            ):
                try:
                    resolved_area = (
                        custom_area.strip()
                        if selected_area == "Other (Custom)"
                        else selected_area
                    )

                    if not resolved_area:
                        st.error("Please enter a Custom Target Area.")
                    else:
                        payload = ImprovementPlanInput(
                            athlete_id=selected_athlete.id,
                            goal_title=goal_title.strip(),
                            target_area=resolved_area,
                            deadline=deadline,
                            status="In Progress",
                            latest_checkin=initial_checkin.strip(),
                        )

                        session.add(
                            ImprovementPlanItem(**payload.model_dump())
                        )
                        session.commit()

                        st.success("Goal added to improvement plan!")
                        st.rerun()

                except Exception as exc:
                    st.error(f"Validation error: {exc}")

        existing_plans = list(
            session.scalars(
                select(ImprovementPlanItem)
                .where(
                    ImprovementPlanItem.athlete_id == selected_athlete.id
                )
                .order_by(ImprovementPlanItem.deadline.asc())
            )
        )

        if existing_plans:
            plan_records = [
                {
                    "goal": plan.goal_title,
                    "area": plan.target_area,
                    "deadline": f"Due {plan.deadline.strftime('%d/%m/%Y')}",
                    "status": plan.status,
                    "checkin": plan.latest_checkin or "No check-in yet.",
                }
                for plan in existing_plans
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

    elif nav_page == "Intelligence & Timeline":
        st.subheader(
            f"Performance Intelligence — "
            f"{selected_athlete.user.full_name}"
        )

        intelligence = compute_performance_intelligence(
            session,
            selected_athlete.id,
        )

        if intelligence["has_data"]:
            trend_col, weakness_col = st.columns([1, 1.5])

            previous_month_label = (
                format_review_month(intelligence["previous_month"])
                if intelligence["previous_month"]
                else ""
            )

            trend_col.metric(
                "Development Trend",
                intelligence["trend_label"],
                delta=(
                    f"{intelligence['composite_delta']:+.1f} "
                    f"pts vs {previous_month_label}"
                    if previous_month_label
                    else "Baseline"
                ),
            )

            weakness_text = ", ".join(
                f"{weakness['label']} ({weakness['score']:.0f})"
                for weakness in intelligence["weaknesses"]
            ) or "None (<75)"

            weakness_col.metric(
                "Identified Weaknesses",
                weakness_text,
            )

        with st.expander("💡 Smart Recommendations", expanded=False):
            recommendations = generate_smart_recommendations(
                session,
                selected_athlete.id,
            )

            for recommendation in recommendations:
                st.markdown(
                    f"<div style='font-size:0.84rem; "
                    f"color:#51607A; margin-bottom:0.4rem;'>"
                    f"• <strong>[{recommendation['priority']}] "
                    f"{recommendation['area']}:</strong> "
                    f"{recommendation['recommendation']}"
                    f"</div>",
                    unsafe_allow_html=True,
                )

        st.subheader("📜 Athlete Development Timeline")

        timeline = build_athlete_development_timeline(
            session,
            selected_athlete.id,
            auth_user.role,
        )

        if timeline:
            tf1, tf2, tf3 = st.columns(3)
            with tf1:
                type_opts = ["All"] + sorted({row["type"] for row in timeline})
                chosen_type = st.selectbox("Filter by Type", type_opts, key="coach_tl_type")
            with tf2:
                date_opts = ["All"] + sorted({row["date"] for row in timeline}, reverse=True)
                chosen_date = st.selectbox("Filter by Date", date_opts, key="coach_tl_date")
            with tf3:
                source_opts = ["All", "Coach", "Athlete", "Committee"]
                chosen_source = st.selectbox("Filter by Role", source_opts, key="coach_tl_role")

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
