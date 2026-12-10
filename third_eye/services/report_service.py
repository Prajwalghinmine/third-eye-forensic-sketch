"""PDF identification report (the "meta" panel of report section 4.1, exportable)."""

from __future__ import annotations

import io
import tempfile
from datetime import datetime
from pathlib import Path

from fpdf import FPDF
from PIL import Image

from third_eye.config import get_settings
from third_eye.models import SearchOutcome, User
from third_eye.services.record_service import photo_file

_DISCLAIMER = ("Automated similarity scores are investigative leads only. They are not proof of identity "
               "and must be verified by a trained officer before any action is taken.")


def _latin1(text: object) -> str:
    return str(text if text is not None else "-").encode("latin-1", "replace").decode("latin-1")


def _image_file(image: Image.Image, folder: Path, name: str) -> str:
    path = folder / name
    image.convert("RGB").save(path, format="JPEG", quality=90)
    return str(path)


def build_report(query_image: Image.Image, outcomes: dict[str, SearchOutcome], officer: User,
                 case_reference: str = "") -> bytes:
    settings = get_settings()
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        pdf.set_font("Helvetica", "B", 16)
        pdf.cell(0, 9, _latin1(f"{settings.app_name} - Suspect Identification Report"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(90, 90, 90)
        generated = datetime.now().strftime("%d %b %Y %H:%M")
        pdf.cell(0, 5, _latin1(f"Generated {generated} by {officer.full_name} ({officer.email})"),
                 new_x="LMARGIN", new_y="NEXT")
        if case_reference:
            pdf.cell(0, 5, _latin1(f"Case reference: {case_reference}"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0, 0, 0)
        pdf.ln(3)

        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 7, "Query image", new_x="LMARGIN", new_y="NEXT")
        pdf.image(_image_file(query_image, folder, "query.jpg"), w=45)
        pdf.ln(3)

        for engine, outcome in outcomes.items():
            label = "Local engine (YuNet + SFace + HOG/LBP)" if engine == "local" else "AWS Rekognition"
            pdf.set_font("Helvetica", "B", 12)
            pdf.cell(0, 8, _latin1(label), new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 9)
            pdf.multi_cell(0, 5, _latin1(
                f"Face landmarks detected: {'yes' if outcome.face_detected else 'no'} | "
                f"Threshold: {outcome.threshold * 100:.0f}% | Time: {outcome.elapsed_ms:.0f} ms"
                + (f"\nNote: {outcome.message}" if outcome.message else "")))
            if not outcome.matches:
                pdf.cell(0, 6, "No candidates returned.", new_x="LMARGIN", new_y="NEXT")
                continue
            for rank, match in enumerate(outcome.matches, start=1):
                if pdf.get_y() > 240:
                    pdf.add_page()
                y = pdf.get_y()
                photo = photo_file(match.record)
                if photo.exists():
                    with Image.open(photo) as img:
                        pdf.image(_image_file(img, folder, f"{engine}_{rank}.jpg"), x=10, y=y, w=24)
                pdf.set_xy(38, y)
                verdict = "above threshold" if match.score >= outcome.threshold else "below threshold"
                pdf.set_font("Helvetica", "B", 10)
                pdf.cell(0, 5, _latin1(f"#{rank}  {match.record.full_name}  ({match.record.record_code})  "
                                       f"{match.percent}% - {verdict}"), new_x="LMARGIN", new_y="NEXT")
                pdf.set_x(38)
                pdf.set_font("Helvetica", "", 9)
                r = match.record
                pdf.multi_cell(0, 4.5, _latin1(
                    f"Alias: {r.alias or '-'} | Gender: {r.gender or '-'} | Age: {r.age or '-'} | Status: {r.status}\n"
                    f"Crime: {r.crime or '-'}"))
                pdf.set_y(max(pdf.get_y(), y + 30))
            pdf.ln(2)

        pdf.ln(4)
        pdf.set_font("Helvetica", "I", 8)
        pdf.set_text_color(120, 0, 0)
        pdf.multi_cell(0, 4, _latin1(_DISCLAIMER))
        buffer = io.BytesIO()
        pdf.output(buffer)
    return buffer.getvalue()
