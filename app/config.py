
import logging
import os
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = (
        f"sqlite:///{(BASE_DIR / 'pulse.db').as_posix()}"
    )

    jwt_secret_key: str = "pulse-dev-secret-change-in-production-9f8a7b6c"
    jwt_algorithm: str = "HS256"
    jwt_expiration_minutes: int = 480

    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"

    langchain_tracing_v2: str = "true"
    langsmith_api_key: str = ""
    langsmith_project: str = "pulse-scholarship-platform"

    chroma_persist_dir: str = str(BASE_DIR / "chroma_data")
    embedding_model: str = "all-MiniLM-L6-v2"

    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()


def setup_logging() -> logging.Logger:
    settings = get_settings()

    log_directory = BASE_DIR / "logs"
    log_directory.mkdir(exist_ok=True)

    logging_level = getattr(
        logging,
        settings.log_level.upper(),
        logging.INFO
    )

    log_formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    application_logger = logging.getLogger("pulse")

    if not application_logger.handlers:
        application_logger.setLevel(logging_level)

        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging_level)
        console_handler.setFormatter(log_formatter)

        application_logger.addHandler(console_handler)

        file_handler = logging.FileHandler(
            log_directory / "pulse.log",
            encoding="utf-8"
        )
        file_handler.setLevel(logging_level)
        file_handler.setFormatter(log_formatter)

        application_logger.addHandler(file_handler)

    if settings.langsmith_api_key:
        os.environ["LANGCHAIN_TRACING_V2"] = settings.langchain_tracing_v2
        os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key
        os.environ["LANGCHAIN_API_KEY"] = settings.langsmith_api_key
        os.environ["LANGCHAIN_PROJECT"] = settings.langsmith_project

    return application_logger


logger = setup_logging()


def format_review_month(review_month: str) -> str:
    if "-" not in review_month:
        return review_month

    year, month = review_month.split("-", 1)

    return f"{month}/{year}"


def format_local_datetime(
    dt: datetime | None,
    include_seconds: bool = False
) -> str:

    if dt is None:
        return ""

    utc_datetime = (
        dt.replace(tzinfo=timezone.utc)
        if dt.tzinfo is None
        else dt
    )

    local_datetime = utc_datetime.astimezone()

    date_format = (
        "%d/%m/%Y %I:%M:%S %p"
        if include_seconds
        else "%d/%m/%Y %I:%M %p"
    )

    return local_datetime.strftime(date_format)


def split_grade_position_score(
    grade: str | None,
    withdrawn: bool = False,
) -> tuple[str, str]:
    if withdrawn:
        return "Withdrawn", "—"
    if not grade:
        return "Pending", "—"
    if "(" in grade and grade.endswith(")"):
        pos_part, score_part = grade.rsplit("(", 1)
        return pos_part.strip(), score_part[:-1].strip()
    return grade.strip(), "—"
