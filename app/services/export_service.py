from io import BytesIO
from datetime import datetime, timezone

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from app.config import format_local_datetime, format_review_month


def _risk_label(row: dict) -> str:
    if row.get("is_flagged"):
        return "CRITICAL (<65)"

    if row.get("is_early_warning"):
        return "EARLY WARNING"

    return "OK"


def generate_committee_excel_report(
    review_month: str,
    rows: list[dict],
) -> bytes:
    """Generate a formatted Excel report for the monthly committee review."""
    workbook = openpyxl.Workbook()
    worksheet = workbook.active
    worksheet.title = f"PULSE_{review_month}"

    teal_fill = PatternFill(
        start_color="3F6D96",
        end_color="3F6D96",
        fill_type="solid",
    )
    ivory_fill = PatternFill(
        start_color="F6F4FB",
        end_color="F6F4FB",
        fill_type="solid",
    )
    coral_fill = PatternFill(
        start_color="FFE7DE",
        end_color="FFE7DE",
        fill_type="solid",
    )

    header_font = Font(
        name="Calibri",
        size=11,
        bold=True,
        color="FFFFFF",
    )
    title_font = Font(
        name="Calibri",
        size=15,
        bold=True,
        color="3F6D96",
    )

    month_label = format_review_month(review_month)

    worksheet["A1"] = (
        f"PULSE Sports Scholarship Governance Report — {month_label}"
    )
    worksheet["A1"].font = title_font

    worksheet["A2"] = (
        f"Generated: {format_local_datetime(datetime.now(timezone.utc))}"
    )

    headers = [
        "Athlete",
        "Sport",
        "Age Group",
        "Sporting Perf (25%)",
        "Commitment (20%)",
        "Competition (15%)",
        "Discipline (15%)",
        "Eligibility (15%)",
        "Potential (10%)",
        "Composite Score",
        "Risk Flag",
        "Recommended Tier",
        "Committee Decision",
        "Decision Reason",
    ]

    header_row = 4

    for column_index, header in enumerate(headers, start=1):
        cell = worksheet.cell(
            row=header_row,
            column=column_index,
            value=header,
        )
        cell.fill = teal_fill
        cell.font = header_font
        cell.alignment = Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=True,
        )

    for row_index, row in enumerate(rows, start=header_row + 1):
        row_values = [
            row.get("athlete_name", ""),
            row.get("sport", ""),
            row.get("age_group", ""),
            row.get("sporting_performance", 0.0),
            row.get("training_commitment", 0.0),
            row.get("competition_participation", 0.0),
            row.get("discipline_accountability", 0.0),
            row.get("scholarship_eligibility", 0.0),
            row.get("development_potential", 0.0),
            row.get("composite_score", 0.0),
            _risk_label(row),
            row.get("recommended_category", ""),
            row.get("decision_category", "Pending"),
            row.get("decision_reason", ""),
        ]

        is_flagged = bool(row.get("is_flagged"))

        for column_index, value in enumerate(row_values, start=1):
            cell = worksheet.cell(
                row=row_index,
                column=column_index,
                value=value,
            )
            cell.fill = coral_fill if is_flagged else ivory_fill
            cell.alignment = Alignment(
                vertical="center",
                wrap_text=True,
            )

    for column in worksheet.columns:
        column_letter = column[0].column_letter

        maximum_length = max(
            (len(str(cell.value or "")) for cell in column),
            default=12,
        )

        worksheet.column_dimensions[column_letter].width = min(
            max(maximum_length + 4, 14),
            38,
        )

    output_buffer = BytesIO()
    workbook.save(output_buffer)

    return output_buffer.getvalue()