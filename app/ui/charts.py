
from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app.config import format_review_month
from app.models import AttendanceStatus
from app.scoring import FLAG_THRESHOLD, SCORING_WEIGHTS
from app.ui.styles import PALETTE


def _chart_theme() -> tuple[str, str, str]:
    if st.session_state.get("pulse_dark_mode", False):
        return (
            "rgba(24, 36, 58, 0.85)",
            "rgba(15, 23, 42, 0.65)",
            "#F1F5F9",
        )

    return (
        "rgba(246, 244, 251, 0.72)",
        "rgba(246, 244, 251, 0.45)",
        PALETTE["ink"],
    )


def build_points_earned_vs_possible_bars(score_obj) -> go.Figure:
    parameter_labels = []
    earned_points = []
    possible_points = []
    bar_colors = []

    for field, (label, weight) in SCORING_WEIGHTS.items():
        raw_score = float(getattr(score_obj, field))
        maximum_points = round(weight * 100, 1)
        weighted_points = round(raw_score * weight, 2)

        parameter_labels.append(label)
        earned_points.append(weighted_points)
        possible_points.append(maximum_points)

        color = (
            PALETTE["sunset_peach_deep"]
            if raw_score < FLAG_THRESHOLD
            else PALETTE["powder_blue"]
        )
        bar_colors.append(color)

    fig = go.Figure()

    fig.add_trace(
        go.Bar(
            y=parameter_labels,
            x=possible_points,
            orientation="h",
            marker_color="rgba(182, 208, 226, 0.38)",
            name="Points Possible",
            text=[
                f"{earned:.1f} / {possible:.0f}"
                for earned, possible in zip(
                    earned_points,
                    possible_points,
                )
            ],
            textposition="outside",
            cliponaxis=False,
        )
    )

    fig.add_trace(
        go.Bar(
            y=parameter_labels,
            x=earned_points,
            orientation="h",
            marker_color=bar_colors,
            name="Points Earned",
        )
    )

    paper_bg, plot_bg, font_color = _chart_theme()

    fig.update_layout(
        title=dict(
            text="<b>Points Earned vs. Points Possible</b>",
            x=0.5,
            xanchor="center",
            y=0.96,
            font=dict(family='"Poppins", "DM Sans", sans-serif', size=15, color=font_color),
        ),
        barmode="overlay",
        xaxis=dict(
            range=[0, 33],
            title="Weighted Points",
            automargin=True,
            tickfont=dict(color=font_color),
            title_font=dict(color=font_color),
        ),
        yaxis=dict(
            autorange="reversed",
            automargin=True,
            tickfont=dict(color=font_color, family='"Source Sans Pro", sans-serif'),
            ticksuffix="\u00a0\u00a0\u00a0",
        ),
        paper_bgcolor=paper_bg,
        plot_bgcolor=plot_bg,
        font=dict(
            family='"Source Sans Pro", sans-serif',
            color=font_color,
        ),
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.26,
            xanchor="right",
            x=1.0,
            font=dict(size=11, color=font_color),
        ),
        height=360,
        margin=dict(l=20, r=40, t=55, b=75),
    )

    return fig


