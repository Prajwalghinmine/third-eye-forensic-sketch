"""Library of facial-feature elements used by the composite sketch builder.

Elements are transparent PNGs in `assets/elements/<category>/NN.png`.
Every category has a fixed drawing order (report section 4.2: "the eye
elements would be placed over the head irrespective of the order they were
selected") and a default position on the canvas so a newly added feature
lands roughly where it belongs.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image

from third_eye.config import get_settings

CANVAS_WIDTH = 480
CANVAS_HEIGHT = 600


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    z_order: int  # higher = drawn on top
    center: tuple[int, int]  # default centre on the canvas
    width: int  # default width in canvas pixels
    multiple: bool = False  # can more than one be placed (e.g. ears)


CATEGORIES: tuple[Category, ...] = (
    Category("head", "Head shape", 2, (240, 300), 250),
    Category("hair", "Hair", 9, (240, 190), 300),
    Category("eyebrows", "Eyebrows", 4, (240, 252), 172),
    Category("eyes", "Eyes", 3, (240, 285), 172),
    Category("nose", "Nose", 5, (240, 338), 62),
    Category("lips", "Lips", 6, (240, 428), 96),
    Category("facial_hair", "Moustache & beard", 7, (240, 392), 150),
    Category("ears", "Ears", 1, (110, 310), 42, multiple=True),
    Category("neck", "Neck", 0, (240, 520), 190),
)
CATEGORY_BY_KEY = {c.key: c for c in CATEGORIES}


@dataclass(frozen=True)
class Element:
    category: str
    name: str
    path: Path

    @property
    def asset_id(self) -> str:
        """Stable identifier stored in layer data, e.g. `eyes/04`."""
        return f"{self.category}/{self.name}"


def elements_root() -> Path:
    return get_settings().elements_dir


@lru_cache(maxsize=None)
def list_elements(category: str) -> tuple[Element, ...]:
    folder = elements_root() / category
    return tuple(Element(category, p.stem, p) for p in sorted(folder.glob("*.png")))


def get_element(asset_id: str) -> Element:
    category, name = asset_id.split("/", 1)
    if category not in CATEGORY_BY_KEY or not name.isalnum():
        raise ValueError(f"Unknown element: {asset_id}")
    path = elements_root() / category / f"{name}.png"
    if not path.exists():
        raise ValueError(f"Unknown element: {asset_id}")
    return Element(category, name, path)


@lru_cache(maxsize=256)
def load_element_image(asset_id: str) -> Image.Image:
    with Image.open(get_element(asset_id).path) as image:
        return image.convert("RGBA")


@lru_cache(maxsize=256)
def element_data_url(asset_id: str) -> str:
    """Base64 data URL, used to draw the element in the browser canvas."""
    data = get_element(asset_id).path.read_bytes()
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


@lru_cache(maxsize=256)
def element_thumbnail(asset_id: str, size: int = 120) -> Image.Image:
    """Element centred on a white square - used in the feature gallery."""
    image = load_element_image(asset_id).copy()
    image.thumbnail((size - 12, size - 12), Image.Resampling.LANCZOS)
    tile = Image.new("RGBA", (size, size), (255, 255, 255, 255))
    tile.alpha_composite(image, ((size - image.width) // 2, (size - image.height) // 2))
    return tile.convert("RGB")
