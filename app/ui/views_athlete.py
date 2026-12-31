"""Athlete dashboard: real-time breakdown, evidence, calendar, context & plan."""

from datetime import date, timedelta

import streamlit as st
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import Permission, require_permission
from app.config import format_local_datetime, format_review_month, split_grade_position_score
from app.models import (
    AthleteProfile,
    AttendanceIssue,
    AttendanceStatus,
    Complaint,
    DailyAttendance,
    ImprovementPlanItem,
    MonthlyScore,
    ScholarshipDecision,
    Tournament,
    TournamentEntry,
    UserRole,
    WeeklyProgress,
)
from app.schemas import (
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
            "Overview",
            "Attendance Calendar",
            "Score & Evidence",
            "Tournaments",
            "Weekly Progress",
            "Complaints",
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
    unjoined_tournaments = [t for t in scheduled_tournaments if t.id not in joined_ids]
    missing_monthly = latest_score is None or latest_score.review_month != current_month
    notifs = []
    for n in active_notices:
        notifs.append((
            "warning",
            f"📢 **Committee Notice to Coach ({format_review_month(n.review_month)}):** "
            f"{n.message} *(Issued {format_local_datetime(n.created_at)})*",
        ))
    for t in unjoined_tournaments:
        notifs.append((
            "info",
            f"🏆 **Tournament Scheduled:** {t.name} ({t.field}) on "
            f"{t.tournament_date.strftime('%d/%m/%Y')}",
        ))
    my_tourn_entries = list(
        session.scalars(
            select(TournamentEntry).where(
                TournamentEntry.athlete_id == profile.id,
                TournamentEntry.withdrawn.is_(False),
            )
        )
    )
    for e in my_tourn_entries:
        if e.tournament.results_published or e.grade:
            pos_txt, score_txt = split_grade_position_score(e.grade)
            notifs.append((
                "info",
                f"🏅 **Tournament Results Out:** {e.tournament.name} "
                f"({e.tournament.tournament_date.strftime('%d/%m/%Y')}) — "
                f"Position: {pos_txt} | Score: {score_txt}",
            ))
    if missing_monthly:
        notifs.append((
            "info",
            f"⏳ **Missing Data Alert:** Your coach has not yet entered your {current_month} monthly scores. "
            "You will not be penalized while awaiting coach submission.",
        ))
    if early_warn["is_early_warning"]:
        notifs.append((
            "warning",
            f"⚠️ **Early Warning:** {early_warn['reason']}.",
        ))
    st.session_state["pulse_notifications"] = notifs

    if nav_page == "Overview":
        coach_name = profile.coach.full_name if profile.coach else "Unassigned"
        parent_name = profile.parent.full_name if profile.parent else "Unassigned"
        current_monday = date.today() - timedelta(days=date.today().weekday())
        weekly_rows = list(
            session.scalars(
                select(WeeklyProgress)
                .where(
                    WeeklyProgress.athlete_id == profile.id,
                    WeeklyProgress.week_start_date < current_monday,
                )
                .order_by(WeeklyProgress.week_start_date.asc())
            )
        )

        o1, o2, o3 = st.columns(3)
        o1.metric("Composite Score", f"{latest_score.composite_score:.1f} / 100" if latest_score else "Pending")
        o2.metric("30-Day Attendance", f"{signals['attendance_rate_pct']:.1f}%")
        o3.metric("30-Day Training Hours", f"{signals['total_training_hours_30d']:.1f} hours")

        o4, o5, o6 = st.columns(3)
        o4.metric("Assigned Coach", coach_name)
        o5.metric("Parent / Guardian", parent_name)
        with o6:
            if latest_score or early_warn["is_early_warning"]:
                render_status_badge(latest_score, early_warn["is_early_warning"])
            else:
                st.metric("Status", "Awaiting Score")

        if latest_score:
            col_left, col_right = st.columns(2)
            with col_left:
                st.plotly_chart(build_points_earned_vs_possible_bars(latest_score), width="stretch", theme=None, config={"displayModeBar": False})
            with col_right:
                st.plotly_chart(build_tier_milestone_gauge(latest_score), width="stretch", theme=None, config={"displayModeBar": False})

        if scores:
            st.plotly_chart(build_monthly_trend_chart(scores), width="stretch", theme=None, config={"displayModeBar": False})
        else:
            st.info("No monthly scores yet.")

    elif nav_page == "Score & Evidence":
        tab_ev, tab_comm = st.tabs(["🔍 Score Evidence", "🏛️ Committee Decisions"])

        with tab_ev:
            if latest_score:
                st.subheader("🔍 Evidence Behind Each Score")
                param_map = {f"{label} ({int(w*100)}%)": key for key, (label, w) in SCORING_WEIGHTS.items()}
                chosen_param_label = st.selectbox("Tap a parameter to inspect its supporting evidence", list(param_map.keys()))
                ev = get_parameter_evidence(
                    session, profile.id, param_map[chosen_param_label], latest_score.review_month
                )
                e1, e2 = st.columns(2)
                e1.metric("Parameter Score", f"{ev['raw_score']:.0f} / 100")
                e2.metric("Weighted Points", f"{ev['weighted_points']:.1f} / {ev['weight_pct']}")
                st.info(f"**Coach Summary:** {ev['coach_summary']}")
                if ev["weekly_evidence"]:
                    render_wrapped_table(
                        ev["weekly_evidence"],
                        columns=[("week", "Week"), ("by", "By"), ("milestones", "Milestones"), ("notes", "Notes")],
                    )
            else:
                st.info("Your coach has not submitted a monthly evaluation yet.")

        with tab_comm:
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
            else:
                st.info("No committee decisions recorded yet.")

    elif nav_page == "Attendance Calendar":
        recent_att_28 = list(
            session.scalars(
                select(DailyAttendance)
                .where(DailyAttendance.athlete_id == profile.id)
                .order_by(DailyAttendance.log_date.desc())
                .limit(35)
            )
        )
        tab_cal, tab_issue = st.tabs(
            ["📅 Calendar & Log", "🚩 Raise Issue"]
        )

        with tab_cal:
            st.plotly_chart(build_attendance_calendar(recent_att_28, days=28), width="stretch", theme=None)

            st.subheader("📝 Log My Daily Attendance")
            with st.form("athlete_self_attendance_form"):
                a_col1, a_col2, a_col3 = st.columns(3)
                with a_col1:
                    self_att_date = st.date_input(
                        "Date",
                        value=date.today(),
                        min_value=date.today(),
                        max_value=date.today(),
                        format="DD/MM/YYYY",
                        disabled=True,
                    )
                with a_col2:
                    self_att_status = st.selectbox("Status", [s.value for s in AttendanceStatus])
                with a_col3:
                    self_att_mins = st.number_input("Session Minutes", min_value=0, max_value=600, value=90, step=15)
                self_att_notes = st.text_input("Notes (Optional)", placeholder="Session summary or reason...")
                if st.form_submit_button("Submit Attendance (Pending Coach Approval)", type="primary"):
                    if self_att_date != date.today():
                        st.error("You can only log attendance for today.")
                    else:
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
                            st.success("Attendance logged for today and sent for coach approval.")
                            st.rerun()

        with tab_issue:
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

    elif nav_page == "Tournaments":
        st.subheader("🏆 Scheduled Tournaments")

        if scheduled_tournaments:
            entries_by_tourn = {}
            for t in scheduled_tournaments:
                entry = session.scalar(
                    select(TournamentEntry).where(
                        TournamentEntry.tournament_id == t.id,
                        TournamentEntry.athlete_id == profile.id,
                    )
                )
                entries_by_tourn[t.id] = entry

            f1, f2 = st.columns(2)
            with f1:
                t_status_filter = st.selectbox(
                    "Filter by Status",
                    ["All", "Joined", "Withdrawn", "Not Joined"],
                    key="ath_tourn_status_filter",
                )
            with f2:
                t_name_filter = st.selectbox(
                    "Filter by Tournament",
                    ["All"] + [t.name for t in scheduled_tournaments],
                    key="ath_tourn_name_filter",
                )

            filtered_tournaments = []
            for t in scheduled_tournaments:
                entry = entries_by_tourn[t.id]
                t_status = "Withdrawn" if (entry and entry.withdrawn) else ("Joined" if entry else "Not Joined")
                if t_status_filter != "All" and t_status != t_status_filter:
                    continue
                if t_name_filter != "All" and t.name != t_name_filter:
                    continue
                filtered_tournaments.append((t, entry))

            if filtered_tournaments:
                tourn_table_rows = []
                for t, entry in filtered_tournaments:
                    if entry and entry.withdrawn:
                        t_status = "Withdrawn"
                        pos_text, score_text = "Withdrawn", "—"
                        remarks_text = entry.withdraw_reason or "—"
                    elif entry:
                        t_status = "Joined"
                        pos_text, score_text = split_grade_position_score(entry.grade)
                        remarks_text = entry.remarks or "—"
                    else:
                        t_status = "Closed" if (t.is_closed or date.today() >= (t.registration_deadline or t.tournament_date)) else "Open"
                        pos_text, score_text = "—", "—"
                        remarks_text = "—"
                    tourn_table_rows.append(
                        {
                            "Tournament": t.name,
                            "Date": t.tournament_date.strftime("%d/%m/%Y"),
                            "Status": t_status,
                            "Position": pos_text,
                            "Score": score_text,
                            "Remarks": remarks_text,
                        }
                    )
                render_wrapped_table(
                    tourn_table_rows,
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
                st.info("No tournaments match the selected filters.")

            with st.expander("📝 Join or Withdraw from a Tournament", expanded=False):
                t_action_map = {
                    f"{t.name} ({t.tournament_date.strftime('%d/%m/%Y')})": t
                    for t in scheduled_tournaments
                }
                chosen_t_label = st.selectbox(
                    "Select Tournament",
                    list(t_action_map.keys()),
                    key="ath_tourn_action_select",
                )
                act_t = t_action_map[chosen_t_label]
                act_entry = entries_by_tourn[act_t.id]
                act_closed = act_t.is_closed or date.today() >= (act_t.registration_deadline or act_t.tournament_date)
                act_fields = [f.strip() for f in act_t.field.split(",") if f.strip()]

                if act_entry and act_entry.withdrawn:
                    st.warning("You have withdrawn from this tournament.")
                    if not act_entry.withdraw_reason:
                        with st.form(f"withdraw_reason_form_{act_t.id}"):
                            w_reason = st.text_area("Reason for Withdrawal", placeholder="Explain why you withdrew from the tournament...")
                            if st.form_submit_button("Submit Reason", type="primary"):
                                if len(w_reason.strip()) < 3:
                                    st.error("Please enter a valid reason.")
                                else:
                                    act_entry.withdraw_reason = w_reason.strip()
                                    session.commit()
                                    st.success("Withdrawal reason saved.")
                                    st.rerun()
                elif act_entry:
                    if st.button("Withdraw from Tournament", key=f"withdraw_tourn_{act_t.id}"):
                        act_entry.withdrawn = True
                        session.commit()
                        st.rerun()
                elif act_closed:
                    st.info("Registration is closed for this tournament.")
                else:
                    chosen_field = (
                        st.selectbox("Select Field to Join", act_fields, key=f"tourn_field_{act_t.id}")
                        if len(act_fields) > 1
                        else (act_fields[0] if act_fields else act_t.field)
                    )
                    if st.button("Join Tournament", key=f"join_tourn_{act_t.id}", type="primary"):
                        session.add(
                            TournamentEntry(
                                tournament_id=act_t.id,
                                athlete_id=profile.id,
                                selected_field=chosen_field,
                            )
                        )
                        session.commit()
                        st.success(f"Joined {act_t.name} ({chosen_field}).")
                        st.rerun()
        else:
            st.info("No tournaments scheduled by the committee yet.")

    elif nav_page == "Complaints":
        st.subheader("📣 Submit a Complaint")
        with st.form("athlete_complaint_form"):
            c_col1, c_col2 = st.columns(2)
            with c_col1:
                comp_cat = st.selectbox(
                    "Category",
                    ["Training", "Facility", "Equipment", "Schedule", "Coach / Staff", "Other"],
                )
            with c_col2:
                comp_subject = st.text_input("Subject", placeholder="Brief title of your complaint")
            comp_desc = st.text_area("Complaint Details", placeholder="Describe the issue clearly...")
            comp_to_comm = st.checkbox("Also send to Committee (otherwise sent only to your Coach)")
            if st.form_submit_button("Submit Complaint", type="primary"):
                if len(comp_subject.strip()) < 3 or len(comp_desc.strip()) < 5:
                    st.error("Please enter both a subject and complaint details.")
                else:
                    session.add(
                        Complaint(
                            athlete_id=profile.id,
                            category=comp_cat,
                            subject=comp_subject.strip(),
                            description=comp_desc.strip(),
                            send_to_committee=comp_to_comm,
                            status="Open",
                        )
                    )
                    session.commit()
                    st.success("Complaint submitted.")
                    st.rerun()

        st.subheader("My Complaints")
        my_complaints = list(
            session.scalars(
                select(Complaint)
                .where(Complaint.athlete_id == profile.id)
                .order_by(Complaint.created_at.desc())
            )
        )
        if my_complaints:
            cf1, cf2 = st.columns(2)
            with cf1:
                cat_filter = st.selectbox(
                    "Filter by Category",
                    ["All"] + sorted({c.category for c in my_complaints}),
                    key="ath_comp_cat",
                )
            with cf2:
                date_filter = st.date_input(
                    "Filter by Date",
                    value=None,
                    format="DD/MM/YYYY",
                    key="ath_comp_date",
                )
            filtered_comp = [
                c for c in my_complaints
                if (cat_filter == "All" or c.category == cat_filter)
                and (date_filter is None or c.created_at.date() == date_filter)
            ]
            if filtered_comp:
                for c in filtered_comp:
                    sent_to = "Coach & Committee" if c.send_to_committee else "Coach Only"
                    with st.expander(f"{c.subject} • {c.created_at.strftime('%d/%m/%Y')} • {sent_to}", expanded=False):
                        st.write(c.description)
            else:
                st.info("No complaints match the selected filters.")
        else:
            st.info("No complaints submitted yet.")

    elif nav_page == "Weekly Progress":
        require_permission(auth_user, Permission.LOG_ATHLETE_WEEKLY_PROGRESS)
        st.subheader("Submit Weekly Progress Check-in")
        default_monday = date.today() - timedelta(days=date.today().weekday())
        with st.form("athlete_weekly_form"):
            w_col1, w_col2, w_col3 = st.columns(3)
            with w_col1:
                week_range = st.date_input(
                    "Select Week (Present Week Only)",
                    value=(default_monday, default_monday + timedelta(days=6)),
                    min_value=default_monday,
                    max_value=default_monday + timedelta(days=6),
                    format="DD/MM/YYYY",
                )
                wk_date = week_range[0] if isinstance(week_range, (tuple, list)) and week_range else default_monday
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
        tab_plan, tab_timeline = st.tabs(
            ["🎯 Improvement Plan Tracker", "📜 Athlete Development Timeline"]
        )

        with tab_plan:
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

        with tab_timeline:
            timeline = build_athlete_development_timeline(session, profile.id, auth_user.role)
            if timeline:
                tf1, tf2, tf3 = st.columns(3)
                with tf1:
                    type_opts = ["All"] + sorted({row["type"] for row in timeline})
                    chosen_type = st.selectbox("Filter by Type", type_opts, key="ath_tl_type")
                with tf2:
                    date_opts = ["All"] + sorted({row["date"] for row in timeline}, reverse=True)
                    chosen_date = st.selectbox("Filter by Date", date_opts, key="ath_tl_date")
                with tf3:
                    source_opts = ["All", "Coach", "Athlete", "Committee"]
                    chosen_source = st.selectbox("Filter by Role", source_opts, key="ath_tl_role")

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
                        columns=[("date", "Date"), ("type", "Type"), ("title", "Event"), ("details", "Details")],
                    )
                else:
                    st.info("No timeline entries match the selected filters.")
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
