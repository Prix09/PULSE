"""Glassmorphic CSS styling for PULSE: Powder Blue, Warm Sunset Peach, and Soft Lavender White."""

import streamlit as st

from app.config import format_local_datetime, format_review_month

PALETTE = {
    "lavender_white": "#F6F4FB",
    "lavender_card": "rgba(246, 244, 251, 0.74)",
    "lavender_border": "rgba(255, 255, 255, 0.72)",
    "powder_blue": "#5B8FB9",
    "powder_blue_soft": "#B6D0E2",
    "powder_blue_deep": "#3F6D96",
    "sunset_peach": "#FF9A76",
    "sunset_peach_deep": "#E87454",
    "sunset_peach_soft": "rgba(255, 154, 118, 0.18)",
    "ink": "#25324B",
    "text_muted": "#51607A",
}


def get_active_palette(dark_mode: bool | None = None) -> dict[str, str]:
    """Return light or dark palette dictionary."""
    if dark_mode is None:
        dark_mode = bool(st.session_state.get("pulse_dark_mode", False))
    if not dark_mode:
        return {
            **PALETTE,
            "app_bg": "linear-gradient(145deg, #F6F4FB 0%, #E7EFF8 52%, #FCEBE4 100%)",
            "sidebar_bg": "linear-gradient(180deg, rgba(63, 109, 150, 0.92) 0%, rgba(91, 143, 185, 0.88) 100%)",
            "card_bg": "rgba(246, 244, 251, 0.74)",
            "card_border": "rgba(255, 255, 255, 0.72)",
            "alert_bg": "rgba(255, 255, 255, 0.68)",
            "alert_border": "rgba(182, 208, 226, 0.65)",
            "text": "#25324B",
            "muted": "#51607A",
            "tbl_hdr_bg": "linear-gradient(135deg, #FFD6C6 0%, #DCE8F4 100%)",
            "tbl_row_even": "rgba(255,255,255,0.55)",
            "tbl_row_odd": "rgba(255, 241, 234, 0.45)",
        }
    return {
        **PALETTE,
        "app_bg": "linear-gradient(145deg, #0F172A 0%, #162238 55%, #241C24 100%)",
        "sidebar_bg": "linear-gradient(180deg, rgba(15, 23, 42, 0.97) 0%, rgba(28, 43, 70, 0.95) 100%)",
        "card_bg": "rgba(24, 36, 58, 0.82)",
        "card_border": "rgba(148, 163, 184, 0.28)",
        "alert_bg": "rgba(30, 44, 70, 0.85)",
        "alert_border": "rgba(91, 143, 185, 0.45)",
        "text": "#F1F5F9",
        "muted": "#CBD5E1",
        "tbl_hdr_bg": "linear-gradient(135deg, rgba(232, 116, 84, 0.35) 0%, rgba(63, 109, 150, 0.45) 100%)",
        "tbl_row_even": "rgba(24, 36, 58, 0.75)",
        "tbl_row_odd": "rgba(32, 46, 72, 0.75)",
    }


