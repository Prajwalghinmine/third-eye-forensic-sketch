"""Plain data objects shared between services and the UI."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from typing import Any

ROLES = ("admin", "officer")
RECORD_STATUSES = ("wanted", "under investigation", "arrested", "convicted", "released", "missing person")


@dataclass(frozen=True)
class User:
    id: int
    email: str
    full_name: str
    role: str
    is_active: bool
    last_login_at: str | None
    created_at: str

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "User":
        return cls(
            id=row["id"],
            email=row["email"],
            full_name=row["full_name"],
            role=row["role"],
            is_active=bool(row["is_active"]),
            last_login_at=row["last_login_at"],
            created_at=row["created_at"],
        )


@dataclass(frozen=True)
class Record:
    id: int
    record_code: str
    full_name: str
    alias: str | None
    gender: str | None
    age: int | None
    crime: str | None
    status: str
    description: str | None
    photo_path: str
    aws_face_id: str | None
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Record":
        return cls(**{name: row[name] for name in cls.__dataclass_fields__})


@dataclass
class MatchResult:
    """One candidate returned by a recognition engine."""

    record: Record
    score: float  # final similarity in [0, 1]
    engine: str  # "local" or "aws"
    breakdown: dict[str, Any] = field(default_factory=dict)

    @property
    def percent(self) -> float:
        return round(self.score * 100, 1)


@dataclass
class SearchOutcome:
    """Everything a search produced, including diagnostics for the UI."""

    engine: str
    matches: list[MatchResult]
    threshold: float
    face_detected: bool
    query_type: str  # "photo" or "sketch"
    message: str = ""
    elapsed_ms: float = 0.0

    @property
    def best(self) -> MatchResult | None:
        return self.matches[0] if self.matches else None

    @property
    def is_confident(self) -> bool:
        return self.best is not None and self.best.score >= self.threshold
