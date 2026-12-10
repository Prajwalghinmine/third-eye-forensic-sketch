"""Composite sketch model: layers on a canvas, rendered server-side with Pillow.

The browser canvas only *displays* layers; the final image is always rendered
here, so a saved or searched sketch is identical regardless of the browser.
Geometry contract shared with the front-end: (x, y) is the top-left corner of
the un-rotated box, (w, h) its size, and rotation (degrees, clockwise) is
applied around the box centre - exactly like CSS `transform: rotate()`.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass

from PIL import Image

from third_eye.vision.elements import (
    CANVAS_HEIGHT,
    CANVAS_WIDTH,
    CATEGORY_BY_KEY,
    get_element,
    load_element_image,
)


@dataclass
class Layer:
    id: str
    asset: str  # element asset id, e.g. "eyes/04"
    category: str
    x: float
    y: float
    w: float
    h: float
    rotation: float = 0.0
    opacity: float = 1.0

    @property
    def z(self) -> int:
        return CATEGORY_BY_KEY[self.category].z_order


def new_layer(asset_id: str) -> Layer:
    """Create a layer at the category's default position, keeping aspect ratio."""
    element = get_element(asset_id)
    category = CATEGORY_BY_KEY[element.category]
    image = load_element_image(asset_id)
    width = float(category.width)
    height = width * image.height / image.width
    cx, cy = category.center
    return Layer(
        id=uuid.uuid4().hex[:10],
        asset=asset_id,
        category=element.category,
        x=cx - width / 2,
        y=cy - height / 2,
        w=width,
        h=height,
    )


def add_or_replace(layers: list[Layer], asset_id: str) -> tuple[list[Layer], Layer]:
    """Add a feature. For single-instance categories (one nose, one head ...)
    the existing feature is *replaced* but keeps its position and size."""
    layer = new_layer(asset_id)
    category = CATEGORY_BY_KEY[layer.category]
    if not category.multiple:
        for index, existing in enumerate(layers):
            if existing.category == layer.category:
                aspect = layer.h / layer.w
                layer.x, layer.y, layer.w, layer.rotation, layer.opacity = (
                    existing.x, existing.y, existing.w, existing.rotation, existing.opacity
                )
                layer.h = layer.w * aspect
                layer.id = existing.id
                updated = list(layers)
                updated[index] = layer
                return updated, layer
    elif any(l.category == layer.category for l in layers):
        # second ear: mirror position to the other side of the face
        layer.x = CANVAS_WIDTH - layer.x - layer.w
    return [*layers, layer], layer


def render(layers: list[Layer], width: int = CANVAS_WIDTH, height: int = CANVAS_HEIGHT,
           background: tuple[int, int, int] = (255, 255, 255)) -> Image.Image:
    """Flatten layers into an RGB image (drawing order = category z-order)."""
    canvas = Image.new("RGBA", (width, height), (*background, 255))
    for layer in sorted(layers, key=lambda l: l.z):
        w, h = max(int(round(layer.w)), 1), max(int(round(layer.h)), 1)
        image = load_element_image(layer.asset).resize((w, h), Image.Resampling.LANCZOS)
        if layer.opacity < 1.0:
            alpha = image.getchannel("A").point(lambda p: int(p * layer.opacity))
            image.putalpha(alpha)
        if layer.rotation:
            # Pillow rotates counter-clockwise; CSS rotates clockwise.
            image = image.rotate(-layer.rotation, resample=Image.Resampling.BICUBIC, expand=True)
        cx, cy = layer.x + layer.w / 2, layer.y + layer.h / 2
        position = (int(round(cx - image.width / 2)), int(round(cy - image.height / 2)))
        overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        overlay.paste(image, position, image)
        canvas = Image.alpha_composite(canvas, overlay)
    return canvas.convert("RGB")


def layers_to_json(layers: list[Layer]) -> str:
    return json.dumps([asdict(l) for l in layers])


def layers_from_json(data: str) -> list[Layer]:
    return [Layer(**item) for item in json.loads(data)]
