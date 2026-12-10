import numpy as np
import pytest
from conftest import FACE_A, FACE_B, FACE_C, composite, png_bytes

from third_eye.services import recognition_service, record_service, user_service
from third_eye.services.record_service import RecordError
from third_eye.vision.descriptors import hog_descriptor, lbp_descriptor
from third_eye.vision.imaging import ImageError, decode_image, is_sketch_like, pil_to_bgr, sketchify
from third_eye.vision.matcher import LocalRecognitionEngine


def test_descriptors_are_normalised():
    face = np.random.default_rng(0).integers(0, 255, (112, 112, 3), dtype=np.uint8)
    for vector in (hog_descriptor(face), lbp_descriptor(face)):
        assert abs(np.linalg.norm(vector) - 1) < 1e-4


def test_sketchify_output_is_grey_and_sketch_like():
    photo = np.zeros((200, 200, 3), np.uint8)
    photo[:] = (40, 120, 200)
    photo[60:140, 60:140] = (10, 30, 60)
    sketch = sketchify(photo)
    assert sketch.shape == photo.shape
    assert np.array_equal(sketch[..., 0], sketch[..., 1])
    assert not is_sketch_like(photo)


def test_decode_rejects_non_images():
    with pytest.raises(ImageError):
        decode_image(b"definitely not an image")


def test_local_engine_ranks_the_right_face_first():
    engine = LocalRecognitionEngine()
    gallery = {name: engine.gallery_features(pil_to_bgr(composite(assets)))
               for name, assets in {"A": FACE_A, "B": FACE_B, "C": FACE_C}.items()}
    query = engine.query_features(pil_to_bgr(composite(FACE_A, dx=8)))
    assert query.face_found and query.is_sketch
    scores = {name: engine.score(query, feats)[0] for name, feats in gallery.items()}
    assert max(scores, key=scores.get) == "A"
    assert scores["A"] > 0.8


def test_record_lifecycle_and_search(fresh_db):
    admin = user_service.create_user("a@police.gov", "A D", "Secret123", "admin")
    created = {}
    for name, assets in {"Alpha One": FACE_A, "Bravo Two": FACE_B, "Charlie Three": FACE_C}.items():
        result = record_service.create_record({"full_name": name, "crime": "test"}, png_bytes(composite(assets)),
                                              actor=admin)
        assert result.face_found and result.aws_message is None
        assert record_service.photo_file(result.record).exists()
        created[name] = result.record
    assert created["Alpha One"].record_code == "TE-00001"
    assert len(record_service.gallery()) == 3
    assert [r.full_name for r in record_service.list_records("bravo")] == ["Bravo Two"]

    outcomes = recognition_service.search(png_bytes(composite(FACE_B, dx=-6)), ["local"], actor=admin)
    local = outcomes["local"]
    assert local.best.record.full_name == "Bravo Two" and local.is_confident
    assert len(local.matches) == 3

    record_service.update_record(created["Bravo Two"].id, {"full_name": "Bravo Renamed", "status": "arrested"},
                                 actor=admin)
    assert record_service.get_record(created["Bravo Two"].id).status == "arrested"

    record_service.delete_record(created["Alpha One"].id, actor=admin)
    assert not record_service.photo_file(created["Alpha One"]).exists()
    assert len(record_service.gallery()) == 2


def test_record_validation(fresh_db):
    with pytest.raises(RecordError):
        record_service.create_record({"full_name": "X"}, png_bytes(composite(FACE_A)))
    with pytest.raises(RecordError):
        record_service.create_record({"full_name": "Valid Name", "age": 300}, png_bytes(composite(FACE_A)))
    with pytest.raises(ImageError):
        record_service.create_record({"full_name": "Valid Name"}, b"not an image")
