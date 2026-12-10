"""Composite sketch builder (report section 4.2): pick features, arrange them
on the canvas by drag-and-drop, save, export, or send straight to identification."""

import streamlit as st

from third_eye.services import sketch_service
from third_eye.ui import session
from third_eye.ui.sketch_canvas import sketch_canvas
from third_eye.ui.theme import page_header
from third_eye.ui.widgets import send_to_identify
from third_eye.vision.composer import Layer, add_or_replace, layers_to_json, render
from third_eye.vision.elements import CANVAS_WIDTH, CATEGORIES, CATEGORY_BY_KEY, element_thumbnail, list_elements
from third_eye.vision.imaging import pil_to_png_bytes

user = session.require_user()

LAYERS, SELECTED, LAST_EVENT, VERSION = "ss_layers", "ss_selected", "ss_last_event", "ss_version"
st.session_state.setdefault(LAYERS, [])
st.session_state.setdefault(SELECTED, None)
st.session_state.setdefault(LAST_EVENT, None)
st.session_state.setdefault(VERSION, 0)

STARTER = ["neck/01", "head/03", "ears/01", "ears/02", "eyes/04", "eyebrows/02", "nose/05", "lips/03", "hair/07"]


def layers() -> list[Layer]:
    return st.session_state[LAYERS]


def set_layers(new_layers: list[Layer], selected: str | None) -> None:
    st.session_state[LAYERS] = new_layers
    st.session_state[SELECTED] = selected
    st.session_state[VERSION] += 1


def add_feature(asset_id: str) -> None:
    updated, layer = add_or_replace(layers(), asset_id)
    set_layers(updated, layer.id)


page_header("Sketch Studio", "Select facial features that match the eyewitness description, then drag, resize and "
            "rotate them on the canvas. Features are layered automatically (eyes over head, hair on top).", "🎨")

library_col, canvas_col, panel_col = st.columns([1.15, 1.45, 1], gap="medium")

# ----------------------------------------------------------------------------- feature library
with library_col:
    st.markdown("##### Feature library")
    category_key = st.selectbox(
        "Category", [c.key for c in CATEGORIES], format_func=lambda k: CATEGORY_BY_KEY[k].label,
        label_visibility="collapsed",
    )
    used = {l.asset for l in layers()}
    with st.container(height=640, border=False):
        elements = list_elements(category_key)
        for start in range(0, len(elements), 3):
            row = st.columns(3)
            for col, element in zip(row, elements[start:start + 3]):
                with col:
                    st.image(element_thumbnail(element.asset_id), width="stretch")
                    in_use = element.asset_id in used
                    label = "In use" if in_use else ("Add" if CATEGORY_BY_KEY[category_key].multiple
                                                     or not any(l.category == category_key for l in layers())
                                                     else "Swap")
                    if st.button(label, key=f"add_{element.asset_id}", width="stretch", disabled=in_use):
                        add_feature(element.asset_id)
                        st.rerun()

# ----------------------------------------------------------------------------- canvas
with canvas_col:
    st.markdown("##### Canvas")
    event = sketch_canvas(layers(), st.session_state[SELECTED], key="sketch_canvas")
    if event and event.get("event_id") != st.session_state[LAST_EVENT]:
        st.session_state[LAST_EVENT] = event["event_id"]
        positions = {item["id"]: item for item in event.get("layers", [])}
        updated = []
        for layer in layers():
            if layer.id not in positions:  # deleted in the browser
                continue
            p = positions[layer.id]
            layer.x, layer.y, layer.w, layer.h, layer.rotation = p["x"], p["y"], p["w"], p["h"], p["rotation"]
            updated.append(layer)
        st.session_state[LAYERS] = updated
        st.session_state[SELECTED] = event.get("selected") if event.get("selected") in positions else None
        st.session_state[VERSION] += 1
        st.rerun()

# ----------------------------------------------------------------------------- properties + actions
with panel_col:
    st.markdown("##### Selected feature")
    current = next((l for l in layers() if l.id == st.session_state[SELECTED]), None)
    version = st.session_state[VERSION]
    if current is None:
        st.caption("Click a feature on the canvas to adjust it precisely.")
    else:
        st.caption(f"{CATEGORY_BY_KEY[current.category].label} · {current.asset}")
        width = st.slider("Width (px)", 12, CANVAS_WIDTH, int(round(current.w)), key=f"w_{current.id}_{version}")
        rotation = st.slider("Rotation (°)", -180, 180, int(round(current.rotation)), key=f"r_{current.id}_{version}")
        opacity = st.slider("Opacity", 0.2, 1.0, float(current.opacity), 0.05, key=f"o_{current.id}_{version}")
        if (width, rotation, opacity) != (int(round(current.w)), int(round(current.rotation)), float(current.opacity)):
            cx, cy = current.x + current.w / 2, current.y + current.h / 2
            aspect = current.h / current.w
            current.w, current.h = float(width), float(width) * aspect
            current.x, current.y = cx - current.w / 2, cy - current.h / 2
            current.rotation, current.opacity = float(rotation), float(opacity)
            st.rerun()
        if st.button("Remove feature", icon=":material/delete:", width="stretch"):
            set_layers([l for l in layers() if l.id != current.id], None)
            st.rerun()

    st.divider()
    st.markdown("##### Sketch")
    b1, b2 = st.columns(2)
    if b1.button("Starter face", icon=":material/face:", width="stretch",
                 help="Place a neutral face to start from, then swap features."):
        new_layers: list[Layer] = []
        for asset in STARTER:
            new_layers, _ = add_or_replace(new_layers, asset)
        set_layers(new_layers, None)
        st.rerun()
    if b2.button("Clear canvas", icon=":material/restart_alt:", width="stretch", disabled=not layers()):
        set_layers([], None)
        st.rerun()

    if layers():
        image = render(layers())
        title = st.text_input("Sketch title", value="Composite sketch", max_chars=80)
        if st.button("Save to sketch library", icon=":material/save:", width="stretch"):
            sketch_id = sketch_service.save_sketch(image, title, "composite", layers_to_json(layers()), actor=user)
            st.toast(f"Saved as sketch #{sketch_id}", icon="✅")
        st.download_button("Download PNG", pil_to_png_bytes(image), file_name="third_eye_composite.png",
                           mime="image/png", icon=":material/download:", width="stretch")
        if st.button("Identify this sketch", icon=":material/person_search:", type="primary", width="stretch"):
            send_to_identify(image, "composite")
