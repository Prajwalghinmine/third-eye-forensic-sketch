"""Reusable Streamlit widgets.

Security note: user-controlled text (names, descriptions) is always rendered
with plain `st.*` calls, never inside `unsafe_allow_html` markup.
"""

from __future__ import annotations

import io
from pathlib import Path

import streamlit as st
from PIL import Image, ImageOps

from third_eye.models import MatchResult, SearchOutcome
from third_eye.services.record_service import photo_file

IDENTIFY_QUERY_KEY = "identify_query"
IDENTIFY_PAGE = "views/identify.py"


@st.cache_data(max_entries=512, show_spinner=False)
def _portrait(path: str, mtime: float, size: tuple[int, int]) -> Image.Image:
    with Image.open(path) as image:
        return ImageOps.fit(ImageOps.exif_transpose(image).convert("RGB"), size, Image.Resampling.LANCZOS,
                            centering=(0.5, 0.35))


def portrait(path: Path, size: tuple[int, int] = (300, 360)) -> Image.Image | None:
    """Uniform 5:6 portrait thumbnail (cached; refreshed when the file changes)."""
    if not path.exists():
        return None
    return _portrait(str(path), path.stat().st_mtime, size)


def send_to_identify(image: Image.Image, source: str) -> None:
    """Hand an image to the Identify page and navigate there."""
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="PNG")
    st.session_state[IDENTIFY_QUERY_KEY] = {"bytes": buffer.getvalue(), "source": source}
    st.switch_page(IDENTIFY_PAGE)


def _match_card(rank: int, match: MatchResult, threshold: float) -> None:
    record = match.record
    hit = match.score >= threshold
    with st.container(border=True):
        photo_col, info_col, score_col = st.columns([1, 2.4, 1.1], vertical_alignment="center")
        with photo_col:
            if (thumb := portrait(photo_file(record))) is not None:
                st.image(thumb, width="stretch")
        with info_col:
            st.markdown(f"**#{rank} · {record.full_name}**")
            st.caption(f"{record.record_code} · {record.status.title()}"
                       + (f" · alias “{record.alias}”" if record.alias else ""))
            details = [f"Gender: {record.gender}" if record.gender else "", f"Age: {record.age}" if record.age else "",
                       f"Crime: {record.crime}" if record.crime else ""]
            st.caption(" · ".join(d for d in details if d) or "No further details recorded.")
        with score_col:
            css = "hit" if hit else "miss"
            st.markdown(f"<div class='te-score {css}'>{match.percent:.1f}%</div>", unsafe_allow_html=True)
            st.caption("Possible match" if hit else "Below threshold")
        st.progress(min(max(match.score, 0.0), 1.0))
        with st.expander("Score breakdown"):
            if match.engine == "local":
                b = match.breakdown
                c1, c2, c3 = st.columns(3)
                c1.metric("Deep embedding (SFace)", f"{b['deep_embedding'] * 100:.0f}%")
                c2.metric("Shape (HOG)", f"{b['shape_hog'] * 100:.0f}%")
                c3.metric("Texture (LBP)", f"{b['texture_lbp'] * 100:.0f}%")
                st.caption(f"Landmark alignment: {'yes' if b['aligned'] else 'estimated'} · raw cosines {b['raw_cosine']}")
            else:
                st.metric("Rekognition similarity", f"{match.breakdown['rekognition_similarity']:.1f}%")
                st.caption(f"Rekognition FaceId: {match.breakdown['face_id']}")


def render_outcome(title: str, outcome: SearchOutcome) -> None:
    st.subheader(title)
    meta = [f"{len(outcome.matches)} candidate(s)", f"threshold {outcome.threshold * 100:.0f}%",
            f"{outcome.elapsed_ms:.0f} ms", "landmarks found" if outcome.face_detected else "no landmarks"]
    if outcome.query_type != "unknown":
        meta.append(f"query looks like a {outcome.query_type}")
    st.caption(" · ".join(meta))
    if outcome.message:
        st.info(outcome.message)
    if not outcome.matches:
        return
    if outcome.is_confident:
        st.success(f"Top candidate: {outcome.best.record.full_name} ({outcome.best.percent:.1f}%)")
    else:
        st.warning("No candidate reached the match threshold. The closest records are listed for manual review.")
    for rank, match in enumerate(outcome.matches, start=1):
        _match_card(rank, match, outcome.threshold)
