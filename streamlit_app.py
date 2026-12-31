import base64
from pathlib import Path

import streamlit as st
from sqlalchemy import select

from app.auth import authenticate_user, decode_access_token
from app.config import logger
from app.database import Base, engine, get_db_session
from app.models import User, UserRole
from app.schemas import CreateUserInput
from app.seed import seed_database
from app.services.user_service import create_platform_user, list_users_by_role
from app.ui.styles import apply_pulse_theme, render_hero
from app.ui.views_athlete import render_athlete_view
from app.ui.views_coach import render_coach_view
from app.ui.views_committee import render_committee_view
from app.ui.views_parent import render_parent_view


ASSETS_DIR = Path(__file__).resolve().parent / "app" / "assets"


st.set_page_config(
    page_title="PULSE | Sports Scholarship Tracking Platform",
    page_icon="🏅",
    layout="wide",
    initial_sidebar_state="collapsed",
)


@st.cache_resource
def _bootstrap_app() -> None:
    Base.metadata.create_all(bind=engine)

    with get_db_session() as session:
        seed_database(session)

    logger.info("PULSE application bootstrapped.")


@st.cache_data
def _load_image_b64(filename: str) -> str:
    image_path = ASSETS_DIR / filename

    if not image_path.exists():
        return ""

    return base64.b64encode(image_path.read_bytes()).decode("ascii")


def _render_theme_toggle(key_suffix: str) -> None:
    is_dark_mode = bool(
        st.session_state.get("pulse_dark_mode", False)
    )

    button_label = "☀️ Light" if is_dark_mode else "🌙 Dark"

    if st.button(
        button_label,
        key=f"theme_toggle_{key_suffix}",
        width="stretch",
    ):
        st.session_state["pulse_dark_mode"] = not is_dark_mode
        st.rerun()


