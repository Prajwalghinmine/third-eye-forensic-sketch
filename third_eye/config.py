"""Application settings, loaded once from environment variables and the `.env` file.

Every tunable value of the system lives here so that behaviour can be changed
without touching code. Secrets (AWS keys, Hugging Face token, SMTP password)
are only ever read from the environment and are never written to logs.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Immutable runtime configuration."""

    app_name: str
    app_version: str

    # --- Paths ---
    root_dir: Path
    data_dir: Path
    db_path: Path
    records_dir: Path
    sketches_dir: Path
    logs_dir: Path
    elements_dir: Path
    models_dir: Path
    logo_path: Path
    favicon_path: Path

    # --- Recognition ---
    match_threshold: float
    top_k: int

    # --- Authentication ---
    otp_ttl_seconds: int
    otp_max_attempts: int
    max_failed_logins: int
    lockout_minutes: int
    session_timeout_minutes: int

    # --- E-mail (OTP delivery) ---
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    smtp_sender: str
    smtp_use_tls: bool

    # --- AWS (S3 + Rekognition) ---
    aws_enabled: bool
    aws_region: str
    s3_bucket: str
    rekognition_collection: str
    aws_match_threshold: float

    # --- Hugging Face (text-to-sketch) ---
    hf_token: str
    hf_model: str

    @property
    def smtp_configured(self) -> bool:
        """True when real e-mail delivery of OTP codes is possible."""
        return bool(self.smtp_host and self.smtp_sender)

    @property
    def hf_configured(self) -> bool:
        return bool(self.hf_token)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Build the settings object once per process."""
    data_dir = Path(os.getenv("THIRD_EYE_DATA_DIR", ROOT_DIR / "data"))
    settings = Settings(
        app_name="Third Eye",
        app_version="3.0.0",
        root_dir=ROOT_DIR,
        data_dir=data_dir,
        db_path=data_dir / "third_eye.db",
        records_dir=data_dir / "records",
        sketches_dir=data_dir / "sketches",
        logs_dir=data_dir / "logs",
        elements_dir=ROOT_DIR / "assets" / "elements",
        models_dir=ROOT_DIR / "assets" / "models",
        logo_path=ROOT_DIR / "assets" / "logo.jpg",
        favicon_path=ROOT_DIR / "assets" / "favicon.png",
        match_threshold=_env_float("MATCH_THRESHOLD", 0.65),
        top_k=_env_int("MATCH_TOP_K", 5),
        otp_ttl_seconds=_env_int("OTP_TTL_SECONDS", 300),
        otp_max_attempts=_env_int("OTP_MAX_ATTEMPTS", 5),
        max_failed_logins=_env_int("MAX_FAILED_LOGINS", 5),
        lockout_minutes=_env_int("LOCKOUT_MINUTES", 15),
        session_timeout_minutes=_env_int("SESSION_TIMEOUT_MINUTES", 30),
        smtp_host=os.getenv("SMTP_HOST", ""),
        smtp_port=_env_int("SMTP_PORT", 587),
        smtp_user=os.getenv("SMTP_USER", ""),
        smtp_password=os.getenv("SMTP_PASSWORD", ""),
        smtp_sender=os.getenv("SMTP_SENDER", os.getenv("SMTP_USER", "")),
        smtp_use_tls=_env_bool("SMTP_USE_TLS", True),
        aws_enabled=_env_bool("ENABLE_AWS", False),
        aws_region=os.getenv("AWS_REGION", "ap-south-1"),
        s3_bucket=os.getenv("S3_BUCKET_NAME", ""),
        rekognition_collection=os.getenv("REKOGNITION_COLLECTION_ID", "third_eye_face_collection"),
        aws_match_threshold=_env_float("AWS_MATCH_THRESHOLD", 50.0),
        hf_token=os.getenv("HF_API_KEY", os.getenv("HF_TOKEN", "")),
        hf_model=os.getenv("HF_MODEL", "black-forest-labs/FLUX.1-schnell"),
    )
    for directory in (settings.data_dir, settings.records_dir, settings.sketches_dir, settings.logs_dir):
        directory.mkdir(parents=True, exist_ok=True)
    return settings
