"""Amazon Web Services integration: S3 storage + Rekognition face search.

How it maps to the project report (sections 4.1 and 5.5-5.6, "centralized
computing on AWS"):

* Each criminal record photo is uploaded to S3 at `records/<record_code>.jpg`.
* Rekognition `IndexFaces` extracts the face and stores its feature vector in a
  *collection*; `ExternalImageId` is set to the record code so matches can be
  mapped back to our database.
* `SearchFacesByImage` sends the query sketch/photo bytes and returns the most
  similar indexed faces with a similarity percentage.

Credentials are read by boto3 from the standard places (environment
variables AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY, ~/.aws/credentials, or an
IAM role when deployed on EC2). Minimum IAM permissions are listed in README.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from third_eye.config import get_settings
from third_eye.logging_setup import get_logger

log = get_logger("cloud.aws")

S3_PREFIX = "records/"


class AwsError(RuntimeError):
    """AWS call failed; message is safe to show to an operator."""


@dataclass(frozen=True)
class AwsMatch:
    record_code: str
    similarity: float  # 0-100 as returned by Rekognition
    face_id: str


@dataclass(frozen=True)
class AwsSearchResult:
    matches: list[AwsMatch]
    face_detected: bool
    message: str
    elapsed_ms: float


def _explain(exc: Exception) -> str:
    if isinstance(exc, ClientError):
        code = exc.response.get("Error", {}).get("Code", "Unknown")
        hints = {
            "AccessDeniedException": "The IAM user lacks permission for this Rekognition action.",
            "AccessDenied": "The IAM user lacks permission for this S3 action.",
            "UnrecognizedClientException": "AWS rejected the access key. Check AWS credentials.",
            "InvalidSignatureException": "AWS rejected the secret key. Check AWS credentials.",
            "ResourceNotFoundException": "The Rekognition collection does not exist yet - run 'Create collection'.",
            "NoSuchBucket": "The S3 bucket does not exist or is in another region.",
        }
        return f"{code}: {hints.get(code, exc.response.get('Error', {}).get('Message', str(exc)))}"
    return str(exc)


class AwsFaceService:
    """Thin, testable wrapper around the S3 and Rekognition clients."""

    def __init__(self, s3_client: Any = None, rekognition_client: Any = None) -> None:
        settings = get_settings()
        self.bucket = settings.s3_bucket
        self.collection = settings.rekognition_collection
        self.threshold = settings.aws_match_threshold
        config = Config(region_name=settings.aws_region, retries={"max_attempts": 3, "mode": "standard"},
                        connect_timeout=10, read_timeout=30)
        self.s3 = s3_client or boto3.client("s3", config=config)
        self.rekognition = rekognition_client or boto3.client("rekognition", config=config)

    # ------------------------------------------------------------------ setup / status
    def ensure_collection(self) -> str:
        try:
            self.rekognition.create_collection(CollectionId=self.collection)
            log.info("Created Rekognition collection %s", self.collection)
            return f"Collection '{self.collection}' created."
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ResourceAlreadyExistsException":
                return f"Collection '{self.collection}' already exists."
            raise AwsError(_explain(exc)) from exc
        except BotoCoreError as exc:
            raise AwsError(_explain(exc)) from exc

    def status(self) -> dict[str, Any]:
        """Connectivity check used by the admin System page."""
        info: dict[str, Any] = {"bucket": self.bucket, "collection": self.collection}
        try:
            self.s3.head_bucket(Bucket=self.bucket)
            info["s3"] = "reachable"
        except (ClientError, BotoCoreError) as exc:
            info["s3"] = _explain(exc)
        try:
            described = self.rekognition.describe_collection(CollectionId=self.collection)
            info["rekognition"] = "reachable"
            info["indexed_faces"] = described.get("FaceCount", 0)
        except (ClientError, BotoCoreError) as exc:
            info["rekognition"] = _explain(exc)
        return info

    # ------------------------------------------------------------------ indexing
    def index_record(self, record_code: str, jpeg_bytes: bytes) -> str:
        """Upload the photo to S3 and index its face. Returns the Rekognition FaceId."""
        key = f"{S3_PREFIX}{record_code}.jpg"
        try:
            self.s3.put_object(Bucket=self.bucket, Key=key, Body=jpeg_bytes, ContentType="image/jpeg",
                               ServerSideEncryption="AES256")
            response = self.rekognition.index_faces(
                CollectionId=self.collection,
                Image={"S3Object": {"Bucket": self.bucket, "Name": key}},
                ExternalImageId=record_code,
                MaxFaces=1,
                QualityFilter="AUTO",
                DetectionAttributes=["DEFAULT"],
            )
        except (ClientError, BotoCoreError) as exc:
            raise AwsError(_explain(exc)) from exc
        records = response.get("FaceRecords", [])
        if not records:
            raise AwsError("Rekognition could not find a usable face in this photo.")
        face_id = records[0]["Face"]["FaceId"]
        log.info("Indexed %s in Rekognition as %s", record_code, face_id)
        return face_id

    def remove_record(self, record_code: str, face_id: str | None) -> None:
        try:
            if face_id:
                self.rekognition.delete_faces(CollectionId=self.collection, FaceIds=[face_id])
            self.s3.delete_object(Bucket=self.bucket, Key=f"{S3_PREFIX}{record_code}.jpg")
        except (ClientError, BotoCoreError) as exc:
            raise AwsError(_explain(exc)) from exc

    # ------------------------------------------------------------------ search
    def search(self, jpeg_bytes: bytes, max_faces: int = 5) -> AwsSearchResult:
        started = time.perf_counter()
        try:
            response = self.rekognition.search_faces_by_image(
                CollectionId=self.collection,
                Image={"Bytes": jpeg_bytes},
                MaxFaces=max_faces,
                FaceMatchThreshold=self.threshold,
                QualityFilter="NONE",  # sketches would otherwise be filtered out as "low quality"
            )
        except ClientError as exc:
            elapsed = (time.perf_counter() - started) * 1000
            if exc.response["Error"]["Code"] == "InvalidParameterException":
                return AwsSearchResult([], False, "AWS Rekognition did not detect a face in the query image. "
                                       "This is common for composite or line sketches.", elapsed)
            raise AwsError(_explain(exc)) from exc
        except BotoCoreError as exc:
            raise AwsError(_explain(exc)) from exc
        matches = [
            AwsMatch(record_code=m["Face"].get("ExternalImageId", ""), similarity=float(m["Similarity"]),
                     face_id=m["Face"]["FaceId"])
            for m in response.get("FaceMatches", [])
        ]
        elapsed = (time.perf_counter() - started) * 1000
        message = "" if matches else f"No indexed face exceeded the {self.threshold:.0f}% similarity threshold."
        return AwsSearchResult(matches, True, message, elapsed)


@lru_cache(maxsize=1)
def get_aws_service() -> AwsFaceService:
    settings = get_settings()
    if not settings.aws_enabled:
        raise AwsError("AWS integration is disabled. Set ENABLE_AWS=true in .env.")
    if not settings.s3_bucket:
        raise AwsError("S3_BUCKET_NAME is not configured.")
    return AwsFaceService()
