"""Hand-crafted descriptors that complement the deep embedding for sketches.

* HOG (Histogram of Oriented Gradients) captures *shape*: the outline of the
  jaw, eyes, nose and mouth. Shapes survive the photo -> sketch change well.
* LBP (Local Binary Patterns) captures *local texture*; computed on a 4x4 grid
  so that it also keeps some spatial layout.

Both are computed on the sketch-domain grey image of an aligned face.
"""

from __future__ import annotations

import cv2
import numpy as np

_SIZE = 128
_GRID = 4
_HOG = cv2.HOGDescriptor((_SIZE, _SIZE), (16, 16), (8, 8), (8, 8), 9)


def _prepare(face: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(face, cv2.COLOR_BGR2GRAY) if face.ndim == 3 else face
    gray = cv2.resize(gray, (_SIZE, _SIZE), interpolation=cv2.INTER_AREA)
    return cv2.equalizeHist(gray)


def _l2(vector: np.ndarray) -> np.ndarray:
    vector = vector.astype(np.float32).ravel()
    norm = np.linalg.norm(vector)
    return vector / norm if norm > 0 else vector


def hog_descriptor(face: np.ndarray) -> np.ndarray:
    """L2-normalised HOG vector (8100 values for a 128x128 window)."""
    return _l2(_HOG.compute(_prepare(face)))


def lbp_image(gray: np.ndarray) -> np.ndarray:
    """Classic 8-neighbour LBP code for every interior pixel."""
    center = gray[1:-1, 1:-1]
    offsets = [(-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1)]
    h, w = gray.shape
    codes = np.zeros_like(center, dtype=np.uint8)
    for bit, (dy, dx) in enumerate(offsets):
        neighbour = gray[1 + dy:h - 1 + dy, 1 + dx:w - 1 + dx]
        codes |= ((neighbour >= center).astype(np.uint8) << bit)
    return codes


def lbp_descriptor(face: np.ndarray) -> np.ndarray:
    """Spatial LBP histogram (4x4 cells x 256 bins), square-root + L2 normalised
    so that cosine similarity equals the Hellinger kernel."""
    codes = lbp_image(_prepare(face))
    cell = codes.shape[0] // _GRID
    hists = []
    for row in range(_GRID):
        for col in range(_GRID):
            block = codes[row * cell:(row + 1) * cell, col * cell:(col + 1) * cell]
            hist = np.bincount(block.ravel(), minlength=256).astype(np.float32)
            hists.append(hist / max(hist.sum(), 1))
    return _l2(np.sqrt(np.concatenate(hists)))


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity of two already L2-normalised vectors."""
    return float(np.dot(a, b))
