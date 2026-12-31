
from datetime import datetime, timedelta, timezone
from enum import Enum

import bcrypt
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings, logger
from app.models import User, UserRole
from app.schemas import AuthenticatedUser


class Permission(str, Enum):
    LOG_DAILY_ATTENDANCE = "log_daily_attendance"
    LOG_ATHLETE_WEEKLY_PROGRESS = "log_athlete_weekly_progress"
    VIEW_OWN_SCORE = "view_own_score"
    SUBMIT_COACH_WEEKLY_FEEDBACK = "submit_coach_weekly_feedback"
    SUBMIT_MONTHLY_SCORES = "submit_monthly_scores"
    VIEW_ALL_ATHLETES = "view_all_athletes"
    VIEW_FLAGGED_ATHLETES = "view_flagged_athletes"
    RECORD_SCHOLARSHIP_DECISION = "record_scholarship_decision"
    EXPORT_REPORTS = "export_reports"
    VIEW_CHILD_STATUS = "view_child_status"
    USE_AI_ASSISTANT = "use_ai_assistant"
    CREATE_ATHLETE = "create_athlete"
    MANAGE_USERS = "manage_users"


ROLE_PERMISSIONS: dict[UserRole, set[Permission]] = {
    UserRole.ATHLETE: {
        Permission.LOG_ATHLETE_WEEKLY_PROGRESS,
        Permission.VIEW_OWN_SCORE,
        Permission.USE_AI_ASSISTANT,
    },
    UserRole.COACH: {
        Permission.LOG_DAILY_ATTENDANCE,
        Permission.SUBMIT_COACH_WEEKLY_FEEDBACK,
        Permission.SUBMIT_MONTHLY_SCORES,
        Permission.VIEW_ALL_ATHLETES,
        Permission.VIEW_FLAGGED_ATHLETES,
        Permission.EXPORT_REPORTS,
        Permission.USE_AI_ASSISTANT,
        Permission.CREATE_ATHLETE,
    },
    UserRole.COMMITTEE: {
        Permission.VIEW_ALL_ATHLETES,
        Permission.VIEW_FLAGGED_ATHLETES,
        Permission.RECORD_SCHOLARSHIP_DECISION,
        Permission.EXPORT_REPORTS,
        Permission.USE_AI_ASSISTANT,
        Permission.CREATE_ATHLETE,
        Permission.MANAGE_USERS,
    },
    UserRole.PARENT: {
        Permission.VIEW_CHILD_STATUS,
    },
}


class AuthorizationError(PermissionError):
    pass


def hash_password(plain_password: str) -> str:
    salt = bcrypt.gensalt()
    password_hash = bcrypt.hashpw(
        plain_password.encode("utf-8"),
        salt
    )
    return password_hash.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            password_hash.encode("utf-8")
        )
    except ValueError:
        return False


def create_access_token(user: User) -> str:
    settings = get_settings()
    current_time = datetime.now(timezone.utc)

    payload = {
        "sub": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role.value,
        "iat": current_time,
        "exp": current_time + timedelta(
            minutes=settings.jwt_expiration_minutes
        ),
    }

    access_token = jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm
    )

    logger.info(
        "Issued JWT token for user %s (%s)",
        user.email,
        user.role.value
    )

    return access_token


def decode_access_token(token: str) -> AuthenticatedUser:
    settings = get_settings()

    payload = jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )

    authenticated_user = AuthenticatedUser(
        user_id=int(payload["sub"]),
        email=payload["email"],
        full_name=payload["full_name"],
        role=UserRole(payload["role"]),
        exp=datetime.fromtimestamp(
            payload["exp"],
            tz=timezone.utc
        ),
    )

    return authenticated_user


def authenticate_user(
    session: Session,
    email: str,
    password: str
) -> tuple[User, str] | None:

    normalized_email = email.strip().lower()

    user = session.scalar(
        select(User).where(
            User.email == normalized_email,
            User.is_active.is_(True)
        )
    )

    if user is None or not user.password_hash or not verify_password(password, user.password_hash):
        logger.warning(
            "Failed login attempt for email: %s",
            normalized_email
        )
        return None

    return user, create_access_token(user)


def has_permission(role: UserRole, permission: Permission) -> bool:
    assigned_permissions = ROLE_PERMISSIONS.get(role, set())
    return permission in assigned_permissions


def require_permission(
    user: AuthenticatedUser | None,
    permission: Permission
) -> None:

    if user is None:
        raise AuthorizationError("Authentication required.")

    if not has_permission(user.role, permission):
        logger.warning(
            "RBAC denied: user=%s role=%s permission=%s",
            user.email,
            user.role.value,
            permission.value,
        )

        raise AuthorizationError(
            f"Role '{user.role.value}' is not authorized for "
            f"'{permission.value}'."
        )
