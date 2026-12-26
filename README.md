# PULSE — Sports Scholarship Tracking & Governance Platform

PULSE is a centralized youth sports scholarship tracking, athlete development, and monthly governance platform built with **Streamlit**, **SQLAlchemy + SQLite**, **PyJWT + bcrypt + Custom RBAC**, **ChromaDB + Sentence Transformers**, **LangChain + Groq + LangSmith**, **Plotly**, **ReportLab**, and **openpyxl**.

---

## Core Features

### 1. Role-Based Portals (4 Roles)
- **Athlete Portal:**
  - **Attendance Calendar:** View the 28-day attendance heatmap, log daily attendance (marked as *Pending Coach Approval* until confirmed), raise attendance issues when a date was missed or unconfirmed, and submit *Athlete's Side* context notes.
  - **Score & Evidence:** Inspect the current composite score, 30-day attendance/hours, Points Earned vs. Points Possible chart, Scholarship Milestone gauge, monthly trend chart, and parameter-level evidence.
  - **Tournaments:** View committee-scheduled tournaments, pick a field/event to join, or withdraw with a reason.
  - **Weekly Progress:** Submit weekly progress check-ins using a custom week date-range calendar.
  - **Timeline & Plan:** Review the unified development timeline and improvement plan goals.
  - **AI Mentor:** Ask personalized questions grounded in training logs and feedback.
- **Coach Portal:**
  - **Daily Attendance (Default Page):** View the assigned athlete roster, inspect attendance history & day counts (`Present`, `Late`, `Excused`, `Absent`), confirm athlete-submitted attendance, and log/update daily attendance.
  - **Monthly 6-Parameter Scoring & Weekly Feedback:** Switch between Monthly 6-Parameter Scoring and Weekly Coach Feedback via the *Evaluation Type* dropdown.
  - **Tournaments:** View participating athletes assigned to the coach and submit tournament scores/outcomes and feedback (automatically synced to committee & parent views).
  - **Improvement Plan Tracker & Intelligence Timeline:** Create/update 60–90 day improvement plans and inspect AI-assisted timelines.
  - **Add Athlete:** Register new athletes under the coach (submitted with `is_active = False` for Committee approval).
- **Committee Portal:**
  - **Governance Overview:** View cohort KPIs (`Number of Athletes`, `Number of Coaches`, `Critical Flagged`, `Early Warning`, `Pending Decisions`), Pre-Meeting Watchlist, Committee Cohort Table, and Cohort Composite Scores chart.
  - **Decision Record:** Record official monthly scholarship decisions with timestamped rationale.
  - **Plan Tracker:** Track active improvement plans across the cohort.
  - **Tournament:** Schedule tournaments with multiple comma-separated fields/events and view all participants, statuses (Joined/Withdrawn), grades, and coach remarks.
  - **User Management, AI Governance Brief & Exports:** Manage users, generate AI briefs, and export Excel/PDF reports.
- **Parent / Guardian Portal:**
  - **Review Month Selector:** Choose any review month in the sidebar to inspect scores, charts, and coach summaries.
  - **Attendance by Month:** Collapsible *Attendance Details by Month* dropdown with monthly Present/Late/Excused/Absent counts and log table, plus the 28-day heatmap.
  - **Tournament Participation & Outcomes:** Track scheduled tournaments, whether their child joined or withdrew, and coach grades/reviews.

### 2. Notifications & Theme Controls
- Located at the bottom of the sidebar as compact symbol buttons across all portals:
  - **🔔 Notifications:** Popover showing tournament updates, *Athlete's Side* context notes, committee notices, missing data alerts, and (for Committee) pending coach-added athlete approvals with Approve/Reject actions.
  - **🌙 / ☀️ Theme Toggle:** Switch between Light and Dark mode.
  - **⏻ Sign Out:** Sign out of the current session.

### 3. Weighted 6-Parameter Scoring Model & Thresholds
| Parameter | Weight |
| :--- | :---: |
| Sporting Performance & Improvement | 25% |
| Training Commitment & Consistency | 20% |
| Competition Participation & Results | 15% |
| Discipline & Accountability | 15% |
| Scholarship Eligibility & Compliance | 15% |
| Development & Future Potential | 10% |

