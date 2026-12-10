"""Image I/O and conversions shared by the recognition and sketch modules.

Conventions: OpenCV images are BGR `uint8` numpy arrays; UI and composition
code use Pillow images. Helpers here convert between the two.
"""

from __future__ import annotations

import io

import cv2
import numpy as np
from PIL import Image, ImageOps


class ImageError(ValueError):
    """Raised when bytes cannot be decoded as an image."""


def pil_to_bgr(image: Image.Image) -> np.ndarray:
    """Convert a Pillow image to BGR, flattening transparency onto white."""
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA", "P"):
        image = image.convert("RGBA")
        background = Image.new("RGBA", image.size, (255, 255, 255, 255))
        image = Image.alpha_composite(background, image)
    rgb = np.asarray(image.convert("RGB"))
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def bgr_to_pil(image: np.ndarray) -> Image.Image:
    return Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))


def decode_image(data: bytes) -> np.ndarray:
    """Decode uploaded bytes (JPEG/PNG/WebP, any orientation) into BGR."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            return pil_to_bgr(image)
    except Exception as exc:  # Pillow raises several unrelated exception types
        raise ImageError("The file is not a readable image.") from exc


def limit_size(image: np.ndarray, max_side: int = 1280) -> np.ndarray:
    """Downscale so the longest side is at most `max_side` (never upscales)."""
    h, w = image.shape[:2]
    scale = max_side / max(h, w)
    if scale >= 1:
        return image
    return cv2.resize(image, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)


def encode_jpeg(image: np.ndarray, quality: int = 92) -> bytes:
    ok, buffer = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ImageError("Could not encode image.")
    return buffer.tobytes()


def pil_to_png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def sketchify(image: np.ndarray) -> np.ndarray:
    """Turn a photo into a pencil-sketch style image (colour-dodge technique).

    Used to bring gallery *photos* into the same visual domain as query
    *sketches* before comparing them - the idea behind photo-to-sketch
    synthesis by Tang & Wang (references [5], [6] of the project report).
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    inverted = 255 - gray
    blurred = cv2.GaussianBlur(inverted, (0, 0), sigmaX=max(image.shape[:2]) / 60)
    sketch = cv2.divide(gray, 255 - blurred, scale=256)
    sketch = cv2.normalize(sketch, None, 0, 255, cv2.NORM_MINMAX)
    return cv2.cvtColor(sketch, cv2.COLOR_GRAY2BGR)


def is_sketch_like(image: np.ndarray) -> bool:
    """Heuristic: sketches are (almost) colourless with a bright background."""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    mean_saturation = float(hsv[..., 1].mean())
    bright_ratio = float((hsv[..., 2] > 200).mean())
    return mean_saturation < 20 and bright_ratio > 0.35
