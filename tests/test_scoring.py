"""Tests for the 6-parameter weighted scoring engine and threshold flagging."""

import pytest

from app.models import DecisionCategory, MonthlyScore
from app.scoring import (
    classify_score,
    compute_composite_score,
    evaluate_early_warning,
)


def test_weighted_composite_score_calculation():
    result = compute_composite_score(90, 80, 70, 60, 100, 50)
    assert result.composite_score == 78.0
    assert result.is_flagged is False
    assert result.recommended_category == DecisionCategory.DEVELOPMENT_PLAN


def test_threshold_flagging_below_65():
    flagged = compute_composite_score(60, 60, 60, 60, 60, 60)
    assert flagged.composite_score == 60.0
    assert flagged.is_flagged is True
    assert flagged.recommended_category == DecisionCategory.CONDITIONAL

    borderline_ok = compute_composite_score(65, 65, 65, 65, 65, 65)
    assert borderline_ok.composite_score == 65.0
    assert borderline_ok.is_flagged is False
    assert borderline_ok.recommended_category == DecisionCategory.DEVELOPMENT_PLAN


def test_all_four_decision_tiers():
    assert classify_score(85.0) == DecisionCategory.CONTINUE
    assert classify_score(80.0) == DecisionCategory.DEVELOPMENT_PLAN
    assert classify_score(65.0) == DecisionCategory.DEVELOPMENT_PLAN
    assert classify_score(64.9) == DecisionCategory.CONDITIONAL
    assert classify_score(50.0) == DecisionCategory.CONDITIONAL
    assert classify_score(49.9) == DecisionCategory.REVIEW


def test_invalid_parameter_range_raises():
    with pytest.raises(ValueError):
        compute_composite_score(105, 80, 80, 80, 80, 80)


def test_early_warning_detects_falling_near_threshold():
    latest = MonthlyScore(
        athlete_id=1,
        review_month="2026-12",
        sporting_performance=68,
        training_commitment=66,
        competition_participation=65,
        discipline_accountability=70,
        scholarship_eligibility=72,
        development_potential=69,
        composite_score=68.15,
        is_flagged=False,
        recommended_category=DecisionCategory.DEVELOPMENT_PLAN.value,
    )
    prev = MonthlyScore(
        athlete_id=1,
        review_month="2026-11",
        sporting_performance=74,
        training_commitment=72,
        competition_participation=71,
        discipline_accountability=75,
        scholarship_eligibility=77,
        development_potential=74,
        composite_score=73.75,
        is_flagged=False,
        recommended_category=DecisionCategory.DEVELOPMENT_PLAN.value,
    )
    ew = evaluate_early_warning([latest, prev])
    assert ew["is_early_warning"] is True
    assert ew["delta"] < -2.0
