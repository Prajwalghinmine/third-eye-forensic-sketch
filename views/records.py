"""Criminal records database. Officers can browse; administrators can add,
edit and delete records (each change is re-indexed and audited)."""

import streamlit as st

from third_eye.models import RECORD_STATUSES, Record
from third_eye.services import record_service
from third_eye.services.record_service import RecordError
from third_eye.ui import session
from third_eye.ui.theme import page_header
from third_eye.ui.widgets import portrait
from third_eye.vision.imaging import ImageError

user = session.require_user()
GENDERS = ["", "Male", "Female", "Other"]


def record_form(record: Record | None, key: str) -> tuple[dict, bytes | None, bool]:
    with st.form(key, border=False):
        c1, c2 = st.columns(2)
        full_name = c1.text_input("Full name *", value=record.full_name if record else "")
        alias = c2.text_input("Alias", value=(record.alias or "") if record else "")
        c3, c4, c5 = st.columns(3)
        gender = c3.selectbox("Gender", GENDERS, index=GENDERS.index(record.gender) if record and record.gender in GENDERS else 0)
        age = c4.number_input("Age", 0, 119, value=int(record.age or 0) if record else 0, help="0 = unknown")
        status = c5.selectbox("Status", RECORD_STATUSES,
                              index=RECORD_STATUSES.index(record.status) if record else 0)
        crime = st.text_input("Offence / crime", value=(record.crime or "") if record else "")
        description = st.text_area("Notes (identifying marks, last known location, ...)",
                                   value=(record.description or "") if record else "", height=80)
        photo = st.file_uploader("Frontal face photograph" + (" *" if record is None else " (leave empty to keep)"),
                                 type=["jpg", "jpeg", "png", "webp"])
        submitted = st.form_submit_button("Save record", type="primary")
    fields = {"full_name": full_name, "alias": alias, "gender": gender or None, "age": age or None,
              "status": status, "crime": crime, "description": description}
    return fields, (photo.getvalue() if photo else None), submitted


def report_save(result: record_service.SaveResult) -> None:
    st.success(f"Saved {result.record.record_code} · {result.record.full_name}")
    if not result.face_found:
        st.warning("No face landmarks were found in the photo. Matching will be less reliable - use a clear "
                   "frontal photograph if possible.")
    if result.aws_message:
        (st.info if result.aws_message.startswith("Indexed") else st.warning)(result.aws_message)


@st.dialog("New criminal record", width="large")
def add_dialog() -> None:
    fields, photo, submitted = record_form(None, "add_record")
    if submitted:
        if not photo:
            st.error("A photograph is required.")
            return
        try:
            with st.spinner("Saving and extracting facial features..."):
                result = record_service.create_record(fields, photo, actor=user)
        except (RecordError, ImageError) as exc:
            st.error(str(exc))
        else:
            report_save(result)


@st.dialog("Criminal record", width="large")
def record_dialog(record_id: int) -> None:
    record = record_service.get_record(record_id)
    if record is None:
        st.error("Record not found.")
        return
    photo_col, info_col = st.columns([1, 1.6])
    with photo_col:
        path = record_service.photo_file(record)
        if path.exists():
            st.image(str(path), width="stretch")
    with info_col:
        st.markdown(f"### {record.full_name}")
        st.caption(f"{record.record_code} · {record.status.title()}")
        st.markdown(f"**Alias:** {record.alias or '—'}  \n**Gender:** {record.gender or '—'}  \n"
                    f"**Age:** {record.age or '—'}  \n**Offence:** {record.crime or '—'}")
        if record.description:
            st.caption(record.description)
        st.caption(f"Created {record.created_at[:16]} · updated {record.updated_at[:16]}"
                   + (" · indexed in AWS" if record.aws_face_id else ""))
    if not user.is_admin:
        return
    with st.expander("Edit record"):
        fields, photo, submitted = record_form(record, f"edit_{record.id}")
        if submitted:
            try:
                with st.spinner("Saving..."):
                    result = record_service.update_record(record.id, fields, photo, actor=user)
            except (RecordError, ImageError) as exc:
                st.error(str(exc))
            else:
                report_save(result)
    with st.expander("Delete record"):
        st.warning("This permanently removes the record and its photo (and its AWS index entry).")
        if st.checkbox("I understand", key=f"confirm_{record.id}") and st.button("Delete permanently", type="primary"):
            message = record_service.delete_record(record.id, actor=user)
            if message:
                st.warning(message)
            st.rerun()


page_header("Criminal Records", "The searchable database of known individuals. Each photo is enrolled for "
            "recognition when it is saved.", "🗄️")

c1, c2, c3 = st.columns([2, 1, 1], vertical_alignment="bottom")
search = c1.text_input("Search name, alias, record code or offence", placeholder="e.g. TE-00012 or theft")
status = c2.selectbox("Status", ["All", *RECORD_STATUSES])
if user.is_admin and c3.button("Add record", icon=":material/person_add:", type="primary", width="stretch"):
    add_dialog()

records = record_service.list_records(search, None if status == "All" else status)
st.caption(f"{len(records)} record(s)")
if not records:
    st.info("No records match." if search or status != "All" else
            "No records yet." + (" Use **Add record** to enrol the first one." if user.is_admin else ""))

for start in range(0, len(records), 5):
    for column, record in zip(st.columns(5), records[start:start + 5]):
        with column, st.container(border=True):
            if (thumb := portrait(record_service.photo_file(record))) is not None:
                st.image(thumb, width="stretch")
            st.markdown(f"**{record.full_name}**")
            st.caption(f"{record.record_code} · {record.status}")
            if st.button("Open", key=f"open_{record.id}", width="stretch"):
                record_dialog(record.id)
