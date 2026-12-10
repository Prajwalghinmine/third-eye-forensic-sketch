"""Local (offline) sketch/photo recognition engine.

Pipeline
--------
Enrolment (once per criminal record photo):
    photo --YuNet--> landmarks --alignCrop--> 112x112 face
          --SFace--> deep_photo embedding
    photo --sketchify--> pencil version --alignCrop--> sketch face
          --SFace--> deep_sketch embedding,  --HOG/LBP--> shape/texture vectors

Query (a sketch, or a photo):
    detect + align (or fallback crop) -> SFace embedding + HOG + LBP in the
    sketch domain, then compare with every enrolled record.

Score fusion
------------
Each raw cosine similarity is mapped to [0, 1] with a linear calibration
(`_CALIBRATION`), then combined with weights that depend on whether the face
could be aligned. Deep embeddings are the most reliable signal when landmarks
are found; when they are not (sparse composite sketches) the shape descriptor
carries more weight. The constants are tunable and are measured by
`scripts/evaluate.py` - they are *not* claims of accuracy.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Iterable

import numpy as np

from third_eye.logging_setup import get_logger
from third_eye.models import MatchResult, Record, SearchOutcome
from third_eye.vision.descriptors import cosine, hog_descriptor, lbp_descriptor
from third_eye.vision.face_engine import FaceEngine, get_face_engine
from third_eye.vision.imaging import is_sketch_like, limit_size, sketchify

log = get_logger("vision.matcher")

# raw cosine value that maps to 0 and to 1 for each signal
_CALIBRATION = {"deep": (0.10, 0.60), "hog": (0.45, 0.85), "lbp": (0.55, 0.90)}
_WEIGHTS_ALIGNED = {"deep": 0.55, "hog": 0.30, "lbp": 0.15}
_WEIGHTS_UNALIGNED = {"deep": 0.30, "hog": 0.45, "lbp": 0.25}


def _calibrate(kind: str, raw: float) -> float:
    low, high = _CALIBRATION[kind]
    return float(np.clip((raw - low) / (high - low), 0.0, 1.0))


@dataclass
class GalleryFeatures:
    """Stored per record (table `record_features`)."""

    face_found: bool
    deep_photo: np.ndarray
    deep_sketch: np.ndarray
    hog: np.ndarray
    lbp: np.ndarray

    def to_blobs(self) -> dict[str, bytes | int]:
        return {
            "face_found": int(self.face_found),
            "deep_photo": self.deep_photo.astype(np.float32).tobytes(),
            "deep_sketch": self.deep_sketch.astype(np.float32).tobytes(),
            "hog": self.hog.astype(np.float32).tobytes(),
            "lbp": self.lbp.astype(np.float32).tobytes(),
        }

    @classmethod
    def from_row(cls, row) -> "GalleryFeatures":
        return cls(
            face_found=bool(row["face_found"]),
            deep_photo=np.frombuffer(row["deep_photo"], dtype=np.float32),
            deep_sketch=np.frombuffer(row["deep_sketch"], dtype=np.float32),
            hog=np.frombuffer(row["hog"], dtype=np.float32),
            lbp=np.frombuffer(row["lbp"], dtype=np.float32),
        )


@dataclass
class QueryFeatures:
    face_found: bool
    is_sketch: bool
    deep: np.ndarray
    hog: np.ndarray
    lbp: np.ndarray
    face_crop: np.ndarray  # 112x112 BGR, for display


class LocalRecognitionEngine:
    name = "local"

    def __init__(self, engine: FaceEngine | None = None) -> None:
        self.engine = engine or get_face_engine()

    # ------------------------------------------------------------------ features
    def gallery_features(self, photo: np.ndarray) -> GalleryFeatures:
        photo = limit_size(photo)
        sketch = sketchify(photo)
        face = self.engine.detect(photo)
        if face is not None:
            photo_crop = self.engine.align(photo, face)
            sketch_crop = self.engine.align(sketch, face)
        else:
            photo_crop = self.engine.fallback_crop(photo)
            sketch_crop = self.engine.fallback_crop(sketch)
        return GalleryFeatures(
            face_found=face is not None,
            deep_photo=self.engine.embed(photo_crop),
            deep_sketch=self.engine.embed(sketch_crop),
            hog=hog_descriptor(sketch_crop),
            lbp=lbp_descriptor(sketch_crop),
        )

    def query_features(self, image: np.ndarray) -> QueryFeatures:
        image = limit_size(image)
        sketch_query = is_sketch_like(image)
        face = self.engine.detect(image)
        crop = self.engine.align(image, face) if face is not None else self.engine.fallback_crop(image)
        if sketch_query:
            sketch_crop = crop
        else:
            sketch_full = sketchify(image)
            sketch_crop = (self.engine.align(sketch_full, face) if face is not None
                           else self.engine.fallback_crop(sketch_full))
        return QueryFeatures(
            face_found=face is not None,
            is_sketch=sketch_query,
            deep=self.engine.embed(crop),
            hog=hog_descriptor(sketch_crop),
            lbp=lbp_descriptor(sketch_crop),
            face_crop=crop,
        )

    # ------------------------------------------------------------------ scoring
    @staticmethod
    def score(query: QueryFeatures, gallery: GalleryFeatures) -> tuple[float, dict]:
        if query.is_sketch:
            deep_raw = max(cosine(query.deep, gallery.deep_sketch), cosine(query.deep, gallery.deep_photo))
        else:
            deep_raw = cosine(query.deep, gallery.deep_photo)
        raw = {"deep": deep_raw, "hog": cosine(query.hog, gallery.hog), "lbp": cosine(query.lbp, gallery.lbp)}
        calibrated = {k: _calibrate(k, v) for k, v in raw.items()}
        aligned = query.face_found and gallery.face_found
        weights = _WEIGHTS_ALIGNED if aligned else _WEIGHTS_UNALIGNED
        total = sum(weights[k] * calibrated[k] for k in weights)
        breakdown = {
            "deep_embedding": calibrated["deep"],
            "shape_hog": calibrated["hog"],
            "texture_lbp": calibrated["lbp"],
            "raw_cosine": {k: round(v, 4) for k, v in raw.items()},
            "aligned": aligned,
        }
        return float(total), breakdown

    def search(self, image: np.ndarray, gallery: Iterable[tuple[Record, GalleryFeatures]],
               top_k: int, threshold: float) -> SearchOutcome:
        started = time.perf_counter()
        query = self.query_features(image)
        results = []
        for record, features in gallery:
            total, breakdown = self.score(query, features)
            results.append(MatchResult(record=record, score=total, engine=self.name, breakdown=breakdown))
        results.sort(key=lambda m: m.score, reverse=True)
        elapsed = (time.perf_counter() - started) * 1000
        message = "" if results else "The records database is empty."
        if results and not query.face_found:
            message = ("No facial landmarks were detected in the query, so the face region was estimated. "
                       "Scores rely more on shape descriptors and are less reliable.")
        log.info("Local search: %d candidates, best=%.3f, face=%s, sketch=%s, %.0f ms",
                 len(results), results[0].score if results else 0, query.face_found, query.is_sketch, elapsed)
        return SearchOutcome(
            engine=self.name,
            matches=results[:top_k],
            threshold=threshold,
            face_detected=query.face_found,
            query_type="sketch" if query.is_sketch else "photo",
            message=message,
            elapsed_ms=elapsed,
        )