def build_monthly_trend_chart(monthly_scores: list) -> go.Figure:
    ordered_scores = sorted(
        monthly_scores,
        key=lambda score: score.review_month,
    )

    month_labels = [
        f"{score.review_month.split('-')[1]}/{score.review_month.split('-')[0]}"
        for score in ordered_scores
    ]
    composite_scores = [
        score.composite_score for score in ordered_scores
    ]

    fig = go.Figure()

    decision_ranges = [
        (
            80, 105,
            "rgba(91, 143, 185, 0.16)",
            "Continue (>80)",
            "top left",
        ),
        (
            65, 80,
            "rgba(182, 208, 226, 0.16)",
            "Development Plan (65–80)",
            "top left",
        ),
        (
            50, 65,
            "rgba(255, 193, 130, 0.18)",
            "Conditional (50–65)",
            "top left",
        ),
        (
            0, 50,
            "rgba(255, 154, 118, 0.22)",
            "Scholarship Review (<50)",
            "bottom left",
        ),
    ]

    for lower, upper, color, label, position in decision_ranges:
        fig.add_hrect(
            y0=lower,
            y1=upper,
            fillcolor=color,
            line_width=0,
            annotation_text=label,
            annotation_position="top right" if lower >= 50 else "bottom right",
            annotation_font_size=10,
        )

    marker_colors = [
        PALETTE["sunset_peach_deep"]
        if score < FLAG_THRESHOLD
        else PALETTE["powder_blue"]
        for score in composite_scores
    ]

    fig.add_trace(
        go.Scatter(
            x=month_labels,
            y=composite_scores,
            mode="lines+markers+text",
            text=[f"{score:.1f}" for score in composite_scores],
            textposition="top center",
            line=dict(
                color=PALETTE["powder_blue_deep"],
                width=3.5,
            ),
            marker=dict(
                size=11,
                color=marker_colors,
                line=dict(color="#FFFFFF", width=1.5),
            ),
            name="Composite Score",
        )
    )

    paper_bg, plot_bg, font_color = _chart_theme()

    fig.update_layout(
        title=dict(
            text="<b>Monthly Score Trajectory Across Decision Tiers</b>",
            x=0.5,
            xanchor="center",
            font=dict(family='"Poppins", "DM Sans", sans-serif', size=15, color=font_color),
        ),
        yaxis=dict(
            range=[0, 105],
            title="Composite Score",
            automargin=True,
            tickfont=dict(color=font_color),
            title_font=dict(color=font_color),
        ),
        xaxis=dict(
            title="Review Month",
            automargin=True,
            tickfont=dict(color=font_color),
            title_font=dict(color=font_color),
        ),
        paper_bgcolor=paper_bg,
        plot_bgcolor=plot_bg,
        font=dict(
            family='"Source Sans Pro", "Segoe UI", sans-serif',
            color=font_color,
        ),
        height=340,
        margin=dict(l=55, r=30, t=55, b=48),
        showlegend=False,
    )

    return fig


def build_attendance_calendar(
    attendances: list,
    days: int = 28,
) -> go.Figure:
    today = date.today()
    start_date = today - timedelta(days=days - 1)

    calendar_start = start_date - timedelta(
        days=start_date.weekday()
    )
    calendar_end = today + timedelta(
        days=6 - today.weekday()
    )

    attendance_by_date = {
        record.log_date: record
        for record in attendances
    }

    status_codes = {
        AttendanceStatus.ABSENT: 1,
        AttendanceStatus.LATE: 2,
        AttendanceStatus.EXCUSED: 3,
        AttendanceStatus.PRESENT: 4,
    }

    weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    calendar_values = []
    hover_labels = []
    week_labels = []

    current_date = calendar_start

    while current_date <= calendar_end:
        week_values = []
        week_hover = []

        week_labels.append(
            current_date.strftime("%d/%m/%Y")
        )

        for _ in range(7):
            attendance = attendance_by_date.get(current_date)
            formatted_date = current_date.strftime("%d/%m/%Y")

            if current_date > today:
                week_values.append(0)
                week_hover.append(f"{formatted_date}: Future")

            elif attendance is None:
                week_values.append(0)
                week_hover.append(f"{formatted_date}: No Log")

            else:
                week_values.append(status_codes[attendance.status])
                week_hover.append(
                    f"{formatted_date}: {attendance.status.value} "
                    f"({attendance.session_minutes}m)"
                )

            current_date += timedelta(days=1)

        calendar_values.append(week_values)
        hover_labels.append(week_hover)

    colorscale = [
        [0.00, "#E2E8F0"],
        [0.20, "#E2E8F0"],
        [0.20, "#E87454"],
        [0.40, "#E87454"],
        [0.40, "#F6C270"],
        [0.60, "#F6C270"],
        [0.60, "#B6D0E2"],
        [0.80, "#B6D0E2"],
        [0.80, "#3F6D96"],
        [1.00, "#3F6D96"],
    ]

    fig = go.Figure(
        go.Heatmap(
            z=calendar_values,
            x=weekdays,
            y=week_labels,
            text=hover_labels,
            hoverinfo="text",
            colorscale=colorscale,
            zmin=0,
            zmax=4,
            xgap=5,
            ygap=5,
            showscale=False,
        )
    )

    paper_bg, plot_bg, font_color = _chart_theme()

    fig.update_layout(
        title=dict(
            text=(
                "<b>Attendance Calendar</b> "
                "(Deep Blue = Present • Powder Blue = Excused "
                "• Amber = Late • Peach = Absent • Grey = No Log)"
            ),
            x=0.5,
            xanchor="center",
            font=dict(family='"Poppins", "DM Sans", sans-serif', size=13, color=font_color),
        ),
        xaxis=dict(
            automargin=True,
            tickfont=dict(color=font_color),
        ),
        yaxis=dict(
            autorange="reversed",
            automargin=True,
            tickfont=dict(color=font_color),
        ),
        paper_bgcolor=paper_bg,
        plot_bgcolor=plot_bg,
        font=dict(
            family='"Source Sans Pro", "Segoe UI", sans-serif',
            color=font_color,
        ),
        height=245,
        margin=dict(l=105, r=20, t=50, b=35),
    )

    return fig


