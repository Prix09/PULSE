
from datetime import date, timedelta

import pandas as pd
import streamlit as st
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import Permission, require_permission
from app.config import format_local_datetime, format_review_month
from app.models import (
    AthleteContextNote,
    AthleteProfile,
    AttendanceIssue,
    AttendanceStatus,
    DailyAttendance,
    ImprovementPlanItem,
    MonthlyScore,
    Tournament,
    TournamentEntry,
    TournamentResult,
    UserRole,
    WeeklyProgress,
)
from app.schemas import (
    AuthenticatedUser,
    CreateUserInput,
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
from app.services.user_service import create_platform_user, list_users_by_role
from app.services.vector_service import vector_service
from app.ui.styles import (
    render_hero,
    render_month_selector_sidebar,
    render_tournament_table,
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
        f"Signed in as {auth_user.full_name} • "
        "Submit weekly feedback, monthly scores & manage plans",
    )

    athletes = list(
        session.scalars(
            select(AthleteProfile)
            .where(AthleteProfile.coach_id == auth_user.user_id)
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
            "Monthly 6-Parameter Scoring",
            "Daily Attendance",
            "Tournaments",
            "Notifications",
            "Improvement Plan Tracker",
            "Intelligence & Timeline",
            "Add Athlete",
        ],
        key="coach_nav",
    )

    athlete_options = {
        f"{athlete.user.full_name} ({athlete.sport})": athlete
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

    if nav_page == "Monthly 6-Parameter Scoring":
        roster_rows = []

        for idx, athlete in enumerate(athletes, start=1):
            commitment_signal = estimate_live_commitment_signal(
                session,
                athlete.id,
            )

            scores_desc = list(
                session.scalars(
                    select(MonthlyScore)
                    .where(MonthlyScore.athlete_id == athlete.id)
                    .order_by(MonthlyScore.review_month.desc())
                )
            )

            monthly_score = next(
                (
                    score
                    for score in scores_desc
                    if score.review_month == review_month
                ),
                None,
            )

            early_warning = evaluate_enhanced_early_warning(scores_desc)

            roster_rows.append(
                {
                    "ID": idx,
                    "Athlete": athlete.user.full_name,
                    "Sport": athlete.sport,
                    "30d Attendance": (
                        f"{commitment_signal['attendance_rate_pct']:.1f}%"
                    ),
                    "30d Hours": commitment_signal["total_training_hours_30d"],
                    "Monthly Score": (
                        f"{monthly_score.composite_score:.1f}"
                        if monthly_score
                        else "MISSING"
                    ),
                    "Status": _roster_status_label(
                        monthly_score,
                        early_warning["is_early_warning"],
                    ),
                }
            )

        st.subheader(f"Athlete Roster ({format_review_month(review_month)})")
        st.dataframe(
            pd.DataFrame(roster_rows),
            use_container_width=True,
            hide_index=True,
        )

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
                        inputs[key] = st.slider(
                            f"{label} ({int(weight * 100)}%)",
                            min_value=0,
                            max_value=100,
                            value=defaults[key],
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
                week_start = st.date_input(
                    "Week Starting",
                    value=default_monday,
                    format="DD/MM/YYYY",
                )

                coach_rating = st.slider(
                    "Coach Weekly Performance Rating (1–10)",
                    min_value=1,
                    max_value=10,
                    value=7,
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

        context_notes = list(
            session.scalars(
                select(AthleteContextNote)
                .where(
                    AthleteContextNote.athlete_id == selected_athlete.id
                )
                .order_by(AthleteContextNote.created_at.desc())
            )
        )

        if context_notes:
            latest_context = context_notes[0]
            st.info(
                f"🗣️ **Athlete's Side "
                f"({latest_context.category} — "
                f"{format_review_month(latest_context.review_month)}):** "
                f"{latest_context.note}"
            )

        athlete_att_history = list(
            session.scalars(
                select(DailyAttendance)
                .where(DailyAttendance.athlete_id == selected_athlete.id)
                .order_by(DailyAttendance.log_date.desc())
            )
        )

        with st.expander("📖 Attendance History & Day Summary", expanded=True):
            if athlete_att_history:
                present_days = sum(1 for a in athlete_att_history if a.status == AttendanceStatus.PRESENT)
                late_days = sum(1 for a in athlete_att_history if a.status == AttendanceStatus.LATE)
                excused_days = sum(1 for a in athlete_att_history if a.status == AttendanceStatus.EXCUSED)
                absent_days = sum(1 for a in athlete_att_history if a.status == AttendanceStatus.ABSENT)

                d1, d2, d3, d4 = st.columns(4)
                d1.metric("Present Days", present_days)
                d2.metric("Late Days", late_days)
                d3.metric("Excused Days", excused_days)
                d4.metric("Absent Days", absent_days)

                f_col1, f_col2 = st.columns([1, 2])
                with f_col1:
                    status_filter = st.selectbox(
                        "Filter by Status",
                        ["All", "Absent", "Excused", "Late", "Present"],
                        key="coach_att_status_filter",
                    )
                filtered_att = [
                    a for a in athlete_att_history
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
                            key="coach_att_day_picker",
                        )
                    chosen_rec = day_options[chosen_day_label]
                    confirm_label = "Confirmed by Coach" if chosen_rec.is_confirmed else "Pending Coach Approval"
                    st.markdown(
                        f"""
                        <div class="pulse-card" style="padding: 0.9rem 1.15rem;">
                            <strong>{selected_athlete.user.full_name}</strong> • <strong>{chosen_rec.log_date.strftime('%d/%m/%Y')}</strong> •
                            Status: <strong>{chosen_rec.status.value}</strong> ({confirm_label}) •
                            Duration: <strong>{chosen_rec.session_minutes} min</strong><br/>
                            <span style="font-size:0.93rem;"><strong>Reason / Session Notes:</strong> {chosen_rec.notes or 'No notes recorded.'}</span>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                else:
                    st.info(f"No '{status_filter}' entries found.")
            else:
                st.info("No attendance logs recorded yet.")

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
                        use_container_width=True,
                    ):
                        att.is_confirmed = True
                        session.commit()
                        st.success("Attendance confirmed.")
                        st.rerun()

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
                part_df = pd.DataFrame(
                    [
                        {
                            "Athlete": e.athlete.user.full_name,
                            "Field": e.selected_field or selected_tourn.field,
                            "Status": "Withdrawn" if e.withdrawn else "Joined",
                            "Grade": e.grade or "Pending",
                            "Remarks": e.withdraw_reason if e.withdrawn and e.withdraw_reason else (e.remarks or "—"),
                        }
                        for e in coach_entries
                    ]
                )
                st.dataframe(part_df, use_container_width=True, hide_index=True)
        else:
            st.info("No tournaments scheduled by the committee yet.")

        if selected_tourn and my_entries:
            my_athlete_options = {
                f"{e.athlete.user.full_name} ({e.athlete.sport})": e.athlete
                for e in my_entries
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

                game_score = st.slider(
                    "Coach Game Performance Score (0–100)",
                    min_value=0,
                    max_value=100,
                    value=80,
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
        elif selected_tourn:
            st.info("None of your athletes have joined this tournament yet.")

    elif nav_page == "Notifications":
        st.subheader("🔔 Notifications")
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

        for t in scheduled_tournaments:
            st.info(
                f"🏆 **Committee Tournament:** {t.name} ({t.field}) on "
                f"{t.tournament_date.strftime('%d/%m/%Y')} — Open Tournaments in the sidebar to view participants and grade."
            )

        if active_notices:
            with st.expander(
                f"📢 Committee Notices — Action Required ({len(active_notices)})",
                expanded=True,
            ):
                for notice in active_notices:
                    sender = (
                        notice.issued_by.full_name
                        if notice.issued_by
                        else "Committee"
                    )

                    st.warning(
                        f"**{notice.athlete.user.full_name}** "
                        f"({format_review_month(notice.review_month)}) — "
                        f"{notice.message} "
                        f"*(From {sender} • "
                        f"{format_local_datetime(notice.created_at)})*"
                    )

        if missing_alerts:
            with st.expander(
                f"⚠️ Missing Data Alerts "
                f"({len(missing_alerts)} athletes need updates)",
                expanded=True,
            ):
                for alert in missing_alerts:
                    missing_items = " | ".join(alert["missing_items"])
                    st.warning(
                        f"**{alert['athlete_name']}** "
                        f"({alert['sport']}): {missing_items}"
                    )

        if not scheduled_tournaments and not active_notices and not missing_alerts:
            st.info("No active notifications.")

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
            render_wrapped_table(
                timeline,
                columns=[
                    ("date", "Date"),
                    ("type", "Type"),
                    ("title", "Event"),
                    ("details", "Details"),
                ],
            )

    elif nav_page == "Add Athlete":
        require_permission(auth_user, Permission.CREATE_ATHLETE)

        st.subheader("Register New Athlete")
        st.caption(
            "New athletes receive login credentials immediately and appear "
            "across Coach, Committee, and Parent portals."
        )

        parents = list_users_by_role(session, UserRole.PARENT)

        with st.form("coach_create_athlete_form"):
            name_col, profile_col = st.columns(2)

            with name_col:
                athlete_name = st.text_input(
                    "Athlete Full Name",
                    placeholder="e.g., Alex Morgan",
                )
                athlete_email = st.text_input(
                    "Login Email",
                    placeholder="alex@pulse.org",
                )
                athlete_password = st.text_input(
                    "Initial Password (min 6 chars)",
                    type="password",
                    placeholder="Set login password",
                )

            with profile_col:
                athlete_sport = st.text_input(
                    "Sport",
                    value="Track & Field",
                )
                athlete_age = st.text_input(
                    "Age Group",
                    value="U18",
                )
                athlete_tier = st.selectbox(
                    "Scholarship Tier",
                    ["Full Scholarship", "Partial Scholarship"],
                )

            parent_map = {"Unassigned": None}

            for parent in parents:
                parent_map[parent.full_name] = parent.id

            selected_parent = st.selectbox(
                "Link Parent / Guardian (Optional)",
                list(parent_map.keys()),
            )

            if st.form_submit_button(
                "Add Athlete & Generate Credentials",
                type="primary",
            ):
                try:
                    payload = CreateUserInput(
                        full_name=athlete_name,
                        email=athlete_email,
                        password=athlete_password,
                        role=UserRole.ATHLETE,
                        sport=athlete_sport,
                        age_group=athlete_age,
                        scholarship_tier=athlete_tier,
                        coach_id=auth_user.user_id,
                        parent_id=parent_map[selected_parent],
                    )

                    created = create_platform_user(session, payload)
                    session.commit()

                    st.session_state["coach_created_athlete"] = {
                        "name": created.full_name,
                        "email": created.email,
                        "password": athlete_password,
                    }
                    st.rerun()

                except Exception as exc:
                    st.error(f"Could not add athlete: {exc}")

        if "coach_created_athlete" in st.session_state:
            credentials = st.session_state.pop("coach_created_athlete")

            st.success(
                f"Athlete **{credentials['name']}** added! "
                f"Share their login credentials: "
                f"Email: `{credentials['email']}` | "
                f"Password: `{credentials['password']}`"
            )
