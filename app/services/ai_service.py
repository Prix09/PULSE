from typing import Any

from langsmith import traceable

from app.config import get_settings, logger
from app.services.vector_service import vector_service


def is_groq_configured() -> bool:
    api_key = get_settings().groq_api_key.strip()
    return bool(api_key) and not api_key.startswith("your-")


def is_langsmith_configured() -> bool:
    api_key = get_settings().langsmith_api_key.strip()
    return bool(api_key) and not api_key.startswith("your-")


def _run_groq_prompt(
    system_prompt: str,
    human_template: str,
    variables: dict[str, Any],
    temperature: float,
) -> str:
    """Run a LangChain prompt using the configured Groq chat model."""
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_groq import ChatGroq

    settings = get_settings()

    llm = ChatGroq(
        api_key=settings.groq_api_key,
        model=settings.groq_model,
        temperature=temperature,
    )

    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", system_prompt),
            ("human", human_template),
        ]
    )

    response = (prompt | llm).invoke(variables)
    return str(response.content)


@traceable(name="pulse_athlete_coaching_insight")
def generate_athlete_insight(
    athlete_id: int,
    athlete_name: str,
    sport: str,
    composite_score: float,
    breakdown: dict[str, float],
    attendance_rate: float,
    question: str = "What should I focus on this month to protect or improve my scholarship?",
) -> str:
    """Generate personalized coaching insights using Groq and athlete-specific RAG context."""
    rag_results = vector_service.search(
        query=question,
        athlete_id=athlete_id,
        n_results=3,
    )

    context_snippets = "\n".join(
        f"- {result['text']}" for result in rag_results
    ) or "No recent qualitative logs indexed."

    if not is_groq_configured():
        lowest_parameter = (
            min(breakdown.items(), key=lambda item: item[1])[0]
            if breakdown
            else "training_commitment"
        )

        score_status = "flagged (< 65)" if composite_score < 65 else "on track"

        return (
            f"**[Offline Coaching Summary — Set `GROQ_API_KEY` in `.env` for live Groq LLM]**\n\n"
            f"- **Athlete:** {athlete_name} ({sport})\n"
            f"- **Current Composite Score:** {composite_score:.1f}/100 ({score_status})\n"
            f"- **30-Day Attendance Rate:** {attendance_rate:.1f}%\n"
            f"- **Priority Focus Area:** `{lowest_parameter.replace('_', ' ').title()}`\n"
            f"- **Recent Context:** {context_snippets}"
        )

    try:
        return _run_groq_prompt(
            system_prompt=(
                "You are PULSE AI, an encouraging, data-driven youth sports scholarship mentor. "
                "Give concise, actionable advice based on the athlete's 6-parameter score breakdown, "
                "attendance rate, and recent coach/athlete notes."
            ),
            human_template=(
                "Athlete: {athlete_name} ({sport})\n"
                "Composite Score: {composite_score}/100\n"
                "30-Day Attendance: {attendance_rate}%\n"
                "Weighted Breakdown: {breakdown}\n"
                "Recent Notes:\n{context}\n\n"
                "Question: {question}"
            ),
            variables={
                "athlete_name": athlete_name,
                "sport": sport,
                "composite_score": composite_score,
                "attendance_rate": attendance_rate,
                "breakdown": breakdown,
                "context": context_snippets,
                "question": question,
            },
            temperature=0.3,
        )

    except Exception as exc:
        logger.error("Groq AI insight generation failed: %s", exc)
        return f"Unable to reach Groq API right now ({exc}). Please check your `GROQ_API_KEY`."


@traceable(name="pulse_committee_governance_brief")
def generate_committee_brief(
    review_month: str,
    rows: list[dict[str, Any]],
) -> str:
    """Generate an executive monthly governance brief for the scholarship committee."""
    flagged_athletes = [
        row for row in rows if row.get("is_flagged")
    ]

    average_score = (
        round(
            sum(row.get("composite_score", 0.0) for row in rows) / len(rows),
            1,
        )
        if rows
        else 0.0
    )

    if not is_groq_configured():
        flagged_summary = "\n".join(
            f"- **{row['athlete_name']}** ({row['sport']}): "
            f"**{row['composite_score']:.1f}** -> {row['recommended_category']}"
            for row in flagged_athletes
        ) or "- No athletes flagged below 65.0 this month."

        return (
            f"**[Offline Governance Brief — Set `GROQ_API_KEY` in `.env` for live Groq LLM]**\n\n"
            f"- **Review Month:** {review_month}\n"
            f"- **Athletes Reviewed:** {len(rows)} | **Cohort Average:** {average_score}\n"
            f"- **Flagged Athletes (< 65.0):** {len(flagged_athletes)}\n\n"
            f"### Flagged Watchlist\n{flagged_summary}"
        )

    try:
        athlete_summary = "\n".join(
            f"- {row['athlete_name']} ({row['sport']}): "
            f"score={row['composite_score']:.1f}, "
            f"flagged={row['is_flagged']}, tier={row['recommended_category']}"
            for row in rows
        )

        return _run_groq_prompt(
            system_prompt=(
                "You are PULSE Governance Copilot for a youth sports scholarship committee. "
                "Summarize the monthly cohort health, highlight athletes flagged below 65, "
                "and suggest structured 60-90 day improvement or formal review actions."
            ),
            human_template=(
                "Review Month: {review_month}\n"
                "Cohort Average: {avg_score}\n"
                "Athlete Summary:\n{summary_table}"
            ),
            variables={
                "review_month": review_month,
                "avg_score": average_score,
                "summary_table": athlete_summary,
            },
            temperature=0.2,
        )

    except Exception as exc:
        logger.error("Groq committee brief failed: %s", exc)
        return f"Unable to generate Groq committee brief ({exc})."