from conftest import FACE_A, FACE_B, composite, png_bytes

from third_eye.services import recognition_service, record_service, report_service, sketch_service, user_service
from third_eye.services.audit import list_events


def test_pdf_report_and_audit_trail(fresh_db):
    admin = user_service.create_user("a@police.gov", "A D", "Secret123", "admin")
    record_service.create_record({"full_name": "Alpha One"}, png_bytes(composite(FACE_A)), actor=admin)
    record_service.create_record({"full_name": "Bravo Two"}, png_bytes(composite(FACE_B)), actor=admin)
    query = composite(FACE_A, dx=5)
    outcomes = recognition_service.search(png_bytes(query), ["local"], actor=admin, source="composite")

    pdf = report_service.build_report(query, outcomes, admin, case_reference="FIR 12/2026")
    assert pdf.startswith(b"%PDF") and len(pdf) > 5000

    actions = [e["action"] for e in list_events()]
    assert {"user.create", "record.create", "search.run"} <= set(actions)
    search = next(e for e in list_events() if e["action"] == "search.run")
    assert "TE-00001" in search["detail"] and search["user_email"] == "a@police.gov"


def test_sketch_library(fresh_db):
    sketch_id = sketch_service.save_sketch(composite(FACE_A), "  ", "composite", "[]")
    sketches = sketch_service.list_sketches()
    assert sketches[0]["id"] == sketch_id and sketches[0]["title"] == "Untitled sketch"
    assert sketch_service.sketch_path(sketches[0]).exists()
    sketch_service.delete_sketch(sketch_id)
    assert sketch_service.list_sketches() == []
