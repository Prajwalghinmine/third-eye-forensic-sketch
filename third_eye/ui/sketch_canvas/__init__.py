"""Python side of the drag-and-drop sketch canvas component.

`sketch_canvas()` sends the current layers to the browser and returns the
latest user interaction (or None). Because Streamlit keeps returning the last
component value on every rerun, each event carries a unique `event_id`; the
caller must apply an event only once (see `pages/sketch_studio.py`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import streamlit.components.v1 as components

from third_eye.vision.composer import Layer
from third_eye.vision.elements import CANVAS_HEIGHT, CANVAS_WIDTH, element_data_url

_component = components.declare_component("third_eye_sketch_canvas", path=str(Path(__file__).parent / "frontend"))


def sketch_canvas(layers: list[Layer], selected: str | None, key: str) -> dict[str, Any] | None:
    payload = [
        {
            "id": l.id,
            "src": element_data_url(l.asset),
            "x": l.x, "y": l.y, "w": l.w, "h": l.h,
            "rotation": l.rotation,
            "opacity": l.opacity,
            "z": l.z,
        }
        for l in layers
    ]
    return _component(layers=payload, selected=selected, width=CANVAS_WIDTH, height=CANVAS_HEIGHT,
                      key=key, default=None)
