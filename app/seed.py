
from datetime import date, timedelta
from typing import TypedDict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import hash_password
from app.config import logger
from app.models import (
    AthleteContextNote,
    AthleteProfile,
    AttendanceStatus,
    Complaint,
    DailyAttendance,
    ImprovementPlanItem,
    MonthlyScore,
    ScholarshipDecision,
    Tournament,
    TournamentEntry,
    TournamentResult,
    User,
    UserRole,
    WeeklyProgress,
)
from app.scoring import compute_composite_score


DEMO_PASSWORD = "pulse123"


class _AthleteSpec(TypedDict):
    email: str
    name: str
    sport: str
    age_group: str
    tier: str
    parent_id: int
    scores: tuple[int, int, int, int, int, int] | None
    history_deltas: tuple[int, int]
    attendance_pattern: list[AttendanceStatus]
    summary: str
    context_note: tuple[str, str] | None
    plan: tuple[str, str, int, str, str] | None


def _rpe_for_status(status: AttendanceStatus) -> int:
    if status == AttendanceStatus.PRESENT:
        return 8

    if status == AttendanceStatus.LATE:
        return 5

    return 1


def seed_database(session: Session) -> bool:
    existing_user = session.scalar(select(User.id).limit(1))

    if existing_user is not None:
        return False

    password_hash = hash_password(DEMO_PASSWORD)

    coach = User(
        email="coach@pulse.org",
        full_name="Coach Elena Vance",
        password_hash=password_hash,
        role=UserRole.COACH,
        sport="Badminton",
    )

    committee = User(
        email="committee@pulse.org",
        full_name="Dr. Marcus Sterling (Committee Chair)",
        password_hash=password_hash,
        role=UserRole.COMMITTEE,
    )

    parent1 = User(
        email="parent.maya@pulse.org",
        full_name="Priya Lin",
        password_hash=password_hash,
        role=UserRole.PARENT,
    )

    parent2 = User(
        email="parent.liam@pulse.org",
        full_name="David Okafor",
        password_hash=password_hash,
        role=UserRole.PARENT,
    )

    session.add_all([coach, committee, parent1, parent2])
    session.flush()

    athletes_spec: list[_AthleteSpec] = [
        {
            "email": "athlete@pulse.org",
            "name": "Maya Lin",
            "sport": "Badminton",
            "age_group": "U18",
            "tier": "Full Scholarship",
            "parent_id": parent1.id,
            "scores": (89, 86, 84, 88, 92, 85),
            "history_deltas": (-5, -2),
            "attendance_pattern": (
                [AttendanceStatus.PRESENT] * 18
                + [AttendanceStatus.LATE, AttendanceStatus.PRESENT]
            ),
            "summary": (
                "Consistent personal bests in singles match play; "
                "exemplary training discipline."
            ),
            "context_note": None,
            "plan": None,
        },
        {
            "email": "liam@pulse.org",
            "name": "Liam Okafor",
            "sport": "Badminton",
            "age_group": "U17",
            "tier": "Full Scholarship",
            "parent_id": parent2.id,
            "scores": (68, 66, 65, 70, 72, 69),
            "history_deltas": (9, 5),
            "attendance_pattern": (
                [AttendanceStatus.PRESENT] * 13
                + [AttendanceStatus.LATE] * 4
                + [AttendanceStatus.EXCUSED] * 3
            ),
            "summary": (
                "Recovering from minor ankle sprain; "
                "court-agility volume dipped over past 3 weeks."
            ),
            "context_note": (
                "Injury",
                "Managed a mild ankle sprain with team physio; "
                "cleared for full footwork drills next week.",
            ),
            "plan": (
                "Rebuild 3-set match stamina",
                "Training Commitment & Consistency",
                21,
                "In Progress",
                "Completed 4/5 morning court blocks this week.",
            ),
        },
        {
            "email": "sofia@pulse.org",
            "name": "Sofia Alvarez",
            "sport": "Badminton",
            "age_group": "U16",
            "tier": "Partial Scholarship",
            "parent_id": parent1.id,
            "scores": (58, 55, 60, 56, 65, 62),
            "history_deltas": (6, 3),
            "attendance_pattern": (
                [AttendanceStatus.PRESENT] * 11
                + [AttendanceStatus.ABSENT] * 5
                + [AttendanceStatus.LATE] * 4
            ),
            "summary": (
                "Missed 5 morning conditioning blocks; "
                "placed on 60-90 day consistency focus."
            ),
            "context_note": (
                "Exams",
                "National mock exams ran for two weeks; "
                "arranged make-up conditioning sessions for Saturdays.",
            ),
            "plan": (
                "90% morning conditioning attendance",
                "Training Commitment & Consistency",
                45,
                "In Progress",
                "Attended 4 of 5 sessions since exams ended.",
            ),
        },
        {
            "email": "noah@pulse.org",
            "name": "Noah Bennett",
            "sport": "Badminton",
            "age_group": "U18",
            "tier": "Full Scholarship",
            "parent_id": parent2.id,
            "scores": (44, 40, 48, 42, 55, 50),
            "history_deltas": (8, 4),
            "attendance_pattern": (
                [AttendanceStatus.PRESENT] * 8
                + [AttendanceStatus.ABSENT] * 9
                + [AttendanceStatus.LATE] * 3
            ),
            "summary": (
                "Significant drop in attendance and academic eligibility "
                "compliance; formal review required."
            ),
            "context_note": (
                "Family Matters",
                "Commute disruption due to family relocation; "
                "working with school counselor on schedule.",
            ),
            "plan": (
                "Academic eligibility check-in & 4x/wk training",
                "Discipline & Accountability",
                30,
                "Not Started",
                "Initial counselor meeting scheduled.",
            ),
        },
        {
            "email": "zara@pulse.org",
            "name": "Zara Patel",
            "sport": "Badminton",
            "age_group": "U16",
            "tier": "Full Scholarship",
            "parent_id": parent1.id,
            "scores": None,
            "history_deltas": (0, 0),
            "attendance_pattern": (
                [AttendanceStatus.PRESENT] * 19
                + [AttendanceStatus.EXCUSED]
            ),
            "summary": (
                "Strong net-play and smash progression; "
                "awaiting coach monthly submission."
            ),
            "context_note": None,
            "plan": None,
        },
    ]

    today = date.today()
    current_month = today.strftime("%Y-%m")

    previous_month_date = today.replace(day=1) - timedelta(days=1)
    previous_month = previous_month_date.strftime("%Y-%m")

    two_months_ago_date = previous_month_date.replace(day=1) - timedelta(days=1)
    two_months_ago = two_months_ago_date.strftime("%Y-%m")

    for athlete_spec in athletes_spec:
        athlete_user = User(
            email=athlete_spec["email"],
            full_name=athlete_spec["name"],
            password_hash=password_hash,
            role=UserRole.ATHLETE,
        )

        session.add(athlete_user)
        session.flush()

        athlete_profile = AthleteProfile(
            user_id=athlete_user.id,
            coach_id=coach.id,
            parent_id=athlete_spec["parent_id"],
            sport=athlete_spec["sport"],
            age_group=athlete_spec["age_group"],
            scholarship_tier=athlete_spec["tier"],
            enrollment_date=today - timedelta(days=180),
        )

        session.add(athlete_profile)
        session.flush()

        for day_offset, attendance_status in enumerate(
            athlete_spec["attendance_pattern"],
            start=1,
        ):
            attendance_date = today - timedelta(days=day_offset)

            session.add(
                DailyAttendance(
                    athlete_id=athlete_profile.id,
                    log_date=attendance_date,
                    status=attendance_status,
                    session_minutes=(
                        90
                        if attendance_status != AttendanceStatus.ABSENT
                        else 0
                    ),
                    rpe_effort=_rpe_for_status(attendance_status),
                    notes=(
                        "Completed morning drills and strength block."
                        if attendance_status == AttendanceStatus.PRESENT
                        else "Follow-up logged."
                    ),
                )
            )

        has_high_scores = (
            athlete_spec["scores"] is None
            or athlete_spec["scores"][0] > 70
        )

        for week_offset in (7, 14):
            week_start_date = today - timedelta(
                days=week_offset + today.weekday()
            )

            session.add(
                WeeklyProgress(
                    athlete_id=athlete_profile.id,
                    author_id=athlete_user.id,
                    author_role=UserRole.ATHLETE,
                    week_start_date=week_start_date,
                    training_load_hours=(
                        12.5 if has_high_scores else 7.5
                    ),
                    self_rating=8 if has_high_scores else 5,
                    milestones_achieved=(
                        "Hit target split times and completed recovery mobility."
                    ),
                    feedback_notes=(
                        "Feeling focused on upcoming regional qualifiers."
                    ),
                )
            )

            if athlete_spec["scores"] is not None:
                session.add(
                    WeeklyProgress(
                        athlete_id=athlete_profile.id,
                        author_id=coach.id,
                        author_role=UserRole.COACH,
                        week_start_date=week_start_date,
                        training_load_hours=(
                            12.5 if has_high_scores else 7.5
                        ),
                        self_rating=8 if has_high_scores else 5,
                        milestones_achieved="Technical form check completed.",
                        feedback_notes=athlete_spec["summary"],
                    )
                )

        if athlete_spec["scores"] is not None:
            delta_previous, delta_current = athlete_spec["history_deltas"]

            for review_month, score_delta in [
                (two_months_ago, delta_previous),
                (previous_month, delta_current),
            ]:
                adjusted_scores = [
                    min(100, max(0, score + score_delta))
                    for score in athlete_spec["scores"]
                ]

                evaluation = compute_composite_score(*adjusted_scores)

                session.add(
                    MonthlyScore(
                        athlete_id=athlete_profile.id,
                        coach_id=coach.id,
                        review_month=review_month,
                        sporting_performance=adjusted_scores[0],
                        training_commitment=adjusted_scores[1],
                        competition_participation=adjusted_scores[2],
                        discipline_accountability=adjusted_scores[3],
                        scholarship_eligibility=adjusted_scores[4],
                        development_potential=adjusted_scores[5],
                        composite_score=evaluation.composite_score,
                        is_flagged=evaluation.is_flagged,
                        recommended_category=evaluation.recommended_category.value,
                        coach_summary=athlete_spec["summary"],
                    )
                )

                session.add(
                    ScholarshipDecision(
                        athlete_id=athlete_profile.id,
                        committee_member_id=committee.id,
                        review_month=review_month,
                        composite_score_at_decision=evaluation.composite_score,
                        decision_category=evaluation.recommended_category,
                        reason=(
                            f"Review ({review_month}): "
                            f"{athlete_spec['summary']}"
                        ),
                    )
                )

            current_evaluation = compute_composite_score(
                *athlete_spec["scores"]
            )

            session.add(
                MonthlyScore(
                    athlete_id=athlete_profile.id,
                    coach_id=coach.id,
                    review_month=current_month,
                    sporting_performance=athlete_spec["scores"][0],
                    training_commitment=athlete_spec["scores"][1],
                    competition_participation=athlete_spec["scores"][2],
                    discipline_accountability=athlete_spec["scores"][3],
                    scholarship_eligibility=athlete_spec["scores"][4],
                    development_potential=athlete_spec["scores"][5],
                    composite_score=current_evaluation.composite_score,
                    is_flagged=current_evaluation.is_flagged,
                    recommended_category=(
                        current_evaluation.recommended_category.value
                    ),
                    coach_summary=athlete_spec["summary"],
                )
            )

        else:
            evaluation = compute_composite_score(82, 84, 80, 85, 88, 82)

            session.add(
                MonthlyScore(
                    athlete_id=athlete_profile.id,
                    coach_id=coach.id,
                    review_month=previous_month,
                    sporting_performance=82,
                    training_commitment=84,
                    competition_participation=80,
                    discipline_accountability=85,
                    scholarship_eligibility=88,
                    development_potential=82,
                    composite_score=evaluation.composite_score,
                    is_flagged=evaluation.is_flagged,
                    recommended_category=evaluation.recommended_category.value,
                    coach_summary=(
                        "Strong prior month; awaiting current month coach evaluation."
                    ),
                )
            )

        context_note = athlete_spec["context_note"]
        if context_note is not None:
            category, note_text = context_note

            session.add(
                AthleteContextNote(
                    athlete_id=athlete_profile.id,
                    review_month=current_month,
                    category=category,
                    note=note_text,
                )
            )

        plan = athlete_spec["plan"]
        if plan is not None:
            (
                goal_title,
                target_area,
                days_until_deadline,
                plan_status,
                latest_checkin,
            ) = plan

            session.add(
                ImprovementPlanItem(
                    athlete_id=athlete_profile.id,
                    goal_title=goal_title,
                    target_area=target_area,
                    deadline=today + timedelta(days=days_until_deadline),
                    status=plan_status,
                    latest_checkin=latest_checkin,
                )
            )

    seeded_athletes = list(session.scalars(select(AthleteProfile).order_by(AthleteProfile.id.asc())))
    if len(seeded_athletes) >= 2:
        session.add_all(
            [
                Complaint(
                    athlete_id=seeded_athletes[0].id,
                    category="Equipment",
                    subject="Shuttlecock supply low",
                    description="Practice court needs fresh shuttlecocks for evening drills.",
                    send_to_committee=False,
                    status="Open",
                ),
                Complaint(
                    athlete_id=seeded_athletes[1].id,
                    category="Facility",
                    subject="Court lighting flicker",
                    description="Court 2 overhead lights flicker during evening sessions.",
                    send_to_committee=True,
                    status="Open",
                ),
            ]
        )

    if len(seeded_athletes) >= 3:
        t1 = Tournament(
            name="Regional Badminton Tournament",
            field="Badminton",
            tournament_date=today - timedelta(days=2),
            registration_deadline=today - timedelta(days=3),
            is_closed=True,
            results_published=True,
            created_by_id=committee.id,
        )
        t2 = Tournament(
            name="Inter Academy Cup 2026",
            field="Badminton",
            tournament_date=today + timedelta(days=1),
            registration_deadline=today,
            is_closed=False,
            results_published=True,
            created_by_id=committee.id,
        )
        session.add_all([t1, t2])
        session.flush()

        session.add_all(
            [
                TournamentEntry(
                    tournament_id=t1.id,
                    athlete_id=seeded_athletes[2].id,
                    selected_field="Badminton",
                    withdrawn=False,
                    grade="Loss (45/100)",
                    remarks="Need more footwork and net-recovery practice.",
                    coach_id=coach.id,
                ),
                TournamentResult(
                    athlete_id=seeded_athletes[2].id,
                    coach_id=coach.id,
                    tournament_name=t1.name,
                    game_date=t1.tournament_date,
                    opponent_or_event="Central High",
                    result_outcome="Loss",
                    game_score=45.0,
                    coach_feedback="Need more footwork and net-recovery practice.",
                ),
                TournamentEntry(
                    tournament_id=t2.id,
                    athlete_id=seeded_athletes[2].id,
                    selected_field="Badminton",
                    withdrawn=False,
                    grade="3rd Place (65/100)",
                    remarks="Good rally control; tighten backhand defense.",
                    coach_id=coach.id,
                ),
                TournamentResult(
                    athlete_id=seeded_athletes[2].id,
                    coach_id=coach.id,
                    tournament_name=t2.name,
                    game_date=t2.tournament_date,
                    opponent_or_event="Central High",
                    result_outcome="3rd Place",
                    game_score=65.0,
                    coach_feedback="Good rally control; tighten backhand defense.",
                ),
            ]
        )

    logger.info("Seeded initial PULSE demo dataset.")

    return True
