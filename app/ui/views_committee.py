
from datetime import date, datetime, timezone

import pandas as pd
import streamlit as st
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import Permission, require_permission
from app.config import format_local_datetime, format_review_month
from app.models import (
    AthleteProfile,
    DecisionCategory,
    ImprovementPlanItem,
    MonthlyScore,
    ScholarshipDecision,
    Tournament,
    TournamentEntry,
    User,
    UserRole,
    AthleteContextNote,
)
from app.schemas import AuthenticatedUser, CreateUserInput, ScholarshipDecisionInput
from app.scoring import classify_score, detect_missing_data_alerts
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
from app.ui.charts import build_cohort_comparison_chart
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
    notifs = []
    for p_user in committee_pending_athletes:
        notifs.append(("info", f"⏳ **Pending Athlete Approval:** {p_user.full_name} ({p_user.email})"))
    for note in committee_context_notes:
        notifs.append(("info", f"🗣️ **Athlete's Side — {note.athlete.user.full_name} ({note.category}):** {note.note}"))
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
                            use_container_width=True,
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
        metric_col1, metric_col2, metric_col3, metric_col4, metric_col5 = st.columns(5)

        metric_col1.metric("Number of Athletes", len(athletes))
        metric_col2.metric("Number of Coaches", len(coaches))
        metric_col3.metric("Critical Flagged", len(flagged))
        metric_col4.metric("Early Warning", len(early_warnings))
        metric_col5.metric("Pending Decisions", pending_count)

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

        if rows:
            st.subheader("📋 Committee Cohort Table")

            table_df = pd.DataFrame(
                [
                    {
                        "Athlete": row["athlete_name"],
                        "Sport": row["sport"],
                        "Athlete's Side": row["athlete_context"] or "—",
                        "Official Decision": row["decision_category"],
                    }
                    for row in rows
                ]
            )

            st.dataframe(
                table_df,
                use_container_width=True,
                hide_index=True,
            )

            scored_names = {row["athlete_name"] for row in rows}
            all_athletes = list(
                session.scalars(
                    select(AthleteProfile).order_by(AthleteProfile.id.asc())
                )
            )
            chart_rows = list(rows)
            for a in all_athletes:
                if a.user.full_name not in scored_names:
                    chart_rows.append(
                        {
                            "athlete_name": a.user.full_name,
                            "composite_score": 0.0,
                            "is_flagged": False,
                        }
                    )

            st.plotly_chart(
                build_cohort_comparison_chart(chart_rows),
                use_container_width=True,
                theme=None,
            )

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

            with st.expander("📜 View Athlete Development Timeline"):
                timeline = build_athlete_development_timeline(
                    session,
                    selected["athlete_id"],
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
        st.subheader("🏆 Schedule a Tournament")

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
                    placeholder="e.g., Swimming, Badminton, 400m Sprint",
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
                        created_by_id=auth_user.user_id,
                    )
                    session.add(new_tournament)
                    session.commit()
                    st.success(
                        f"Scheduled '{new_tournament.name}' ({new_tournament.field}). "
                        "Coaches and athletes have been notified."
                    )
                    st.rerun()

        st.subheader("Scheduled Tournaments & Performances")

        tournaments = list(
            session.scalars(
                select(Tournament).order_by(Tournament.tournament_date.desc())
            )
        )

        if not tournaments:
            st.info("No tournaments scheduled yet.")
        else:
            for tournament in tournaments:
                st.markdown(
                    f"**{tournament.name}** — {tournament.field} "
                    f"({tournament.tournament_date.strftime('%d/%m/%Y')})"
                )
                entries = list(
                    session.scalars(
                        select(TournamentEntry).where(
                            TournamentEntry.tournament_id == tournament.id
                        )
                    )
                )
                if entries:
                    entry_rows = [
                        {
                            "Athlete": e.athlete.user.full_name,
                            "Field": e.selected_field or tournament.field,
                            "Status": "Withdrawn" if e.withdrawn else "Joined",
                            "Grade": e.grade or "Pending",
                            "Remarks": e.withdraw_reason if e.withdrawn and e.withdraw_reason else (e.remarks or "—"),
                            "Graded By": e.coach.full_name if e.coach else "—",
                        }
                        for e in entries
                    ]
                    st.dataframe(
                        pd.DataFrame(entry_rows),
                        use_container_width=True,
                        hide_index=True,
                    )
                else:
                    st.info("No athletes have joined this tournament yet.")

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

                if selected_role == UserRole.ATHLETE:
                    new_sport = st.text_input("Sport", value="Track & Field")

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
                    payload = CreateUserInput(
                        full_name=new_name,
                        email=new_email,
                        password=new_password,
                        role=selected_role,
                        sport=new_sport or "Track & Field",
                        age_group=new_age,
                        scholarship_tier=new_tier,
                        coach_id=coach_map[chosen_coach],
                        parent_id=parent_map[chosen_parent],
                    )

                    created = create_platform_user(session, payload)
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

        render_wrapped_table(
            directory_rows,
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
