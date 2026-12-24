"""Tests for Performance Intelligence, Smart Recommendations, Timeline, Early Warning & Automated Review."""

from datetime import date

from app.models import UserRole
from app.services.intelligence_service import (
    build_athlete_development_timeline,
    build_automated_committee_review_packet,
    compute_performance_intelligence,
    generate_smart_recommendations,
    get_active_coach_notices,
    issue_coach_notice,
)


def test_performance_intelligence_and_recommendations(db_session):
    intel = compute_performance_intelligence(db_session, athlete_id=3)
    assert intel["has_data"] is True
    assert intel["trend_label"] == "Declining"
    assert len(intel["weaknesses"]) >= 1

    recs = generate_smart_recommendations(db_session, athlete_id=3)
    assert len(recs) >= 2
    assert any("attendance" in r["recommendation"].lower() for r in recs)


def test_athlete_development_timeline_role_filtering(db_session):
    coach_tl = build_athlete_development_timeline(db_session, athlete_id=2, viewer_role=UserRole.COACH)
    parent_tl = build_athlete_development_timeline(db_session, athlete_id=2, viewer_role=UserRole.PARENT)
    assert any("Injury" in e["type"] for e in coach_tl)
    assert not any("Injury" in e["type"] for e in parent_tl)


def test_automated_committee_review_packet(db_session):
    current_month = date.today().strftime("%Y-%m")
    packet = build_automated_committee_review_packet(db_session, current_month)
    assert packet["total_reviewed"] == 4
    assert packet["critical_flagged_count"] == 2
    assert packet["early_warning_count"] == 1
    assert len(packet["recommended_review_cases"]) == 3


def test_committee_coach_notices_persist_and_resolve(db_session):
    current_month = date.today().strftime("%Y-%m")
    notice = issue_coach_notice(
        db_session,
        athlete_id=5,
        coach_id=1,
        issued_by_id=2,
        review_month=current_month,
        message="Please submit monthly 6-parameter score for Zara Patel.",
    )
    db_session.commit()

    active_all = get_active_coach_notices(db_session)
    active_zara = get_active_coach_notices(db_session, athlete_id=5)
    assert len(active_all) == 1
    assert len(active_zara) == 1
    assert "Zara Patel" in active_zara[0].message

    notice.is_resolved = True
    db_session.commit()
    assert len(get_active_coach_notices(db_session)) == 0
