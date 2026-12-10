"""Visual styling on top of the Streamlit theme in `.streamlit/config.toml`."""

from __future__ import annotations

import streamlit as st

_CSS = """
<style>
  .block-container { padding-top: 2.2rem; max-width: 1400px; }
  h1, h2, h3 { letter-spacing: -0.01em; }
  .te-hero { display: flex; align-items: center; gap: 14px; margin-bottom: .2rem; }
  .te-hero h1 { margin: 0; padding: 0; font-size: 1.9rem; }
  .te-sub { color: #94a3b8; margin: 0 0 1.1rem 0; font-size: .95rem; }
  .te-badge { display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: .72rem; font-weight: 600;
              letter-spacing: .03em; text-transform: uppercase; }
  .te-badge.admin { background: rgba(245, 158, 11, .15); color: #fbbf24; border: 1px solid rgba(245, 158, 11, .35); }
  .te-badge.officer { background: rgba(59, 130, 246, .15); color: #93c5fd; border: 1px solid rgba(59, 130, 246, .35); }
  .te-badge.ok { background: rgba(34, 197, 94, .15); color: #86efac; border: 1px solid rgba(34, 197, 94, .35); }
  .te-badge.warn { background: rgba(234, 179, 8, .15); color: #fde047; border: 1px solid rgba(234, 179, 8, .35); }
  .te-badge.off { background: rgba(148, 163, 184, .12); color: #cbd5e1; border: 1px solid rgba(148, 163, 184, .3); }
  .te-score { font-size: 1.6rem; font-weight: 700; line-height: 1.1; }
  .te-score.hit { color: #4ade80; } .te-score.miss { color: #94a3b8; }
  .te-muted { color: #94a3b8; font-size: .85rem; }
  .te-dev-otp { border: 1px dashed #f59e0b; border-radius: 10px; padding: 10px 14px; background: rgba(245,158,11,.08); }
  .te-dev-otp code { font-size: 1.4rem; letter-spacing: .3em; }
  div[data-testid="stSidebarUserContent"] { padding-top: 1rem; }
</style>
"""


def apply_theme() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)


def page_header(title: str, subtitle: str = "", icon: str = "") -> None:
    st.markdown(f"<div class='te-hero'><h1>{icon} {title}</h1></div>", unsafe_allow_html=True)
    if subtitle:
        st.markdown(f"<p class='te-sub'>{subtitle}</p>", unsafe_allow_html=True)


def badge(text: str, kind: str = "off") -> str:
    return f"<span class='te-badge {kind}'>{text}</span>"