def _render_landing_page() -> None:
    nav_left, nav_center, nav_right = st.columns([2.4, 4.3, 1.3])

    with nav_left:
        st.markdown(
            '<div class="pulse-glass-pill-bar" style="justify-content:center; gap:0.55rem;">'
            '<span style="font-size:1.25rem;">🏅</span>'
            '<span style="font-size:1.35rem; font-weight:900; letter-spacing:0.12em; '
            'background: linear-gradient(135deg, #3F6D96 0%, #E87454 100%); '
            '-webkit-background-clip: text; -webkit-text-fill-color: transparent;">PULSE</span>'
            '</div>',
            unsafe_allow_html=True,
        )

    with nav_center:
        st.markdown(
            '<div class="pulse-glass-pill-bar" style="justify-content:space-around; font-size:0.9rem;">'
            '<span><strong>Daily</strong> Attendance</span>'
            '<span>•</span>'
            '<span><strong>Weekly</strong> Progress</span>'
            '<span>•</span>'
            '<span><strong>Monthly</strong> 6-Parameter Review</span>'
            '</div>',
            unsafe_allow_html=True,
        )

    with nav_right:
        if st.button(
            "Sign In →",
            type="primary",
            width="stretch",
        ):
            st.session_state["show_login"] = True
            st.rerun()

    hero_image = _load_image_b64("hero_stadium.jpg")

    background_style = (
        f"background-image: url('data:image/jpeg;base64,{hero_image}');"
        if hero_image
        else "background: linear-gradient(135deg, #5B8FB9 0%, #B6D0E2 55%, #FF9A76 100%);"
    )

    st.markdown(
        f"""
        <div class="pulse-stage" style="{background_style}">
            <div class="pulse-stage-overlay">
                <div style="max-width: 650px;">
                    <div style="display:inline-block; background: linear-gradient(135deg, rgba(255,154,118,0.92), rgba(91,143,185,0.92)); padding: 0.3rem 0.95rem; border-radius: 999px; font-size: 0.82rem; font-weight: 800; letter-spacing: 0.16em; color: #FFFFFF; text-transform: uppercase; margin-bottom: 0.75rem; border: 1px solid rgba(255,255,255,0.65); box-shadow: 0 4px 14px rgba(37,50,75,0.22);">
                        PULSE • SPORTS SCHOLARSHIP PLATFORM
                    </div>
                    <h1 style="font-size: 2.75rem; line-height: 1.12; font-weight: 800; color: #FFFFFF; margin: 0; text-shadow: 0 4px 18px rgba(37,50,75,0.35);">
                        Track Every Stride.<br/>Empower Every Scholarship.
                    </h1>
                    <p style="font-size: 1.05rem; color: #F6F4FB; margin-top: 0.85rem; text-shadow: 0 2px 10px rgba(37,50,75,0.30);">
                        PULSE replaces scattered spreadsheets with real-time visibility—uniting athletes, coaches, parents, and committees around transparent, data-driven monthly reviews.
                    </p>
                </div>
                <div style="display: flex; justify-content: space-between; gap: 1.25rem; flex-wrap: wrap; margin-top: 1.75rem;">
                    <div class="pulse-floating-glass" style="min-width: 260px; max-width: 340px;">
                        <div style="font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.08em; color: #51607A; font-weight: 700;">
                            Real-Time Visibility
                        </div>
                        <div style="font-size: 1.55rem; font-weight: 800; color: #25324B; margin: 0.2rem 0;">
                            6 Weighted Pillars
                        </div>
                        <div style="font-size: 0.88rem; color: #51607A;">
                            Live composite scoring, attendance calendars, and real-time score breakdowns before committee day.
                        </div>
                    </div>
                    <div class="pulse-floating-glass" style="min-width: 260px; max-width: 330px;">
                        <div style="display: flex; justify-content: space-between; align-items: center;">
                            <span style="font-weight: 800; font-size: 1.05rem; color: #25324B;">400m Track Cohort</span>
                            <span class="pulse-badge-ok">Active Cycle</span>
                        </div>
                        <div style="font-size: 0.85rem; color: #51607A; margin-top: 0.35rem;">
                            Daily logs • Weekly coach feedback • Monthly governance &amp; Excel briefs
                        </div>
                    </div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.subheader("Athletes in Motion, Supported by Clear Data")

    gallery_col1, gallery_col2, gallery_col3 = st.columns(3)

    gallery_items = [
        (
            "athlete_track.jpg",
            "Track & Field Excellence",
            "Daily session attendance and RPE effort feed directly into training consistency.",
        ),
        (
            "athlete_swim.jpg",
            "Aquatics & Endurance",
            "Weekly coach check-ins and split milestones keep development plans actionable.",
        ),
        (
            "hero_stadium.jpg",
            "Unified Governance",
            "Monthly 6-parameter evaluations and transparent committee records in one place.",
        ),
    ]

    for column, (image_name, title, caption) in zip(
        [gallery_col1, gallery_col2, gallery_col3],
        gallery_items,
    ):
        with column:
            image_path = ASSETS_DIR / image_name

            if image_path.exists():
                st.image(
                    str(image_path),
                    width="stretch",
                )

            st.markdown(
                f"""
                <div class="pulse-landing-card" style="margin-top: 0.4rem;">
                    <h4 style="margin-top:0;">{title}</h4>
                    <p style="font-size:0.9rem; margin-bottom:0;">{caption}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown("<br/>", unsafe_allow_html=True)

    st.subheader("Designed for Every Role in the Programme")

    role_col1, role_col2, role_col3, role_col4 = st.columns(4)

    roles_info = [
        (
            "🏃 Athlete",
            "Log daily attendance and weekly progress, inspect the evidence behind every score, and share personal context with coaches.",
        ),
        (
            "📋 Coach",
            "Submit weekly technical feedback, score all 6 weighted parameters monthly, and guide 60–90 day development plans.",
        ),
        (
            "🏛️ Committee",
            "Review auto-calculated composite scores, inspect monthly trajectory trends, and record official decisions with timestamped rationale.",
        ),
        (
            "👪 Parent / Guardian",
            "Follow your child's scholarship status, attendance calendar, and official committee outcomes in a clear read-only portal.",
        ),
    ]

    for column, (title, description) in zip(
        [role_col1, role_col2, role_col3, role_col4],
        roles_info,
    ):
        with column:
            st.markdown(
                f"""
                <div class="pulse-card" style="min-height: 225px;">
                    <h4 style="margin-top:0;">{title}</h4>
                    <p style="font-size:0.9rem; margin-bottom:0;">{description}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown("<br/>", unsafe_allow_html=True)

    flow_column, highlights_column = st.columns(2)

    with flow_column:
        st.subheader("How the Monthly Rhythm Works")

        st.markdown(
            """
            <div class="pulse-card" style="min-height: 360px;">
                <div style="margin-bottom: 0.85rem;">
                    <span class="pulse-badge-ok">01 • DAILY &amp; WEEKLY</span>
                    <p style="margin: 0.35rem 0 0 0; font-size: 0.92rem;">
                        Athletes log training attendance and effort while coaches share weekly technical feedback and milestones.
                    </p>
                </div>
                <div style="margin-bottom: 0.85rem;">
                    <span class="pulse-badge-ok">02 • CONTEXT &amp; PLANNING</span>
                    <p style="margin: 0.35rem 0 0 0; font-size: 0.92rem;">
                        Athletes add personal context—such as exams, recovery, or travel—and review their progress before meeting day.
                    </p>
                </div>
                <div>
                    <span class="pulse-badge-flag">03 • MONTHLY REVIEW</span>
                    <p style="margin: 0.35rem 0 0 0; font-size: 0.92rem;">
                        Coaches and committees review progress trends, update development plans, and record transparent outcomes.
                    </p>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with highlights_column:
        st.subheader("Why Programmes Choose PULSE")

        st.markdown(
            """
            <div class="pulse-card" style="min-height: 360px;">
                <div style="margin-bottom: 0.85rem;">
                    <strong>✨ Zero Last-Minute Surprises</strong>
                    <p style="margin: 0.25rem 0 0 0; font-size: 0.92rem;">
                        Athletes and families see live progress all month long—never waiting until after a committee meeting.
                    </p>
                </div>
                <div style="margin-bottom: 0.85rem;">
                    <strong>🤖 AI Coaching &amp; Governance Briefs</strong>
                    <p style="margin: 0.25rem 0 0 0; font-size: 0.92rem;">
                        Built-in semantic search and AI summaries turn weeks of training logs into clear, actionable guidance.
                    </p>
                </div>
                <div>
                    <strong>📄 One-Click Committee Reports</strong>
                    <p style="margin: 0.25rem 0 0 0; font-size: 0.92rem;">
                        Export polished Excel workbooks for board reviews in a single click.
                    </p>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("<br/>", unsafe_allow_html=True)

    cta_left, cta_center, cta_right = st.columns([2.2, 1.4, 2.2])

    with cta_center:
        if st.button(
            "Enter PULSE Portal →",
            type="primary",
            width="stretch",
            key="landing_cta",
        ):
            st.session_state["show_login"] = True
            st.rerun()

    with cta_right:
        _, theme_column = st.columns([2.5, 1])

        with theme_column:
            _render_theme_toggle("landing")


def _render_login_screen() -> None:
    """Render the sign-in and account registration screen."""
    if st.button("← Back to Overview"):
        st.session_state["show_login"] = False
        st.rerun()

    render_hero(
        "Sign In or Register — PULSE",
        "Access your Athlete, Coach, Committee, or Parent / Guardian portal.",
    )

    _, center_column, _ = st.columns([0.8, 1.8, 0.8])

    with center_column:
        signin_tab, register_tab = st.tabs(
            ["🔑 Sign In", "📝 Register"]
        )

        with signin_tab:
            with st.form("pulse_login_form"):
                email = st.text_input(
                    "Email",
                    placeholder="name@organization.org",
                )

                password = st.text_input(
                    "Password",
                    type="password",
                    placeholder="••••••••",
                )

                submitted = st.form_submit_button(
                    "Sign In",
                    type="primary",
                    width="stretch",
                )

                if submitted:
                    with get_db_session() as session:
                        result = authenticate_user(
                            session,
                            email,
                            password,
                        )
                        pending_user = None
                        if result is None:
                            pending_user = session.scalar(
                                select(User).where(User.email == email.strip().lower())
                            )

                    if result is None:
                        if pending_user is not None and not pending_user.is_active:
                            st.warning("Your registration is pending Committee approval.")
                        else:
                            st.error("Invalid email or password.")

                    else:
                        _, token = result

                        st.session_state["pulse_jwt"] = token
                        st.session_state["show_login"] = False

                        st.rerun()

        with register_tab:
            role_options = {
                "Athlete": UserRole.ATHLETE,
                "Coach": UserRole.COACH,
                "Committee": UserRole.COMMITTEE,
                "Parent / Guardian": UserRole.PARENT,
            }

            selected_role_label = st.selectbox(
                "Select Your Role",
                list(role_options.keys()),
                key="reg_role_select",
            )

            selected_role = role_options[selected_role_label]

            with st.form("pulse_register_form"):
                details_col1, details_col2 = st.columns(2)

                with details_col1:
                    register_name = st.text_input(
                        "Full Name",
                        placeholder="e.g., Jordan Rivera",
                    )

                    register_email = st.text_input(
                        "Email",
                        placeholder="jordan@organization.org",
                    )

                with details_col2:
                    register_password = st.text_input(
                        "Password (min 6 chars)",
                        type="password",
                        placeholder="••••••••",
                    )

                    confirm_password = st.text_input(
                        "Confirm Password",
                        type="password",
                        placeholder="••••••••",
                    )

                if selected_role == UserRole.ATHLETE:
                    athlete_col1, athlete_col2 = st.columns(2)

                    with athlete_col1:
                        register_sport = st.text_input(
                            "Sport",
                            value="Badminton",
                        )

                        register_age_group = st.text_input(
                            "Age Group",
                            value="U18",
                        )

                    with athlete_col2:
                        register_tier = st.selectbox(
                            "Scholarship Tier",
                            [
                                "Full Scholarship",
                                "Partial Scholarship",
                            ],
                        )

                        register_parent_name = st.text_input(
                            "Parent / Guardian Name (Optional)",
                            placeholder="e.g., Priya Lin",
                        )

                elif selected_role == UserRole.COACH:
                    register_sport = st.text_input(
                        "Sport",
                        value="Badminton",
                    )
                    register_age_group = "U18"
                    register_tier = "Full Scholarship"
                    register_parent_name = ""

                else:
                    register_sport = "Badminton"
                    register_age_group = "U18"
                    register_tier = "Full Scholarship"
                    register_parent_name = ""

                if st.form_submit_button(
                    "Submit Registration Request",
                    type="primary",
                    width="stretch",
                ):
                    if register_password != confirm_password:
                        st.error("Passwords do not match.")

                    else:
                        try:
                            with get_db_session() as session:
                                if selected_role == UserRole.ATHLETE:
                                    sport_clean = register_sport.strip()
                                    active_coaches = list_users_by_role(session, UserRole.COACH)
                                    matching_coaches = [
                                        c for c in active_coaches
                                        if (c.sport or "Badminton").strip().lower() == sport_clean.lower()
                                    ]
                                    if not matching_coaches:
                                        raise ValueError(
                                            f"No active coach is available for '{sport_clean}'. Registration cannot be completed."
                                        )

                                payload = CreateUserInput(
                                    full_name=register_name,
                                    email=register_email,
                                    password=register_password,
                                    role=selected_role,
                                    sport=register_sport,
                                    age_group=register_age_group,
                                    scholarship_tier=register_tier,
                                    coach_id=None,
                                    parent_id=None,
                                    requested_parent_name=register_parent_name or None,
                                )

                                create_platform_user(
                                    session,
                                    payload,
                                    is_active=False,
                                )

                            st.success(
                                "Registration request sent to the Committee! "
                                "You will be able to sign in once approved."
                            )

                        except Exception as exc:
                            st.error(f"Registration failed: {exc}")


def main() -> None:
    apply_pulse_theme()
    _bootstrap_app()

    token = st.session_state.get("pulse_jwt")

    if not token:
        if st.session_state.get("show_login"):
            _render_login_screen()
        else:
            _render_landing_page()

        return

    try:
        auth_user = decode_access_token(token)

    except Exception:
        st.session_state.pop("pulse_jwt", None)

        st.warning("Session expired. Please sign in again.")

        _render_login_screen()
        return

    with st.sidebar:
        st.markdown("## 🏅 PULSE")
        st.caption(f"Signed in as **{auth_user.full_name}**")
        st.caption(f"Role: **{auth_user.role.value.upper()}**")

    st.session_state["pulse_notifications"] = []

    with get_db_session() as session:
        if auth_user.role == UserRole.ATHLETE:
            render_athlete_view(session, auth_user)

        elif auth_user.role == UserRole.COACH:
            render_coach_view(session, auth_user)

        elif auth_user.role == UserRole.COMMITTEE:
            render_committee_view(session, auth_user)

        elif auth_user.role == UserRole.PARENT:
            render_parent_view(session, auth_user)

    with st.sidebar:
        with st.container():
            st.divider()
            all_notifs = st.session_state.get("pulse_notifications", [])
            read_notifs = st.session_state.setdefault("pulse_read_notifs", set())
            notifs = [(lvl, m) for lvl, m in all_notifs if m not in read_notifs]
            is_dark_mode = bool(st.session_state.get("pulse_dark_mode", False))

            col_notif, col_theme, col_signout = st.columns(3)

            with col_notif:
                with st.popover(
                    f"🔔 {len(notifs)}" if notifs else "🔔",
                    width="stretch",
                ):
                    if notifs:
                        if st.button("Mark All as Read", key="mark_all_read"):
                            read_notifs.update(m for _, m in notifs)
                            st.rerun()
                        for level, msg in notifs:
                            if level == "warning":
                                st.warning(msg)
                            else:
                                st.info(msg)
                    else:
                        st.info("No active notifications.")

                    if auth_user.role == UserRole.COMMITTEE:
                        with get_db_session() as s_notif:
                            pending_users = list(
                                s_notif.scalars(
                                    select(User)
                                    .where(User.is_active.is_(False))
                                    .order_by(User.created_at.desc())
                                )
                            )
                            for p_user in pending_users:
                                if p_user.role == UserRole.ATHLETE:
                                    st.caption(
                                        f"Review athlete **{p_user.full_name}** in **User Management → Pending Approvals** to assign coach & parent email."
                                    )
                                else:
                                    c_app, c_rej = st.columns(2)
                                    with c_app:
                                        if st.button(f"Approve {p_user.full_name}", key=f"notif_approve_{p_user.id}", width="stretch"):
                                            p_user.is_active = True
                                            s_notif.commit()
                                            st.rerun()
                                    with c_rej:
                                        if st.button(f"Reject {p_user.full_name}", key=f"notif_reject_{p_user.id}", width="stretch"):
                                            s_notif.delete(p_user)
                                            s_notif.commit()
                                            st.rerun()

            with col_theme:
                if st.button(
                    "☀️" if is_dark_mode else "🌙",
                    key="theme_toggle_sidebar",
                    help="Toggle Dark / Light Theme",
                    width="stretch",
                ):
                    st.session_state["pulse_dark_mode"] = not is_dark_mode
                    st.rerun()

            with col_signout:
                if st.button(
                    "⏻",
                    key="sidebar_sign_out",
                    help="Sign Out",
                    width="stretch",
                ):
                    st.session_state.pop("pulse_jwt", None)
                    st.session_state["show_login"] = False
                    st.rerun()


if __name__ == "__main__":
    main()