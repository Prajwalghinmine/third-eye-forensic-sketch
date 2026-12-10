"""Enrol a folder of photos as criminal records.

The file name becomes the person's name: `Rahul_Sharma.jpg` -> "Rahul Sharma".
Usage:
    .venv\\Scripts\\python scripts\\bulk_import.py path\\to\\photos [--status wanted] [--crime "theft"]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from third_eye.db import init_db  # noqa: E402
from third_eye.logging_setup import configure_logging  # noqa: E402
from third_eye.models import RECORD_STATUSES  # noqa: E402
from third_eye.services import record_service  # noqa: E402

EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--status", default="wanted", choices=RECORD_STATUSES)
    parser.add_argument("--crime", default="")
    args = parser.parse_args()

    configure_logging()
    init_db()
    files = sorted(p for p in args.folder.iterdir() if p.suffix.lower() in EXTENSIONS)
    if not files:
        print(f"No images found in {args.folder}")
        return 1
    existing = {r.full_name.lower() for r in record_service.list_records()}
    added = skipped = 0
    for path in files:
        name = path.stem.replace("_", " ").replace("-", " ").strip().title()
        if name.lower() in existing:
            print(f"skip   {path.name}: '{name}' already exists")
            skipped += 1
            continue
        try:
            result = record_service.create_record(
                {"full_name": name, "status": args.status, "crime": args.crime}, path.read_bytes())
        except Exception as exc:  # report and continue with the next file
            print(f"error  {path.name}: {exc}")
            continue
        flag = "" if result.face_found else "  (no face landmarks found)"
        print(f"added  {result.record.record_code}  {name}{flag}")
        added += 1
    print(f"\nDone: {added} added, {skipped} skipped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
