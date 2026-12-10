"""Measure sketch-to-photo identification accuracy of the local engine.

Expects a dataset of paired images with identical file stems:
    <root>/photos/<id>.jpg     gallery photographs
    <root>/sketches/<id>.jpg   sketches of the same people
(e.g. the CUHK Face Sketch database, rearranged into these two folders).

Every sketch is searched against all photos; we report rank-1 / rank-5
identification rate and the share of sketches where landmarks were found.
Nothing is written to the application database.

Usage:
    .venv\\Scripts\\python scripts\\evaluate.py path\\to\\dataset [--synthetic]
    --synthetic  ignore sketches/ and use pencil versions of the photos instead
                 (a smoke test of the pipeline, NOT a realistic benchmark)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from third_eye.vision.imaging import sketchify  # noqa: E402
from third_eye.vision.matcher import LocalRecognitionEngine  # noqa: E402

EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp"}


def images(folder: Path) -> dict[str, Path]:
    return {p.stem: p for p in sorted(folder.iterdir()) if p.suffix.lower() in EXTENSIONS}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("root", type=Path)
    parser.add_argument("--synthetic", action="store_true")
    args = parser.parse_args()

    photos = images(args.root / "photos")
    sketches = photos if args.synthetic else images(args.root / "sketches")
    ids = sorted(set(photos) & set(sketches))
    if not ids:
        print("No paired images found (need matching file names in photos/ and sketches/).")
        return 1

    engine = LocalRecognitionEngine()
    gallery = {i: engine.gallery_features(cv2.imread(str(photos[i]))) for i in ids}
    rank1 = rank5 = aligned = 0
    for identity in ids:
        query_img = cv2.imread(str(sketches[identity]))
        if args.synthetic:
            query_img = sketchify(cv2.flip(query_img, 1))
        query = engine.query_features(query_img)
        aligned += query.face_found
        ranked = sorted(ids, key=lambda g: engine.score(query, gallery[g])[0], reverse=True)
        position = ranked.index(identity)
        rank1 += position == 0
        rank5 += position < 5
    n = len(ids)
    report = {"pairs": n, "rank1": round(rank1 / n, 4), "rank5": round(rank5 / n, 4),
              "landmarks_found": round(aligned / n, 4), "mode": "synthetic" if args.synthetic else "real sketches"}
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
