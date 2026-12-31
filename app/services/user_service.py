from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import hash_password
from app.config import logger
from app.models import AthleteProfile, User, UserRole
from app.schemas import CreateUserInput


def create_platform_user(
    session: Session,
    payload: CreateUserInput,
    is_active: bool = True,
) -> User:
    existing_user = session.scalar(
        select(User).where(User.email == payload.email)
    )

    if existing_user is not None:
        raise ValueError(
            f"An account with email '{payload.email}' already exists."
        )

    user = User(
        email=payload.email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        sport=(payload.sport.strip() or "Badminton") if payload.role == UserRole.COACH else None,
        is_active=is_active,
    )

    session.add(user)
    session.flush()

    if payload.role == UserRole.ATHLETE:
        athlete_profile = AthleteProfile(
            user_id=user.id,
            coach_id=payload.coach_id,
            parent_id=payload.parent_id,
            requested_parent_name=(
                payload.requested_parent_name.strip()
                if payload.requested_parent_name and payload.requested_parent_name.strip()
                else None
            ),
            sport=payload.sport.strip() or "Badminton",
            age_group=payload.age_group.strip() or "U18",
            scholarship_tier=(
                payload.scholarship_tier.strip() or "Full Scholarship"
            ),
            enrollment_date=date.today(),
        )

        session.add(athlete_profile)
        session.flush()

    logger.info(
        "Created new %s user: %s (%s)",
        payload.role.value,
        user.full_name,
        user.email,
    )

    return user


def list_users_by_role(session: Session, role: UserRole) -> list[User]:
    users = session.scalars(
        select(User)
        .where(
            User.role == role,
            User.is_active.is_(True),
        )
        .order_by(User.full_name.asc())
    )

    return list(users)


def list_users_directory(session: Session) -> list[dict[str, str]]:
    users = list(
        session.scalars(
            select(User).order_by(
                User.role.asc(),
                User.full_name.asc(),
            )
        )
    )

    directory_rows: list[dict[str, str]] = []

    for user in users:
        details = "—"

        if user.role == UserRole.ATHLETE and user.athlete_profile:
            athlete_profile = user.athlete_profile

            coach_name = (
                athlete_profile.coach.full_name
                if athlete_profile.coach
                else "Unassigned"
            )

            parent_name = (
                athlete_profile.parent.full_name
                if athlete_profile.parent
                else "Unassigned"
            )

            details = (
                f"{athlete_profile.sport} ({athlete_profile.age_group}) "
                f"• Coach: {coach_name} • Parent: {parent_name}"
            )
        elif user.role == UserRole.COACH:
            coached_names = [
                a.user.full_name
                for a in user.coached_athletes
                if a.user
            ]
            athletes_txt = ", ".join(coached_names) if coached_names else "No linked athletes"
            details = f"Sport: {user.sport or 'Badminton'} • Athletes: {athletes_txt}"
        elif user.role == UserRole.PARENT:
            children_names = [
                c.user.full_name
                for c in user.children_profiles
                if c.user
            ]
            details = (
                f"Athletes: {', '.join(children_names)}"
                if children_names
                else "No linked athletes"
            )

        directory_rows.append(
            {
                "name": user.full_name,
                "role": user.role.value.title(),
                "email": user.email,
                "details": details,
                "joined": user.created_at.strftime("%d/%m/%Y"),
            }
        )

    return directory_rows