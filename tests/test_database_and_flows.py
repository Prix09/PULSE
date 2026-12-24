"""Integration tests for seeded data, flagging queries, and live commitment signals."""

from datetime import date

from sqlalchemy import select

from app.auth import Permission, authenticate_user, require_permission
from app.models import (
    AthleteContextNote,
    AttendanceIssue,
    DecisionCategory,
    ImprovementPlanItem,
    ScholarshipDecision,
    TournamentResult,
    UserRole,
)
from app.schemas import AuthenticatedUser, CreateUserInput
from app.scoring import (
    detect_missing_data_alerts,
    estimate_live_commitment_signal,
    get_flagged_scores,
    get_parameter_evidence,
)
from app.services.user_service import create_platform_user, list_users_directory


def test_seeded_flagged_athletes_surfaced(db_session):
    current_month = date.today().strftime("%Y-%m")
    flagged = get_flagged_scores(db_session, current_month)
    assert len(flagged) == 2
    assert all(s.composite_score < 65.0 for s in flagged)
    assert flagged[0].composite_score <= flagged[1].composite_score


def test_live_commitment_signal_computed(db_session):
    sig = estimate_live_commitment_signal(db_session, athlete_id=1)
    assert sig["sessions_logged_30d"] == 20
    assert sig["attendance_rate_pct"] > 90.0
    assert sig["weekly_logs_count"] >= 2


def test_missing_data_alerts_and_evidence_and_plans(db_session):
    current_month = date.today().strftime("%Y-%m")
    alerts = detect_missing_data_alerts(db_session, current_month)
    assert any(a["athlete_name"] == "Zara Patel" for a in alerts)

    ev = get_parameter_evidence(db_session, athlete_id=1, param_key="training_commitment", review_month=current_month)
    assert ev["weight_pct"] == 20
    assert ev["attendance_rate_pct"] > 0

    ctx_notes = list(db_session.scalars(select(AthleteContextNote)))
    plans = list(db_session.scalars(select(ImprovementPlanItem)))
    assert len(ctx_notes) >= 3
    assert len(plans) >= 3


def test_decision_records_monthly_6month_and_1year(db_session):
    current_month = date.today().strftime("%Y-%m")
    for p_type, score in [("Monthly", 87.5), ("6-Month", 85.0), ("1-Year", 84.2)]:
        db_session.add(
            ScholarshipDecision(
                athlete_id=1,
                committee_member_id=2,
                review_month=current_month,
                period_type=p_type,
                composite_score_at_decision=score,
                decision_category=DecisionCategory.CONTINUE,
                reason=f"{p_type} review passed.",
            )
        )
    db_session.commit()

    decs = list(
        db_session.scalars(
            select(ScholarshipDecision).where(
                ScholarshipDecision.athlete_id == 1,
                ScholarshipDecision.review_month == current_month,
            )
        )
    )
    assert {d.period_type for d in decs} == {"Monthly", "6-Month", "1-Year"}


def test_create_new_athlete_and_parent_persists_and_authenticates(db_session):
    parent = create_platform_user(
        db_session,
        CreateUserInput(
            full_name="Samira Khan",
            email="samira.parent@pulse.org",
            password="pass1234",
            role=UserRole.PARENT,
        ),
    )
    athlete = create_platform_user(
        db_session,
        CreateUserInput(
            full_name="Aarav Khan",
            email="aarav@pulse.org",
            password="pass1234",
            role=UserRole.ATHLETE,
            sport="Badminton",
            age_group="U17",
            scholarship_tier="Full Scholarship",
            coach_id=1,
            parent_id=parent.id,
        ),
    )
    db_session.commit()

    auth_res = authenticate_user(db_session, "aarav@pulse.org", "pass1234")
    assert auth_res is not None
    assert auth_res[0].id == athlete.id

    alerts = detect_missing_data_alerts(db_session, date.today().strftime("%Y-%m"))
    assert not any(a["athlete_name"] == "Aarav Khan" for a in alerts)

    directory = list_users_directory(db_session)
    assert any(r["email"] == "aarav@pulse.org" and "Badminton" in r["details"] for r in directory)

    coach_ctx = AuthenticatedUser(user_id=1, email="coach@pulse.org", full_name="Coach", role=UserRole.COACH)
    require_permission(coach_ctx, Permission.CREATE_ATHLETE)


def test_attendance_issue_raised_and_resolved(db_session):
    iss = AttendanceIssue(
        athlete_id=1,
        log_date=date.today(),
        current_status="Absent",
        requested_status="Present",
        reason="Attended afternoon track session with coach approval.",
    )
    db_session.add(iss)
    db_session.commit()

    open_list = list(db_session.scalars(select(AttendanceIssue).where(AttendanceIssue.is_resolved.is_(False))))
    assert len(open_list) == 1

    iss.is_resolved = True
    db_session.commit()
    assert len(list(db_session.scalars(select(AttendanceIssue).where(AttendanceIssue.is_resolved.is_(False))))) == 0


def test_tournament_result_persists_and_appears_in_timeline(db_session):
    from app.services.intelligence_service import build_athlete_development_timeline

    tr = TournamentResult(
        athlete_id=1,
        coach_id=1,
        tournament_name="State Athletics Open",
        game_date=date.today(),
        opponent_or_event="400m Final",
        result_outcome="1st Place",
        game_score=91.5,
        coach_feedback="Strong finishing kick in the final 100m.",
    )
    db_session.add(tr)
    db_session.commit()

    tl = build_athlete_development_timeline(db_session, athlete_id=1, viewer_role=UserRole.ATHLETE)
    assert any(e["type"] == "Tournament" and "State Athletics Open" in e["title"] for e in tl)