def build_cohort_comparison_chart(rows: list[dict]) -> go.Figure:
    dataframe = pd.DataFrame(rows)

    if dataframe.empty:
        return go.Figure()

    dataframe = dataframe.sort_values(
        "composite_score",
        ascending=True,
    )

    bar_colors = [
        PALETTE["sunset_peach_deep"]
        if is_flagged
        else PALETTE["powder_blue"]
        for is_flagged in dataframe["is_flagged"]
    ]

    fig = go.Figure(
        go.Bar(
            x=dataframe["composite_score"],
            y=dataframe["athlete_name"],
            orientation="h",
            marker_color=bar_colors,
            text=[
                f"{score:.1f}"
                for score in dataframe["composite_score"]
            ],
            textposition="outside",
        )
    )

    fig.add_vline(
        x=65,
        line_dash="dash",
        line_color=PALETTE["sunset_peach_deep"],
        annotation_text="Flag < 65",
        annotation_position="top left",
        annotation_font_size=10,
    )
    fig.add_vline(
        x=80,
        line_dash="dot",
        line_color=PALETTE["powder_blue_deep"],
        annotation_text="Continue > 80",
        annotation_position="top right",
        annotation_font_size=10,
    )

    paper_bg, plot_bg, font_color = _chart_theme()

    fig.update_layout(
        title=dict(
            text="<b>Cohort Composite Scores & Governance Thresholds</b>",
            x=0.5,
            xanchor="center",
            font=dict(family='"Poppins", "DM Sans", sans-serif', size=15, color=font_color),
        ),
        xaxis=dict(
            range=[0, 105],
            title="Composite Score",
            automargin=True,
            tickfont=dict(color=font_color),
            title_font=dict(color=font_color),
        ),
        yaxis=dict(
            automargin=True,
            tickfont=dict(color=font_color, family='"Source Sans Pro", sans-serif'),
            ticksuffix="\u00a0\u00a0\u00a0",
        ),
        paper_bgcolor=paper_bg,
        plot_bgcolor=plot_bg,
        font=dict(
            family='"Source Sans Pro", sans-serif',
            color=font_color,
        ),
        height=max(320, len(dataframe) * 34),
        margin=dict(l=20, r=30, t=48, b=40),
    )

    return fig


