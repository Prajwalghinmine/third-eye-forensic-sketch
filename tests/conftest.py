"""Test configuration: isolated data directory, integrations switched off."""

from __future__ import annotations

import io
import os
import shutil
import sys
import tempfile
from pathlib import Path

# Must run before any third_eye import (settings are cached on first use).
_DATA = Path(tempfile.mkdtemp(prefix="third_eye_tests_"))
os.environ.update({
    "THIRD_EYE_DATA_DIR": str(_DATA),
    "ENABLE_AWS": "false",
    "SMTP_HOST": "",
    "SMTP_SENDER": "",
    "SMTP_USER": "",
    "HF_API_KEY": "",
    "S3_BUCKET_NAME": "test-bucket",
    "REKOGNITION_COLLECTION_ID": "test-collection",
    "AWS_REGION": "ap-south-1",
    "AWS_ACCESS_KEY_ID": "testing",
    "AWS_SECRET_ACCESS_KEY": "testing",
})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from third_eye.config import get_settings  # noqa: E402
from third_eye.db import init_db  # noqa: E402
from third_eye.vision.composer import add_or_replace, render  # noqa: E402

FACE_A = ["head/03", "eyes/04", "eyebrows/02", "nose/05", "lips/03", "hair/07", "ears/01", "ears/02"]
FACE_B = ["head/01", "eyes/01", "eyebrows/05", "nose/01", "lips/08", "facial_hair/09", "hair/02"]
FACE_C = ["head/05", "eyes/09", "eyebrows/09", "nose/08", "lips/01", "hair/11"]


def composite(assets: list[str], dx: float = 0.0):
    layers = []
    for asset in assets:
        layers, _ = add_or_replace(layers, asset)
    for layer in layers:
        layer.x += dx
    return render(layers)


def png_bytes(image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture()
def fresh_db():
    """A brand-new empty database (and record folder) for each test."""
    settings = get_settings()
    for suffix in ("", "-wal", "-shm"):
        Path(str(settings.db_path) + suffix).unlink(missing_ok=True)
    shutil.rmtree(settings.records_dir, ignore_errors=True)
    settings.records_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    yield settings


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_DATA, ignore_errors=True)
