"""Orchestrates a suspect search across the local engine and AWS Rekognition."""

from __future__ import annotations

from pathlib import Path

from third_eye.config import get_settings
from third_eye.logging_setup import get_logger
from third_eye.models import MatchResult, SearchOutcome, User
from third_eye.services import record_service
from third_eye.services.audit import record_event
from third_eye.vision.imaging import decode_image, encode_jpeg, limit_size
from third_eye.vision.matcher import LocalRecognitionEngine

log = get_logger("recognition")

ENGINE_LOCAL = "local"
ENGINE_AWS = "aws"


def available_engines() -> list[str]:
    engines = [ENGINE_LOCAL]
    if get_settings().aws_enabled:
        engines.append(ENGINE_AWS)
    return engines


def _search_local(image, top_k: int, threshold: float, db_path: Path | None) -> SearchOutcome:
    return LocalRecognitionEngine().search(image, record_service.gallery(db_path), top_k, threshold)


def _search_aws(image, top_k: int, db_path: Path | None) -> SearchOutcome:
    from third_eye.cloud.aws_rekognition import AwsError, get_aws_service

    settings = get_settings()
    try:
        result = get_aws_service().search(encode_jpeg(limit_size(image, 1600)), max_faces=top_k)
    except AwsError as exc:
        return SearchOutcome(ENGINE_AWS, [], settings.aws_match_threshold / 100, False, "unknown",
                             message=str(exc))
    matches = []
    for match in result.matches:
        record = record_service.get_record_by_code(match.record_code, db_path)
        if record is None:
            log.warning("Rekognition returned unknown record %s (stale index?)", match.record_code)
            continue
        matches.append(MatchResult(record=record, score=match.similarity / 100, engine=ENGINE_AWS,
                                   breakdown={"rekognition_similarity": match.similarity, "face_id": match.face_id}))
    return SearchOutcome(ENGINE_AWS, matches, settings.aws_match_threshold / 100, result.face_detected,
                         "unknown", message=result.message, elapsed_ms=result.elapsed_ms)


def search(image_bytes: bytes, engines: list[str], actor: User | None = None, source: str = "upload",
           db_path: Path | None = None) -> dict[str, SearchOutcome]:
    """Run the requested engines on one query image and audit the search."""
    settings = get_settings()
    image = decode_image(image_bytes)
    outcomes: dict[str, SearchOutcome] = {}
    if ENGINE_LOCAL in engines:
        outcomes[ENGINE_LOCAL] = _search_local(image, settings.top_k, settings.match_threshold, db_path)
    if ENGINE_AWS in engines and settings.aws_enabled:
        outcomes[ENGINE_AWS] = _search_aws(image, settings.top_k, db_path)
    summary = "; ".join(
        f"{name}: {o.best.record.record_code} {o.best.percent}%" if o.best else f"{name}: no candidates"
        for name, o in outcomes.items()
    )
    record_event("search.run", f"source={source}; {summary}", actor, db_path=db_path)
    return outcomes