def build_tier_milestone_gauge(score_obj) -> go.Figure:
    paper_bg, _, font_color = _chart_theme()
    current_score = float(score_obj.composite_score)

    if current_score < 50:
        next_target, target_label = 50.0, "50 (Conditional)"
    elif current_score < 65:
        next_target, target_label = 65.0, "65 (Development Plan)"
    elif current_score <= 80:
        next_target, target_label = 80.0, "80+ (Continue)"
    else:
        next_target, target_label = 80.0, "80+ Buffer"

    fig = go.Figure(
        go.Indicator(
            mode="gauge+number+delta",
            value=current_score,
            number={
                "suffix": " / 100",
                "font": {"size": 28, "color": font_color},
            },
            delta={
                "reference": next_target,
                "increasing": {"color": PALETTE["powder_blue"]},
                "decreasing": {
                    "color": PALETTE["sunset_peach_deep"]
                },
                "suffix": f" vs {target_label}",
                "font": {"size": 13},
            },
            title={
                "text": "<b>Distance to Next Scholarship Milestone</b>",
                "font": {"family": '"Poppins", "DM Sans", sans-serif', "size": 15, "color": font_color},
            },
            gauge={
                "axis": {
                    "range": [0, 100],
                    "tickwidth": 1,
                    "tickcolor": font_color,
                },
                "bar": {
                    "color": PALETTE["powder_blue_deep"],
                    "thickness": 0.28,
                },
                "bgcolor": "rgba(255,255,255,0.2)",
                "steps": [
                    {
                        "range": [0, 50],
                        "color": "rgba(255, 154, 118, 0.35)",
                    },
                    {
                        "range": [50, 65],
                        "color": "rgba(246, 194, 112, 0.35)",
                    },
                    {
                        "range": [65, 80],
                        "color": "rgba(182, 208, 226, 0.45)",
                    },
                    {
                        "range": [80, 100],
                        "color": "rgba(91, 143, 185, 0.38)",
                    },
                ],
                "threshold": {
                    "line": {
                        "color": PALETTE["sunset_peach_deep"],
                        "width": 3,
                    },
                    "thickness": 0.8,
                    "value": next_target,
                },
            },
        )
    )

    fig.update_layout(
        paper_bgcolor=paper_bg,
        font=dict(
            family='"Source Sans Pro", "Segoe UI", sans-serif',
            color=font_color,
        ),
        height=360,
        margin=dict(l=35, r=35, t=60, b=20),
    )

    return fig


def build_weekly_improvement_chart(weekly_rows: list) -> go.Figure:
    by_week: dict = {}
    for w in weekly_rows:
        by_week.setdefault(w.week_start_date, []).append(float(w.self_rating))

    ordered_weeks = sorted(by_week.keys())
    week_labels = [wk.strftime("%d/%m/%Y") for wk in ordered_weeks]
    ratings = [round(sum(by_week[wk]) / len(by_week[wk]), 1) for wk in ordered_weeks]

    bar_colors = [
        PALETTE["powder_blue_deep"] if r >= 7.5 else PALETTE["sunset_peach_deep"]
        for r in ratings
    ]

    fig = go.Figure(
        go.Bar(
            x=week_labels,
            y=ratings,
            marker_color=bar_colors,
            text=[f"{r:.1f}/10" for r in ratings],
            textposition="outside",
            cliponaxis=False,
            name="Weekly Rating",
        )
    )

    paper_bg, plot_bg, font_color = _chart_theme()

    fig.update_layout(
        title=dict(
            text="<b>Weekly Improvement Trend</b>",
            x=0.5,
            xanchor="center",
            font=dict(family='"Poppins", "DM Sans", sans-serif', size=15, color=font_color),
        ),
        xaxis=dict(
            title="Week Starting",
            type="category",
            automargin=True,
            tickfont=dict(color=font_color),
            title_font=dict(color=font_color),
        ),
        yaxis=dict(
            range=[0, 11.5],
            title="Rating (1–10)",
            automargin=True,
            tickfont=dict(color=font_color),
            title_font=dict(color=font_color),
        ),
        paper_bgcolor=paper_bg,
        plot_bgcolor=plot_bg,
        font=dict(
            family='"Source Sans Pro", sans-serif',
            color=font_color,
        ),
        height=340,
        margin=dict(l=55, r=30, t=55, b=48),
        showlegend=False,
    )

    return fig


