"""Deep face detection and embedding with OpenCV's ONNX models.

* YuNet  (face_detection_yunet_2023mar.onnx)  - light CNN face detector that
  also returns 5 facial landmarks (eyes, nose tip, mouth corners).
* SFace  (face_recognition_sface_2021dec.onnx) - MobileFaceNet-style network
  trained with the SFace loss; maps an aligned 112x112 face to a 128-d vector.

Both run on CPU through OpenCV's DNN module: no TensorFlow / GPU needed.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np

from third_eye.config import get_settings
from third_eye.logging_setup import get_logger

log = get_logger("vision.face")

YUNET_FILE = "face_detection_yunet_2023mar.onnx"
SFACE_FILE = "face_recognition_sface_2021dec.onnx"
EMBEDDING_SIZE = 128


@dataclass(frozen=True)
class DetectedFace:
    raw: np.ndarray  # YuNet row: x, y, w, h, 10 landmark coords, score
    scale: float  # factor applied to the image before detection

    @property
    def score(self) -> float:
        return float(self.raw[-1])

    @property
    def box(self) -> tuple[int, int, int, int]:
        x, y, w, h = (self.raw[:4] / self.scale).astype(int)
        return int(x), int(y), int(w), int(h)


class FaceEngine:
    """Wrapper around YuNet + SFace with sketch-friendly fallbacks."""

    def __init__(self, score_threshold: float = 0.6) -> None:
        models = get_settings().models_dir
        for name in (YUNET_FILE, SFACE_FILE):
            if not (models / name).exists():
                raise FileNotFoundError(f"Model file missing: {models / name}")
        # OpenCV 4.10+ / 5.x take positional arguments here (keyword names changed).
        self._detector = cv2.FaceDetectorYN.create(
            str(models / YUNET_FILE), "", (320, 320), score_threshold, 0.3, 5000
        )
        self._recognizer = cv2.FaceRecognizerSF.create(str(models / SFACE_FILE), "")
        log.info("FaceEngine ready (YuNet + SFace, OpenCV %s)", cv2.__version__)

    # ------------------------------------------------------------------ detection
    def _detect_once(self, image: np.ndarray, scale: float) -> DetectedFace | None:
        if scale != 1.0:
            image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        h, w = image.shape[:2]
        self._detector.setInputSize((w, h))
        _, faces = self._detector.detect(image)
        if faces is None or len(faces) == 0:
            return None
        best = max(faces, key=lambda f: f[-1] * f[2] * f[3])  # confident *and* large
        return DetectedFace(raw=best, scale=scale)

    def detect(self, image: np.ndarray) -> DetectedFace | None:
        """Find the main face. Retries with upscaling and contrast enhancement,
        which helps with small photos and faint pencil sketches."""
        h, w = image.shape[:2]
        scales = [1.0]
        if min(h, w) < 400:
            scales.append(400 / min(h, w))
        for scale in scales:
            if (face := self._detect_once(image, scale)) is not None:
                return face
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        enhanced = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(gray)
        enhanced = cv2.cvtColor(enhanced, cv2.COLOR_GRAY2BGR)
        for scale in scales:
            if (face := self._detect_once(enhanced, scale)) is not None:
                return face
        return None

    # ------------------------------------------------------------------ alignment
    def align(self, image: np.ndarray, face: DetectedFace) -> np.ndarray:
        """Return a 112x112 face crop aligned on the 5 landmarks."""
        if face.scale != 1.0:
            image = cv2.resize(image, None, fx=face.scale, fy=face.scale, interpolation=cv2.INTER_CUBIC)
        return self._recognizer.alignCrop(image, face.raw)

    @staticmethod
    def fallback_crop(image: np.ndarray) -> np.ndarray:
        """Best-effort 112x112 crop when no face is detected (e.g. sparse sketches).

        Takes the bounding box of all drawn (non-white) content and crops the
        central face region, roughly matching where alignCrop puts a face.
        """
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        ys, xs = np.where(gray < 235)
        if len(xs) < 50:
            region = image
        else:
            x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
            width, height = x1 - x0, y1 - y0
            # Keep the inner face: drop hair/ears margin, centre on the eye-mouth zone.
            side = int(max(width * 0.8, height * 0.62))
            cx, cy = x0 + width // 2, y0 + int(height * 0.55)
            x_start, y_start = max(cx - side // 2, 0), max(cy - side // 2, 0)
            region = image[y_start:y_start + side, x_start:x_start + side]
            if region.size == 0:
                region = image
        return cv2.resize(region, (112, 112), interpolation=cv2.INTER_AREA)

    # ------------------------------------------------------------------ embedding
    def embed(self, aligned_face: np.ndarray) -> np.ndarray:
        """128-d L2-normalised SFace embedding of an aligned 112x112 face."""
        feature = self._recognizer.feature(aligned_face).astype(np.float32).ravel()
        norm = np.linalg.norm(feature)
        return feature / norm if norm > 0 else feature


@lru_cache(maxsize=1)
def get_face_engine() -> FaceEngine:
    """Process-wide singleton (model loading takes ~1 s)."""
    return FaceEngine()
