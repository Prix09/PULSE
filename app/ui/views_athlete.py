"""Athlete dashboard: real-time breakdown, evidence, calendar, context & plan."""

from datetime import date, timedelta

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
    ScholarshipDecision,
    Tournament,
    TournamentEntry,
    TournamentResult,
    UserRole,
    WeeklyProgress,
)
from app.schemas import (
    AthleteContextNoteInput,
    AuthenticatedUser,
    WeeklyProgressInput,
)
from app.scoring import (
    SCORING_WEIGHTS,
    estimate_live_commitment_signal,
    get_parameter_evidence,
)
from app.services.ai_service import generate_athlete_insight
from app.services.intelligence_service import (
    build_athlete_development_timeline,
    evaluate_enhanced_early_warning,
    get_active_coach_notices,
)
from app.services.vector_service import vector_service
from app.ui.charts import (
    build_attendance_calendar,
    build_monthly_trend_chart,
    build_points_earned_vs_possible_bars,
    build_tier_milestone_gauge,
)
from app.ui.styles import (
    render_decision_table,
    render_hero,
    render_status_badge,
    render_tournament_table,
    render_wrapped_table,
)


def render_athlete_view(session: Session, auth_user: AuthenticatedUser) -> None:
    require_permission(auth_user, Permission.VIEW_OWN_SCORE)

    profile = session.scalar(select(AthleteProfile).where(AthleteProfile.user_id == auth_user.user_id))
    if not profile:
        st.warning("No athlete profile is linked to this account yet.")
        return

    render_hero(
        f"Welcome, {auth_user.full_name}",
        f"{profile.sport} • {profile.age_group} • {profile.scholarship_tier}",
    )

    signals = estimate_live_commitment_signal(session, profile.id)
    scores = list(
        session.scalars(
            select(MonthlyScore)
            .where(MonthlyScore.athlete_id == profile.id)
            .order_by(MonthlyScore.review_month.desc())
        )
    )
    latest_score = scores[0] if scores else None
    early_warn = evaluate_enhanced_early_warning(scores)
    current_month = date.today().strftime("%Y-%m")

    nav_page = st.sidebar.radio(
        "Navigation",
        [
            "Score & Evidence",
            "Attendance Calendar",
            "Tournaments",
            "Notifications",
            "Weekly Progress",
            "Timeline & Plan",
            "AI Mentor",
        ],
        key="athlete_nav",
    )

    active_notices = get_active_coach_notices(session, athlete_id=profile.id)

    scheduled_tournaments = list(
        session.scalars(
            select(Tournament).order_by(Tournament.tournament_date.desc())
        )
    )
    joined_ids = set(
        session.scalars(
            select(TournamentEntry.tournament_id).where(
                TournamentEntry.athlete_id == profile.id
            )
        )
    )

    if nav_page == "Score & Evidence":
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            val = f"{latest_score.composite_score:.1f} / 100" if latest_score else "Pending"
            st.metric("Current Composite Score", val)
        with c2:
            st.metric("30-Day Attendance Rate", f"{signals['attendance_rate_pct']:.1f}%")
        with c3:
            st.metric("30-Day Training Hours", f"{signals['total_training_hours_30d']:.1f} hrs")
        with c4:
            if latest_score or early_warn["is_early_warning"]:
                render_status_badge(latest_score, early_warn["is_early_warning"])
            else:
                st.metric("Status", "Awaiting Score")
        if latest_score:
            col_left, col_right = st.columns(2)
            with col_left:
                st.plotly_chart(build_points_earned_vs_possible_bars(latest_score), use_container_width=True, theme=None, config={"displayModeBar": False})
            with col_right:
                st.plotly_chart(build_tier_milestone_gauge(latest_score), use_container_width=True, theme=None, config={"displayModeBar": False})

            st.plotly_chart(build_monthly_trend_chart(scores), use_container_width=True, theme=None)

            st.subheader("🔍 Evidence Behind Each Score")
            param_map = {f"{label} ({int(w*100)}%)": key for key, (label, w) in SCORING_WEIGHTS.items()}
            chosen_param_label = st.selectbox("Tap a parameter to inspect its supporting evidence", list(param_map.keys()))
            ev = get_parameter_evidence(
                session, profile.id, param_map[chosen_param_label], latest_score.review_month
            )
            e1, e2, e3 = st.columns(3)
            e1.metric("Parameter Score", f"{ev['raw_score']:.0f} / 100")
            e2.metric("Weighted Points", f"{ev['weighted_points']:.1f} / {ev['weight_pct']}")
            e3.metric("30d Attendance", f"{ev['attendance_rate_pct']:.1f}%")
            st.info(f"**Coach Summary:** {ev['coach_summary']}")
            if ev["weekly_evidence"]:
                render_wrapped_table(
                    ev["weekly_evidence"],
                    columns=[("week", "Week"), ("by", "By"), ("milestones", "Milestones"), ("notes", "Notes")],
                )
        else:
            st.info("Your coach has not submitted a monthly evaluation yet.")

        decisions = list(
            session.scalars(
                select(ScholarshipDecision)
                .where(ScholarshipDecision.athlete_id == profile.id)
                .order_by(ScholarshipDecision.review_month.desc())
            )
        )
        if decisions:
            st.subheader("Official Committee Decision Record")
            render_decision_table(decisions)

    elif nav_page == "Attendance Calendar":
        recent_att_28 = list(
            session.scalars(
                select(DailyAttendance)
                .where(DailyAttendance.athlete_id == profile.id)
                .order_by(DailyAttendance.log_date.desc())
                .limit(35)
            )
        )
        st.plotly_chart(build_attendance_calendar(recent_att_28, days=28), use_container_width=True, theme=None)

        st.subheader("📝 Log My Daily Attendance")
        with st.form("athlete_self_attendance_form"):
            a_col1, a_col2, a_col3 = st.columns(3)
            with a_col1:
                self_att_date = st.date_input("Date", value=date.today(), max_value=date.today(), format="DD/MM/YYYY")
            with a_col2:
                self_att_status = st.selectbox("Status", [s.value for s in AttendanceStatus])
            with a_col3:
                self_att_mins = st.number_input("Session Minutes", min_value=0, max_value=600, value=90, step=15)
            self_att_notes = st.text_input("Notes (Optional)", placeholder="Session summary or reason...")
            if st.form_submit_button("Submit Attendance (Pending Coach Approval)", type="primary"):
                existing_att = session.scalar(
                    select(DailyAttendance).where(
                        DailyAttendance.athlete_id == profile.id,
                        DailyAttendance.log_date == self_att_date,
                    )
                )
                if existing_att and existing_att.is_confirmed:
                    st.error("Attendance for this date is already confirmed by your coach.")
                elif existing_att:
                    existing_att.status = AttendanceStatus(self_att_status)
                    existing_att.session_minutes = int(self_att_mins)
                    existing_att.notes = self_att_notes.strip()
                    existing_att.is_confirmed = False
                    session.commit()
                    st.success("Attendance updated and sent for coach approval.")
                    st.rerun()
                else:
                    session.add(
                        DailyAttendance(
                            athlete_id=profile.id,
                            log_date=self_att_date,
                            status=AttendanceStatus(self_att_status),
                            session_minutes=int(self_att_mins),
                            rpe_effort=7,
                            notes=self_att_notes.strip(),
                            is_confirmed=False,
                        )
                    )
                    session.commit()
                    st.success("Attendance submitted and awaiting coach confirmation.")
                    st.rerun()

        st.subheader("🚩 Raise an Attendance Issue")
        st.caption("You can raise an issue only if you missed logging attendance or if your coach has not confirmed it yet.")
        with st.form("raise_attendance_issue_form"):
            i_col1, i_col2 = st.columns(2)
            with i_col1:
                issue_date = st.date_input("Attendance Date", value=date.today(), max_value=date.today(), format="DD/MM/YYYY")
            with i_col2:
                requested_status = st.selectbox("Requested Correct Status", [s.value for s in AttendanceStatus])
            issue_reason = st.text_area(
                "Reason for Correction (Required)",
                placeholder="Explain why this date was missed or needs confirmation...",
            )
            if st.form_submit_button("Submit Attendance Issue", type="primary"):
                if len(issue_reason.strip()) < 5:
                    st.error("Please enter a clear reason (at least 5 characters).")
                else:
                    existing_rec = session.scalar(
                        select(DailyAttendance).where(
                            DailyAttendance.athlete_id == profile.id,
                            DailyAttendance.log_date == issue_date,
                        )
                    )
                    if existing_rec and existing_rec.is_confirmed:
                        st.error("Attendance for this date is already confirmed by your coach.")
                    else:
                        cur_status = existing_rec.status.value if existing_rec else "Not Logged"
                        session.add(
                            AttendanceIssue(
                                athlete_id=profile.id,
                                log_date=issue_date,
                                current_status=cur_status,
                                requested_status=requested_status,
                                reason=issue_reason.strip(),
                                is_resolved=False,
                            )
                        )
                        session.commit()
                        st.success(f"Attendance issue raised for {issue_date.strftime('%d/%m/%Y')}.")
                        st.rerun()

        st.divider()
        st.subheader("🗣️ Athlete's Side — Attendance & Personal Context")
        st.caption("Share brief context on injury, exams, or family matters explaining any attendance or schedule impact.")
        with st.form("athlete_context_form"):
            cat = st.selectbox("Context Category", ["Injury", "Exams", "Family Matters", "Other"])
            note_txt = st.text_area("Your Note for Coach & Committee", placeholder="Explain briefly what happened and how you're managing it...")
            if st.form_submit_button("Submit Context Note", type="primary"):
                try:
                    payload = AthleteContextNoteInput(
                        athlete_id=profile.id,
                        review_month=current_month,
                        category=cat,
                        note=note_txt.strip(),
                    )
                    session.add(AthleteContextNote(**payload.model_dump()))
                    session.commit()
                    st.success("Context note added for your coach and committee.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Validation error: {exc}")

        notes_list = list(
            session.scalars(
                select(AthleteContextNote)
                .where(AthleteContextNote.athlete_id == profile.id)
                .order_by(AthleteContextNote.created_at.desc())
            )
        )
        if notes_list:
            note_records = [
                {
                    "month": format_review_month(n.review_month),
                    "category": n.category,
                    "note": n.note,
                }
                for n in notes_list
            ]
            render_wrapped_table(
                note_records,
                columns=[("month", "Month"), ("category", "Category"), ("note", "Note")],
            )

    elif nav_page == "Tournaments":
        st.subheader("🏆 Scheduled Tournaments")
        if scheduled_tournaments:
            for t in scheduled_tournaments:
                entry = session.scalar(
                    select(TournamentEntry).where(
                        TournamentEntry.tournament_id == t.id,
                        TournamentEntry.athlete_id == profile.id,
                    )
                )
                fields_list = [f.strip() for f in t.field.split(",") if f.strip()]
                t_col1, t_col2 = st.columns([4, 1.5])
                with t_col1:
                    st.write(
                        f"**{t.name}** — {t.field} "
                        f"({t.tournament_date.strftime('%d/%m/%Y')})"
                    )
                    if entry and entry.withdrawn:
                        st.warning("I have withdrawn from this tournament.")
                        if entry.withdraw_reason:
                            st.caption(f"Withdrawal Reason: {entry.withdraw_reason}")
                    elif entry:
                        joined_field = entry.selected_field or t.field
                        grade_text = entry.grade if entry.grade else "Pending"
                        remarks_text = entry.remarks if entry.remarks else "No remarks yet"
                        st.caption(f"Field: {joined_field} | Grade: {grade_text} | Remarks: {remarks_text}")
                    elif len(fields_list) > 1:
                        chosen_field = st.selectbox(
                            "Select Field to Join",
                            fields_list,
                            key=f"tourn_field_{t.id}",
                        )
                    else:
                        chosen_field = fields_list[0] if fields_list else t.field
                with t_col2:
                    if entry and entry.withdrawn:
                        if not entry.withdraw_reason:
                            if st.button("Write Reason", key=f"open_reason_{t.id}", use_container_width=True):
                                st.session_state[f"show_withdraw_reason_{t.id}"] = True
                    elif entry:
                        if st.button("Joined", key=f"withdraw_tourn_{t.id}", use_container_width=True):
                            entry.withdrawn = True
                            session.commit()
                            st.rerun()
                    else:
                        if st.button("Join Tournament", key=f"join_tourn_{t.id}", use_container_width=True):
                            session.add(
                                TournamentEntry(
                                    tournament_id=t.id,
                                    athlete_id=profile.id,
                                    selected_field=chosen_field,
                                )
                            )
                            session.commit()
                            st.success(f"Joined {t.name} ({chosen_field}).")
                            st.rerun()

                if entry and entry.withdrawn and not entry.withdraw_reason and st.session_state.get(f"show_withdraw_reason_{t.id}"):
                    with st.form(f"withdraw_reason_form_{t.id}"):
                        w_reason = st.text_area("Reason for Withdrawal", placeholder="Explain why you withdrew from the tournament...")
                        if st.form_submit_button("Submit Reason", type="primary"):
                            if len(w_reason.strip()) < 3:
                                st.error("Please enter a valid reason.")
                            else:
                                entry.withdraw_reason = w_reason.strip()
                                session.commit()
                                st.session_state[f"show_withdraw_reason_{t.id}"] = False
                                st.success("Withdrawal reason saved.")
                                st.rerun()
        else:
            st.info("No tournaments scheduled by the committee yet.")

        st.subheader("🏆 Tournament Game Scores & Coach Feedback")
        tourn_list = list(
            session.scalars(
                select(TournamentResult)
                .where(TournamentResult.athlete_id == profile.id)
                .order_by(TournamentResult.game_date.desc())
            )
        )
        if tourn_list:
            avg_t = round(sum(t.game_score for t in tourn_list) / len(tourn_list), 1)
            m1, m2 = st.columns(2)
            m1.metric("Games Scored", len(tourn_list))
            m2.metric("Average Game Score", f"{avg_t:.1f} / 100")
            render_tournament_table(tourn_list)
        else:
            st.info("No tournament games scored by your coach yet.")

    elif nav_page == "Notifications":
        st.subheader("🔔 Notifications")
        has_notifications = False

        for n in active_notices:
            has_notifications = True
            st.warning(
                f"📢 **Committee Notice to Coach ({format_review_month(n.review_month)}):** "
                f"{n.message} *(Issued {format_local_datetime(n.created_at)})*"
            )

        for t in scheduled_tournaments:
            if t.id not in joined_ids:
                has_notifications = True
                st.info(
                    f"🏆 **Tournament Scheduled:** {t.name} ({t.field}) on "
                    f"{t.tournament_date.strftime('%d/%m/%Y')} — Open Tournaments in the sidebar to join."
                )

        if latest_score is None or latest_score.review_month != current_month:
            has_notifications = True
            st.info(
                f"⏳ **Missing Data Alert:** Your coach has not yet entered your {current_month} monthly scores. "
                "You will not be penalized while awaiting coach submission."
            )

        if early_warn["is_early_warning"]:
            has_notifications = True
            st.markdown(
                f"""
                <div class="pulse-card-warning">
                    <strong>⚠️ Early Warning:</strong> {early_warn['reason']}.
                </div>
                """,
                unsafe_allow_html=True,
            )

        if not has_notifications:
            st.info("No active notifications.")

    elif nav_page == "Weekly Progress":
        require_permission(auth_user, Permission.LOG_ATHLETE_WEEKLY_PROGRESS)
        st.subheader("Submit Weekly Progress Check-in")
        default_monday = date.today() - timedelta(days=date.today().weekday())
        with st.form("athlete_weekly_form"):
            w_col1, w_col2, w_col3 = st.columns(3)
            with w_col1:
                wk_date = st.date_input("Week Starting", value=default_monday, format="DD/MM/YYYY")
            with w_col2:
                load_hours = st.number_input("Weekly Training Hours", min_value=0.0, max_value=60.0, value=12.0, step=0.5)
            with w_col3:
                self_rating = st.slider("Self Rating (1–10)", min_value=1, max_value=10, value=8)
            milestones = st.text_input("Key Milestones Achieved", placeholder="e.g., 400m split improved by 0.4s")
            feedback = st.text_area("Weekly Reflection & Challenges", placeholder="Share wins, soreness, or areas needing support...")
            if st.form_submit_button("Submit Weekly Progress", type="primary"):
                try:
                    payload = WeeklyProgressInput(
                        athlete_id=profile.id,
                        author_id=auth_user.user_id,
                        author_role=UserRole.ATHLETE,
                        week_start_date=wk_date,
                        training_load_hours=float(load_hours),
                        self_rating=int(self_rating),
                        milestones_achieved=milestones.strip(),
                        feedback_notes=feedback.strip(),
                    )
                    existing_wk = session.scalar(
                        select(WeeklyProgress).where(
                            WeeklyProgress.athlete_id == profile.id,
                            WeeklyProgress.week_start_date == payload.week_start_date,
                            WeeklyProgress.author_role == UserRole.ATHLETE,
                        )
                    )
                    if existing_wk:
                        existing_wk.training_load_hours = payload.training_load_hours
                        existing_wk.self_rating = payload.self_rating
                        existing_wk.milestones_achieved = payload.milestones_achieved
                        existing_wk.feedback_notes = payload.feedback_notes
                    else:
                        session.add(WeeklyProgress(**payload.model_dump()))
                    session.commit()
                    vector_service.index_document(
                        doc_id=f"weekly_athlete_{profile.id}_{payload.week_start_date}",
                        text=f"Athlete weekly ({payload.week_start_date}): {payload.milestones_achieved}. {payload.feedback_notes}",
                        metadata={"athlete_id": profile.id, "type": "athlete_weekly"},
                    )
                    st.success("Weekly progress recorded!")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Validation error: {exc}")

    elif nav_page == "Timeline & Plan":
        st.subheader("🎯 Improvement Plan Tracker")
        plans = list(
            session.scalars(
                select(ImprovementPlanItem)
                .where(ImprovementPlanItem.athlete_id == profile.id)
                .order_by(ImprovementPlanItem.deadline.asc())
            )
        )
        if plans:
            for item in plans:
                with st.expander(f"{item.goal_title} • Due {item.deadline.strftime('%d/%m/%Y')} • [{item.status}]", expanded=True):
                    st.caption(f"Target Area: {item.target_area}")
                    st.write(f"Latest Check-in: {item.latest_checkin or 'No check-in yet.'}")
                    new_checkin = st.text_input("Update check-in", key=f"checkin_{item.id}", value=item.latest_checkin)
                    new_status = st.selectbox(
                        "Status",
                        ["Not Started", "In Progress", "Completed"],
                        index=["Not Started", "In Progress", "Completed"].index(item.status)
                        if item.status in ["Not Started", "In Progress", "Completed"]
                        else 1,
                        key=f"status_{item.id}",
                    )
                    if st.button("Save Check-in", key=f"save_plan_{item.id}"):
                        item.latest_checkin = new_checkin.strip()
                        item.status = new_status
                        session.commit()
                        st.success("Plan check-in updated!")
                        st.rerun()
        else:
            st.info("No active improvement plan goals assigned.")

        st.divider()
        st.subheader("📜 Athlete Development Timeline")
        timeline = build_athlete_development_timeline(session, profile.id, auth_user.role)
        if timeline:
            render_wrapped_table(
                timeline,
                columns=[("date", "Date"), ("type", "Type"), ("title", "Event"), ("details", "Details")],
            )
        else:
            st.caption("No timeline events recorded yet.")

    elif nav_page == "AI Mentor":
        require_permission(auth_user, Permission.USE_AI_ASSISTANT)
        st.subheader("AI Scholarship & Performance Mentor")
        question = st.text_input(
            "Ask about your score breakdown or how to self-correct before the monthly committee review:",
            value="What should I focus on this month to protect or improve my scholarship?",
        )
        if st.button("Generate Personalized Insight", type="primary"):
            breakdown = (
                {k: getattr(latest_score, k) * w for k, (_, w) in SCORING_WEIGHTS.items()}
                if latest_score
                else {}
            )
            with st.spinner("Analyzing your logs & score breakdown..."):
                insight = generate_athlete_insight(
                    athlete_id=profile.id,
                    athlete_name=auth_user.full_name,
                    sport=profile.sport,
                    composite_score=latest_score.composite_score if latest_score else 0.0,
                    breakdown=breakdown,
                    attendance_rate=signals["attendance_rate_pct"],
                    question=question,
                )
            st.markdown(insight)
