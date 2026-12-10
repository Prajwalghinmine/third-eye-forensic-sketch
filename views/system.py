"""Administrator: integration status (AWS, Hugging Face, SMTP) and maintenance jobs."""

import cv2
import streamlit as st

from third_eye.config import get_settings
from third_eye.services import record_service
from third_eye.services.audit import record_event
from third_eye.ui import session
from third_eye.ui.theme import badge, page_header

admin = session.require_admin()
settings = get_settings()
page_header("Cloud & System", "Status of the recognition engines and cloud integrations, plus maintenance tasks.", "☁️")

stats = record_service.stats()
local, aws, other = st.columns(3, gap="medium")

with local, st.container(border=True):
    st.markdown("##### Local engine " + badge("online", "ok"), unsafe_allow_html=True)
    st.caption(f"OpenCV {cv2.__version__} · YuNet detector + SFace embedding + HOG/LBP")
    st.metric("Enrolled records", stats["total"])
    st.caption(f"Match threshold {settings.match_threshold * 100:.0f}% · top {settings.top_k} candidates")
    if st.button("Rebuild recognition features", help="Re-extract features for all records, e.g. after an "
                                                       "algorithm update."):
        with st.spinner("Re-processing all record photos..."):
            count = record_service.rebuild_features(actor=admin)
        st.success(f"Rebuilt features for {count} record(s).")

with aws, st.container(border=True):
    st.markdown("##### AWS S3 + Rekognition "
                + (badge("enabled", "ok") if settings.aws_enabled else badge("disabled", "off")),
                unsafe_allow_html=True)
    st.caption(f"Region {settings.aws_region} · bucket `{settings.s3_bucket or 'not set'}` · "
               f"collection `{settings.rekognition_collection}`")
    st.metric("Records indexed in Rekognition", stats["on_aws"])
    if not settings.aws_enabled:
        st.info("Set `ENABLE_AWS=true` plus the AWS variables in `.env`, then restart.")
    else:
        from third_eye.cloud.aws_rekognition import AwsError, get_aws_service

        if st.button("Check connection"):
            try:
                st.json(get_aws_service().status())
            except AwsError as exc:
                st.error(str(exc))
        if st.button("Create collection"):
            try:
                st.success(get_aws_service().ensure_collection())
                record_event("aws.create_collection", settings.rekognition_collection, admin)
            except AwsError as exc:
                st.error(str(exc))
        if st.button("Index all records in AWS", type="primary",
                     help="Uploads every record photo to S3 and indexes it in Rekognition."):
            bar = st.progress(0.0, text="Starting...")
            ok, errors = record_service.sync_all_to_aws(
                actor=admin, progress=lambda f, code: bar.progress(f, text=f"Indexed {code}"))
            st.success(f"{ok} record(s) indexed.")
            for error in errors:
                st.warning(error)

with other, st.container(border=True):
    st.markdown("##### Hugging Face " + (badge("token set", "ok") if settings.hf_configured else badge("no token", "warn")),
                unsafe_allow_html=True)
    st.caption(f"Text-to-image model: `{settings.hf_model}`")
    st.divider()
    st.markdown("##### E-mail (OTP) " + (badge("SMTP", "ok") if settings.smtp_configured else badge("dev mode", "warn")),
                unsafe_allow_html=True)
    if settings.smtp_configured:
        st.caption(f"{settings.smtp_host}:{settings.smtp_port} as {settings.smtp_sender}")
    else:
        st.caption("Codes are shown on the sign-in screen. Configure SMTP_* in `.env` for real e-mail delivery.")
    st.divider()
    st.markdown("##### Security policy")
    st.caption(f"OTP valid {settings.otp_ttl_seconds // 60} min · {settings.otp_max_attempts} tries · lock-out after "
               f"{settings.max_failed_logins} failed passwords for {settings.lockout_minutes} min · idle sign-out "
               f"after {settings.session_timeout_minutes} min")