def apply_pulse_theme() -> None:
    """Inject Powder Blue, Warm Sunset Peach, Soft Lavender White (or Dark Mode) styling."""
    dark_mode = bool(st.session_state.get("pulse_dark_mode", False))
    p = get_active_palette(dark_mode)
    dark_overrides = ""
    if dark_mode:
        dark_overrides = """
        .stApp p, .stApp span, .stApp label, .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp li, .stApp small {
            color: #F1F5F9 !important;
        }
        .stApp input, .stApp textarea, .stApp div[data-baseweb="select"] > div {
            background-color: #1E293B !important;
            color: #F1F5F9 !important;
            border-color: rgba(148, 163, 184, 0.35) !important;
        }
        ul[role="listbox"], ul[role="listbox"] li {
            background-color: #1E293B !important;
            color: #F1F5F9 !important;
        }
        div[data-testid="stExpander"],
        div[data-testid="stExpander"] details,
        div[data-testid="stExpander"] summary,
        div[data-testid="stExpander"] details > summary {
            background-color: rgba(24, 36, 58, 0.90) !important;
            color: #F1F5F9 !important;
            border-color: rgba(148, 163, 184, 0.32) !important;
        }
        div[data-testid="stExpander"] svg {
            fill: #F1F5F9 !important;
            color: #F1F5F9 !important;
        }
        div[data-testid="stForm"] {
            background-color: rgba(24, 36, 58, 0.72) !important;
            border-color: rgba(148, 163, 184, 0.28) !important;
        }
        .stApp button[kind="secondary"] {
            background-color: #1E293B !important;
            color: #F1F5F9 !important;
            border: 1px solid rgba(148, 163, 184, 0.4) !important;
        }
        """

    st.markdown(
        f"""
        <style>
        @keyframes fadeInUp {{
            from {{
                opacity: 0;
                transform: translateY(14px);
            }}
            to {{
                opacity: 1;
                transform: translateY(0);
            }}
        }}
        @keyframes floatSoft {{
            0%, 100% {{
                transform: translateY(0px);
            }}
            50% {{
                transform: translateY(-5px);
            }}
        }}
        @keyframes gradientShift {{
            0% {{ background-position: 0% 50%; }}
            50% {{ background-position: 100% 50%; }}
            100% {{ background-position: 0% 50%; }}
        }}

        .stApp {{
            background: {p['app_bg']};
            background-attachment: fixed;
            color: {p['text']};
        }}
        .stApp h2 {{
            font-size: 1.35rem !important;
        }}
        .stApp h3 {{
            font-size: 1.12rem !important;
            font-weight: 700 !important;
        }}

        section[data-testid="stSidebar"] {{
            background: {p['sidebar_bg']};
            backdrop-filter: blur(18px);
            -webkit-backdrop-filter: blur(18px);
            border-right: 1px solid rgba(255, 255, 255, 0.25);
            color: #F6F4FB;
        }}
        section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] > div > div[data-testid="stVerticalBlock"] {{
            min-height: calc(100vh - 5rem);
            display: flex;
            flex-direction: column;
        }}
        section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] > div > div[data-testid="stVerticalBlock"] > div:last-child {{
            margin-top: auto !important;
        }}
        section[data-testid="stSidebar"] * {{
            color: #F6F4FB !important;
        }}
        section[data-testid="stSidebar"] .stSelectbox div[data-baseweb="select"] * {{
            color: #25324B !important;
        }}
        section[data-testid="stSidebar"] input {{
            color: #25324B !important;
            background-color: rgba(246, 244, 251, 0.92) !important;
        }}
        section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] button {{
            background: linear-gradient(135deg, rgba(91, 143, 185, 0.68) 0%, rgba(63, 109, 150, 0.88) 100%) !important;
            color: #FFFFFF !important;
            border: 1px solid rgba(182, 208, 226, 0.55) !important;
            border-radius: 8px !important;
            padding: 0 !important;
            width: 100% !important;
            min-height: 1.9rem !important;
            height: 1.9rem !important;
            display: flex !important;
            align-items: center !important;
            justify-content: center !important;
            line-height: 1 !important;
            font-size: 0.78rem !important;
            font-weight: 600 !important;
            box-shadow: 0 2px 8px rgba(37, 50, 75, 0.18) !important;
            transition: background 0.2s ease, transform 0.2s ease !important;
        }}
        section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] button > div,
        section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] button p {{
            display: flex !important;
            align-items: center !important;
            justify-content: center !important;
            font-size: 0.78rem !important;
            line-height: 1 !important;
            margin: 0 !important;
            padding: 0 !important;
        }}
        section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] button * {{
            color: #FFFFFF !important;
        }}
        section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] button:hover {{
            background: rgba(246, 244, 251, 0.88) !important;
            border-color: rgba(255, 255, 255, 0.95) !important;
            transform: translateY(-1px) !important;
        }}
        section[data-testid="stSidebar"] [data-testid="stHorizontalBlock"] button:hover * {{
            color: #25324B !important;
        }}
        section[data-testid="stSidebar"] div[role="radiogroup"] label {{
            padding: 0.28rem 0.4rem !important;
            margin-bottom: 0.1rem !important;
            border-radius: 8px !important;
            transition: background 0.18s ease !important;
        }}
        section[data-testid="stSidebar"] div[role="radiogroup"] label p {{
            font-size: 0.94rem !important;
            font-weight: 600 !important;
        }}
        section[data-testid="stSidebar"] div[role="radiogroup"] label:hover {{
            background: rgba(255, 255, 255, 0.14) !important;
        }}

        .pulse-hero {{
            background: linear-gradient(125deg, rgba(91, 143, 185, 0.88) 0%, rgba(182, 208, 226, 0.82) 55%, rgba(255, 154, 118, 0.78) 100%);
            background-size: 180% 180%;
            animation: gradientShift 12s ease infinite, fadeInUp 0.55s ease-out;
            backdrop-filter: blur(16px);
            -webkit-backdrop-filter: blur(16px);
            color: {PALETTE['ink']};
            padding: 1.5rem 1.85rem;
            border-radius: 20px;
            border: 1px solid rgba(255, 255, 255, 0.68);
            margin-bottom: 1.35rem;
            box-shadow: 0 10px 30px rgba(63, 109, 150, 0.14);
        }}
        .pulse-hero h1 {{
            margin: 0;
            font-size: 1.8rem;
            font-weight: 800;
            color: #FFFFFF;
            text-shadow: 0 2px 10px rgba(37, 50, 75, 0.22);
        }}
        .pulse-hero p {{
            margin: 0.4rem 0 0 0;
            font-size: 0.98rem;
            color: #FFFFFF;
            opacity: 0.96;
            text-shadow: 0 1px 6px rgba(37, 50, 75, 0.18);
        }}

        .pulse-card, .pulse-landing-card {{
            background: {p['card_bg']};
            backdrop-filter: blur(14px);
            -webkit-backdrop-filter: blur(14px);
            border: 1px solid {p['card_border']};
            border-radius: 18px;
            padding: 1.25rem 1.35rem;
            box-shadow: 0 8px 24px rgba(63, 109, 150, 0.08);
            margin-bottom: 0.85rem;
            animation: fadeInUp 0.5s ease-out;
            transition: transform 0.25s ease, box-shadow 0.25s ease;
            color: {p['text']};
        }}
        .pulse-card:hover, .pulse-landing-card:hover {{
            transform: translateY(-4px);
            box-shadow: 0 14px 32px rgba(63, 109, 150, 0.14);
        }}
        .pulse-landing-card {{
            border-top: 3px solid {PALETTE['powder_blue']};
            min-height: 155px;
        }}
        [data-testid="stImage"] img {{
            height: 220px;
            width: 100%;
            object-fit: cover;
            border-radius: 12px;
        }}

        .pulse-card-flagged {{
            background: rgba(255, 154, 118, 0.22);
            backdrop-filter: blur(12px);
            border: 1.5px solid {PALETTE['sunset_peach_deep']};
            border-radius: 16px;
            padding: 1rem 1.2rem;
            margin-bottom: 0.75rem;
            animation: fadeInUp 0.45s ease-out;
        }}
        .pulse-card-warning {{
            background: rgba(255, 154, 118, 0.13);
            backdrop-filter: blur(10px);
            border: 1px solid rgba(255, 154, 118, 0.45);
            border-radius: 12px;
            padding: 0.55rem 0.85rem;
            font-size: 0.86rem;
            margin-bottom: 0.5rem;
            animation: fadeInUp 0.45s ease-out;
        }}
        div[data-testid="stAlert"],
        div[data-testid="stAlert"] > div,
        div[role="alert"] {{
            padding: 0.4rem 0.75rem !important;
            border-radius: 10px !important;
            margin-bottom: 0.3rem !important;
            background: {p['alert_bg']} !important;
            background-color: {p['alert_bg']} !important;
            border: 1px solid {p['alert_border']} !important;
            color: {p['text']} !important;
            box-shadow: none !important;
        }}
        div[data-testid="stAlert"] > div,
        div[role="alert"] > div {{
            border: none !important;
            padding: 0 !important;
            background: transparent !important;
            background-color: transparent !important;
        }}
        div[data-testid="stAlert"] p,
        div[data-testid="stAlert"] div {{
            font-size: 0.85rem !important;
            line-height: 1.35 !important;
            color: {p['text']} !important;
        }}

        .pulse-badge-ok {{
            display: inline-block;
            background: linear-gradient(135deg, {PALETTE['powder_blue']} 0%, {PALETTE['powder_blue_deep']} 100%);
            color: #FFFFFF;
            padding: 0.24rem 0.75rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 700;
        }}
        .pulse-badge-flag {{
            display: inline-block;
            background: linear-gradient(135deg, {PALETTE['sunset_peach']} 0%, {PALETTE['sunset_peach_deep']} 100%);
            color: #FFFFFF;
            padding: 0.24rem 0.75rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 700;
        }}
        .pulse-badge-warning {{
            display: inline-block;
            background: linear-gradient(135deg, {PALETTE['sunset_peach']} 0%, {PALETTE['sunset_peach_deep']} 100%);
            color: #FFFFFF;
            padding: 0.2rem 0.65rem;
            border-radius: 999px;
            font-size: 0.76rem;
            font-weight: 700;
        }}

        .pulse-glass-pill-bar {{
            background: {p['card_bg']};
            backdrop-filter: blur(16px);
            -webkit-backdrop-filter: blur(16px);
            border: 1px solid {p['card_border']};
            color: {p['text']};
            border-radius: 999px;
            padding: 0.65rem 1.4rem;
            display: flex;
            align-items: center;
            justify-content: space-between;
            box-shadow: 0 8px 24px rgba(63, 109, 150, 0.10);
            margin-bottom: 1rem;
            animation: fadeInUp 0.45s ease-out;
        }}
        .pulse-stage {{
            position: relative;
            border-radius: 26px;
            overflow: hidden;
            min-height: 430px;
            background-size: cover;
            background-position: center;
            box-shadow: 0 18px 46px rgba(63, 109, 150, 0.20);
            border: 1px solid rgba(255, 255, 255, 0.7);
            margin-bottom: 1.5rem;
            animation: fadeInUp 0.6s ease-out;
        }}
        .pulse-stage-overlay {{
            background: linear-gradient(105deg, rgba(37, 50, 75, 0.56) 0%, rgba(91, 143, 185, 0.28) 55%, rgba(255, 154, 118, 0.20) 100%);
            min-height: 430px;
            padding: 2.5rem;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
        }}
        .pulse-floating-glass {{
            background: rgba(246, 244, 251, 0.78);
            backdrop-filter: blur(18px);
            -webkit-backdrop-filter: blur(18px);
            border: 1px solid rgba(255, 255, 255, 0.85);
            border-radius: 20px;
            padding: 1.15rem 1.35rem;
            box-shadow: 0 12px 30px rgba(37, 50, 75, 0.16);
            animation: floatSoft 5.5s ease-in-out infinite;
            color: {PALETTE['ink']};
        }}

        div[data-testid="stMetric"] {{
            background: {p['card_bg']};
            backdrop-filter: blur(12px);
            border: 1px solid {p['card_border']};
            border-radius: 14px;
            padding: 0.55rem 0.85rem;
            box-shadow: 0 4px 14px rgba(63, 109, 150, 0.06);
            animation: fadeInUp 0.45s ease-out;
        }}
        div[data-testid="stMetricLabel"] p {{
            font-size: 0.8rem !important;
            margin-bottom: 0.1rem !important;
        }}
        div[data-testid="stMetricValue"],
        div[data-testid="stMetricValue"] > div,
        div[data-testid="stMetricValue"] * {{
            font-size: clamp(0.9rem, 1.15vw, 1.18rem) !important;
            line-height: 1.25 !important;
            white-space: normal !important;
            overflow: visible !important;
            text-overflow: unset !important;
            word-break: break-word !important;
            overflow-wrap: break-word !important;
            max-width: 100% !important;
        }}
        .stButton > button[kind="primary"] {{
            background: linear-gradient(135deg, {PALETTE['sunset_peach']} 0%, {PALETTE['sunset_peach_deep']} 100%);
            color: #FFFFFF;
            border: 1px solid rgba(255, 255, 255, 0.45);
            border-radius: 999px;
            font-weight: 700;
            box-shadow: 0 4px 14px rgba(232, 116, 84, 0.28);
            transition: transform 0.2s ease, box-shadow 0.2s ease;
        }}
        .stButton > button[kind="primary"]:hover {{
            transform: translateY(-2px);
            box-shadow: 0 8px 20px rgba(232, 116, 84, 0.38);
            color: #FFFFFF;
        }}
        {dark_overrides}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_hero(title: str, subtitle: str = "") -> None:
    """Render a branded glassmorphic PULSE header banner."""
    sub_html = f"<p>{subtitle}</p>" if subtitle else ""
    st.markdown(
        f"""
        <div class="pulse-hero">
            <h1>{title}</h1>
            {sub_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_wrapped_table(records: list[dict], columns: list[tuple[str, str]]) -> None:
    """Render a scrollable, theme-matched HTML table without truncation."""
    if not records:
        return
    p = get_active_palette()
    headers_html = "".join(
        f"<th style='position:sticky; top:0; z-index:2; text-align:left; padding:0.55rem 0.75rem; "
        f"background:{p['tbl_hdr_bg']}; "
        f"color:{p['text']}; font-size:0.82rem; font-weight:700; border-bottom:2px solid #FF9A76;'>{label}</th>"
        for _, label in columns
    )
    rows_html = []
    for idx, rec in enumerate(records):
        bg = p["tbl_row_even"] if idx % 2 == 0 else p["tbl_row_odd"]
        cells = "".join(
            f"<td style='padding:0.5rem 0.75rem; font-size:0.84rem; color:{p['text']}; "
            f"border-bottom:1px solid rgba(255,154,118,0.22); vertical-align:top; "
            f"white-space:normal; word-wrap:break-word;'>{rec.get(key, '')}</td>"
            for key, _ in columns
        )
        rows_html.append(f"<tr style='background:{bg};'>{cells}</tr>")

    table_html = (
        "<div class='pulse-card' style='padding:0; max-height:285px; overflow-y:auto; overflow-x:auto; "
        "border:1.5px solid rgba(255,154,118,0.45);'>"
        "<table style='width:100%; border-collapse:collapse; table-layout:auto;'>"
        f"<thead><tr>{headers_html}</tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody>"
        "</table></div>"
    )
    st.markdown(table_html, unsafe_allow_html=True)


def render_month_selector_sidebar(available_months: list[str], label: str = "Review Month") -> str:
    """Render a clean MM/YYYY dropdown in the sidebar and return the selected YYYY-MM key."""
    from datetime import date, datetime

    current_ym = date.today().strftime("%Y-%m")
    months = sorted(set(available_months) | {current_ym}, reverse=True)
    display_map = {
        datetime.strptime(m, "%Y-%m").strftime("%m/%Y (%b %Y)"): m
        for m in months
    }
    labels = list(display_map.keys())
    selected_label = st.sidebar.selectbox(label, labels, index=0)
    return display_map[selected_label]


def render_status_badge(latest_score, is_early_warning: bool) -> None:
    """Render the standard FLAGGED / EARLY WARNING / ON TRACK badge."""
    if latest_score and latest_score.is_flagged:
        st.markdown('<span class="pulse-badge-flag">FLAGGED (&lt; 65)</span>', unsafe_allow_html=True)
        st.caption(latest_score.recommended_category)
    elif is_early_warning:
        st.markdown('<span class="pulse-badge-warning">EARLY WARNING</span>', unsafe_allow_html=True)
        st.caption(latest_score.recommended_category if latest_score else "")
    elif latest_score:
        st.markdown('<span class="pulse-badge-ok">ON TRACK</span>', unsafe_allow_html=True)
        st.caption(latest_score.recommended_category)


def render_tournament_table(tourn_list: list) -> None:
    """Render a wrapped table of tournament results and coach feedback."""
    t_rows = [
        {
            "date": tr.game_date.strftime("%d/%m/%Y"),
            "tournament": tr.tournament_name,
            "event": tr.opponent_or_event or "—",
            "outcome": tr.result_outcome,
            "score": f"{tr.game_score:.1f} / 100",
            "feedback": tr.coach_feedback,
        }
        for tr in tourn_list
    ]
    render_wrapped_table(
        t_rows,
        columns=[
            ("date", "Date"),
            ("tournament", "Tournament"),
            ("event", "Game / Event"),
            ("outcome", "Outcome"),
            ("score", "Score"),
            ("feedback", "Coach Feedback"),
        ],
    )


def render_decision_table(decisions: list) -> None:
    """Render a wrapped table of official committee decisions."""
    dec_records = [
        {
            "period": d.period_type,
            "month": format_review_month(d.review_month),
            "score": f"{d.composite_score_at_decision:.1f}",
            "recorded": format_local_datetime(d.decided_at),
            "decision": d.decision_category.value,
            "reason": d.reason,
        }
        for d in decisions
    ]
    render_wrapped_table(
        dec_records,
        columns=[
            ("period", "Period"),
            ("month", "Month"),
            ("score", "Score"),
            ("decision", "Outcome"),
            ("reason", "Reason"),
            ("recorded", "Timestamp"),
        ],
    )
