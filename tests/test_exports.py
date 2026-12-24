"""Tests for openpyxl Excel governance report export."""

from io import BytesIO
import openpyxl

from app.services.export_service import generate_committee_excel_report


def test_generate_excel_report():
    sample_rows = [
        {
            "athlete_name": "Maya Lin",
            "sport": "Track & Field",
            "age_group": "U18",
            "sporting_performance": 89,
            "training_commitment": 86,
            "competition_participation": 84,
            "discipline_accountability": 88,
            "scholarship_eligibility": 92,
            "development_potential": 85,
            "composite_score": 87.5,
            "is_flagged": False,
            "recommended_category": "Continue Scholarship",
            "decision_category": "Continue Scholarship",
            "decision_reason": "Strong performance",
        },
        {
            "athlete_name": "Noah Bennett",
            "sport": "Basketball",
            "age_group": "U18",
            "sporting_performance": 44,
            "training_commitment": 40,
            "competition_participation": 48,
            "discipline_accountability": 42,
            "scholarship_eligibility": 55,
            "development_potential": 50,
            "composite_score": 45.8,
            "is_flagged": True,
            "recommended_category": "Scholarship Review (formal committee assessment)",
            "decision_category": "Pending",
            "decision_reason": "",
        },
    ]

    xlsx_bytes = generate_committee_excel_report("2026-12", sample_rows)
    wb = openpyxl.load_workbook(BytesIO(xlsx_bytes))
    ws = wb.active
    assert ws["A5"].value == "Maya Lin"
    assert ws["K6"].value == "CRITICAL (<65)"