- `> 80`: **Continue Scholarship**
- `65 – 80`: **Continue with Development Plan**
- `50 – 65`: **Conditional Continuation (60–90 day improvement plan)** *(Flagged < 65)*
- `< 50`: **Scholarship Review (formal committee assessment)** *(Flagged < 65)*

---

## Accounts & Credentials

### Default Seeded Demo Accounts
All seeded demo accounts in `app/seed.py` use the password **`pulse123`**:

| Role | Name | Email | Password |
| :--- | :--- | :--- | :--- |
| **Committee** | Dr. Marcus Sterling (Committee Chair) | `committee@pulse.org` | `pulse123` |
| **Coach** | Coach Elena Vance | `coach@pulse.org` | `pulse123` |
| **Athlete** | Maya Lin | `athlete@pulse.org` | `pulse123` |
| **Athlete** | Liam Okafor | `liam@pulse.org` | `pulse123` |
| **Athlete** | Sofia Alvarez | `sofia@pulse.org` | `pulse123` |
| **Athlete** | Noah Bennett | `noah@pulse.org` | `pulse123` |
| **Athlete** | Zara Patel | `zara@pulse.org` | `pulse123` |
| **Parent** | Priya Lin (Parent) | `parent.maya@pulse.org` | `pulse123` |
| **Parent** | David Okafor (Parent) | `parent.liam@pulse.org` | `pulse123` |

### Additional Accounts Currently in `pulse.db`
These accounts were registered directly in the database (their passwords are stored as bcrypt hashes and match whatever password was entered at registration):

| Role | Name | Email |
| :--- | :--- | :--- |
| **Coach** | Ramesh Khan | `rammy@org.in` |
| **Coach** | Jordan Mehra | `jordan@org.in` |
| **Coach** | Priyanshu Ray | `priyanshu@org.in` |
| **Athlete** | Priya Mishra | `prix@org.in` |
| **Athlete** | Simran Kaur | `simran@org.in` |
| **Athlete** | Maxium Ray | `maxx@org.in` |
| **Athlete** | Shivam | `shivam@org.in` |
| **Athlete** | Bhavna | `bhavna@org.in` |
| **Parent** | Mr. Supreme | `supreme@org.in` |

---

## Project Structure

```text
PULSE/
├── streamlit_app.py              # Entry point, landing page, login/registration, sidebar controls
├── pulse.db                      # SQLite database
├── app/
│   ├── auth.py                   # JWT & bcrypt authentication + RBAC permissions
│   ├── config.py                 # App settings, environment config, date formatting
│   ├── database.py               # SQLAlchemy engine & session management
│   ├── models.py                 # ORM models (User, AthleteProfile, MonthlyScore, Tournament, etc.)
│   ├── schemas.py                # Pydantic validation schemas
│   ├── scoring.py                # Weighted scoring, early warning & missing data alert logic
│   ├── seed.py                   # Initial demo dataset seeder
│   ├── services/
│   │   ├── ai_service.py         # Groq/LangChain mentor & governance brief generation
│   │   ├── export_service.py     # Excel/PDF governance report generation
│   │   ├── intelligence_service.py
│   │   ├── user_service.py       # User creation & role directory queries
│   │   └── vector_service.py     # ChromaDB semantic search indexing
│   └── ui/
│       ├── charts.py             # Plotly charts & attendance heatmap
│       ├── styles.py             # Light/dark glassmorphism theme & table helpers
│       ├── views_athlete.py      # Athlete portal
│       ├── views_coach.py        # Coach portal
│       ├── views_committee.py    # Committee portal
│       └── views_parent.py       # Parent / Guardian portal
└── tests/                        # Pytest test suite (20 tests)
```

---

## Quick Start

1. **Configure `.env` (optional for Groq/LangSmith AI features):**
   Update `GROQ_API_KEY` and `LANGSMITH_API_KEY` in `.env`.
2. **Run the Streamlit app:**
   ```powershell
   venv\Scripts\python.exe -m streamlit run streamlit_app.py
   ```
   Open the link in your browser.
   ```
Deployed :- https://tmuodvaw9ntcxdqurgte2r.streamlit.app/
