"""Tests for PyJWT + bcrypt authentication and custom RBAC enforcement."""

import pytest

from app.auth import (
    AuthorizationError,
    Permission,
    authenticate_user,
    decode_access_token,
    hash_password,
    require_permission,
    verify_password,
)
from app.models import UserRole
from app.seed import DEMO_PASSWORD


def test_bcrypt_password_hashing():
    hashed = hash_password("SecurePass123!")
    assert hashed != "SecurePass123!"
    assert verify_password("SecurePass123!", hashed) is True
    assert verify_password("WrongPass", hashed) is False


def test_jwt_authentication_and_decode(db_session):
    result = authenticate_user(db_session, "athlete@pulse.org", DEMO_PASSWORD)
    assert result is not None
    user, token = result
    assert user.role == UserRole.ATHLETE

    decoded = decode_access_token(token)
    assert decoded.user_id == user.id
    assert decoded.email == "athlete@pulse.org"
    assert decoded.role == UserRole.ATHLETE


def test_rbac_permissions_enforced(db_session):
    _, athlete_token = authenticate_user(db_session, "athlete@pulse.org", DEMO_PASSWORD)
    _, coach_token = authenticate_user(db_session, "coach@pulse.org", DEMO_PASSWORD)
    _, parent_token = authenticate_user(db_session, "parent.maya@pulse.org", DEMO_PASSWORD)
    _, committee_token = authenticate_user(db_session, "committee@pulse.org", DEMO_PASSWORD)

    athlete = decode_access_token(athlete_token)
    coach = decode_access_token(coach_token)
    parent = decode_access_token(parent_token)
    committee = decode_access_token(committee_token)

    require_permission(athlete, Permission.VIEW_OWN_SCORE)
    with pytest.raises(AuthorizationError):
        require_permission(athlete, Permission.LOG_DAILY_ATTENDANCE)
    with pytest.raises(AuthorizationError):
        require_permission(athlete, Permission.RECORD_SCHOLARSHIP_DECISION)

    require_permission(coach, Permission.LOG_DAILY_ATTENDANCE)

    require_permission(parent, Permission.VIEW_CHILD_STATUS)
    with pytest.raises(AuthorizationError):
        require_permission(parent, Permission.SUBMIT_MONTHLY_SCORES)

    require_permission(committee, Permission.RECORD_SCHOLARSHIP_DECISION)