def build_attendance_comparison_chart(rows: list[dict]) -> go.Figure:
    df = pd.DataFrame(rows)
    if df.empty:
        return go.Figure()
    df = df.sort_values("attendance_pct", ascending=False)
    bar_colors = [
        PALETTE["sunset_peach_deep"] if pct < 75 else PALETTE["powder_blue_deep"]
        for pct in df["attendance_pct"]
    ]
    fig = go.Figure(
        go.Bar(
            x=df["athlete_name"],
            y=df["attendance_pct"],
            marker_color=bar_colors,
            text=[f"{pct:.1f}%" for pct in df["attendance_pct"]],
            textposition="outside",
            cliponaxis=False,
        )
    )
    fig.add_hline(
        y=75,
        line_dash="dash",
        line_color=PALETTE["sunset_peach_deep"],
        annotation_text="75% Target",
        annotation_position="top right",
        annotation_font_size=10,
    )
    paper_bg, plot_bg, font_color = _chart_theme()
    fig.update_layout(
        title=dict(
            text="<b>30-Day Attendance Rate by Athlete</b>",
            x=0.5,
            xanchor="center",
            font=dict(family='"Poppins", "DM Sans", sans-serif', size=15, color=font_color),
        ),
        xaxis=dict(
            title="Athlete",
            automargin=True,
            tickfont=dict(color=font_color),
            title_font=dict(color=font_color),
        ),
        yaxis=dict(
            range=[0, 114],
            title="Attendance (%)",
            automargin=True,
            tickfont=dict(color=font_color),
            title_font=dict(color=font_color),
        ),
        paper_bgcolor=paper_bg,
        plot_bgcolor=plot_bg,
        font=dict(family='"Source Sans Pro", sans-serif', color=font_color),
        height=320,
        margin=dict(l=45, r=20, t=52, b=45),
        showlegend=False,
    )
    return fig


def build_team_performance_trend_chart(scores_by_athlete: dict[str, list]) -> go.Figure:
    all_raw_months = sorted(
        {
            s.review_month
            for scores in scores_by_athlete.values()
            for s in scores
        }
    )
    x_labels = [format_review_month(m) for m in all_raw_months]
    y_labels = list(scores_by_athlete.keys())[::-1]

    z_matrix = []
    text_matrix = []
    for athlete_name in y_labels:
        score_map = {
            s.review_month: float(s.composite_score)
            for s in scores_by_athlete[athlete_name]
        }
        z_row = [score_map.get(m, None) for m in all_raw_months]
        text_row = [f"{v:.1f}" if v is not None else "—" for v in z_row]
        z_matrix.append(z_row)
        text_matrix.append(text_row)

    paper_bg, plot_bg, font_color = _chart_theme()

    fig = go.Figure(
        data=go.Heatmap(
            z=z_matrix,
            x=x_labels,
            y=y_labels,
            text=text_matrix,
            texttemplate="%{text}",
            textfont=dict(size=12, family='"Source Sans Pro", sans-serif'),
            colorscale=[
                [0.0, "#F4978E"],
                [0.64, "#F8AD9D"],
                [0.65, "#FFD6BA"],
                [0.79, "#BEE3F8"],
                [0.80, "#7DA2C7"],
                [1.0, "#3F6C99"],
            ],
            zmin=0,
            zmax=100,
            xgap=4,
            ygap=4,
            colorbar=dict(
                title=dict(text="Score", font=dict(color=font_color)),
                tickfont=dict(color=font_color),
            ),
            hovertemplate="%{y} (%{x}): <b>%{text} / 100</b><extra></extra>",
        )
    )

    fig.update_layout(
        title=dict(
            text="<b>Athletes Performance Trend</b>",
            x=0.5,
            xanchor="center",
            font=dict(family='"Poppins", "DM Sans", sans-serif', size=15, color=font_color),
        ),
        xaxis=dict(
            title="Review Month",
            side="bottom",
            automargin=True,
            tickfont=dict(color=font_color),
            title_font=dict(color=font_color),
        ),
        yaxis=dict(
            automargin=True,
            tickfont=dict(color=font_color),
        ),
        paper_bgcolor=paper_bg,
        plot_bgcolor=plot_bg,
        font=dict(
            family='"Source Sans Pro", sans-serif',
            color=font_color,
        ),
        height=340,
        margin=dict(l=110, r=20, t=55, b=55),
    )

    return fig
