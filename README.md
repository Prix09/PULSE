# PULSE — Sports Scholarship Tracking Platform

Centralized youth sports scholarship tracking and automated monthly governance platform built with **Streamlit**, **SQLAlchemy + SQLite**, **PyJWT + bcrypt + Custom RBAC**, **ChromaDB + Sentence Transformers**, **LangChain + Groq + LangSmith**, **Plotly**, **ReportLab**, and **openpyxl**.

## Key Features
- **Role-Based Access Control (4 Roles):**
  - **Athlete:** Log daily attendance & weekly progress; view real-time 6-parameter score breakdown & AI Mentor.
  - **Coach:** Submit weekly feedback and monthly 6-parameter evaluations.
  - **Committee:** Review auto-calculated scores, inspect athletes auto-flagged below **65.0**, record official monthly decisions with timestamp & reason, and export PDF/Excel governance reports.
  - **Parent / Guardian:** Read-only view of their child's scholarship status and decisions.
- **Weighted 6-Parameter Scoring Model:**
  - Sporting Performance & Improvement (`25%`)
  - Training Commitment & Consistency (`20%`)
  - Competition Participation & Results (`15%`)
  - Discipline & Accountability (`15%`)
  - Scholarship Eligibility & Compliance (`15%`)
  - Development & Future Potential (`10%`)
- **Automated Thresholds:**
  - `> 80`: Continue Scholarship
  - `65–80`: Continue with Development Plan
  - `50–65`: Conditional Continuation (60–90 day improvement plan) *(Flagged < 65)*
  - `< 50`: Scholarship Review (formal committee assessment) *(Flagged < 65)*

## Quick Start

1. **Configure `.env` (optional for Groq/LangSmith AI features):**
   Update `GROQ_API_KEY` and `LANGSMITH_API_KEY` in `.env`.
2. **Run the Streamlit app (auto-initializes `pulse.db`):**
   ```powershell
   .\.venv\Scripts\streamlit.exe run streamlit_app.py
   ```
3. **Run tests:**
   ```powershell
   .\.venv\Scripts\pytest.exe -v
   ```
