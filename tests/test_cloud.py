"""AWS and Hugging Face integrations, tested offline (stubbed clients - no network, no cost)."""

import boto3
import pytest
from botocore.stub import ANY, Stubber
from PIL import Image

from third_eye.cloud.aws_rekognition import AwsError, AwsFaceService
from third_eye.cloud.huggingface_sketch import SuspectDescription, generate_sketch


@pytest.fixture()
def aws():
    s3 = boto3.client("s3", region_name="ap-south-1")
    rekognition = boto3.client("rekognition", region_name="ap-south-1")
    with Stubber(s3) as s3_stub, Stubber(rekognition) as rek_stub:
        yield AwsFaceService(s3_client=s3, rekognition_client=rekognition), s3_stub, rek_stub


def test_index_record_uploads_then_indexes(aws):
    service, s3_stub, rek_stub = aws
    s3_stub.add_response("put_object", {}, {"Bucket": "test-bucket", "Key": "records/TE-00001.jpg", "Body": b"jpg",
                                            "ContentType": "image/jpeg", "ServerSideEncryption": "AES256"})
    rek_stub.add_response("index_faces", {"FaceRecords": [{"Face": {"FaceId": "face-123"}}]}, {
        "CollectionId": "test-collection",
        "Image": {"S3Object": {"Bucket": "test-bucket", "Name": "records/TE-00001.jpg"}},
        "ExternalImageId": "TE-00001", "MaxFaces": 1, "QualityFilter": "AUTO", "DetectionAttributes": ["DEFAULT"],
    })
    assert service.index_record("TE-00001", b"jpg") == "face-123"


def test_index_record_without_face_raises(aws):
    service, s3_stub, rek_stub = aws
    s3_stub.add_response("put_object", {}, None)
    rek_stub.add_response("index_faces", {"FaceRecords": []}, None)
    with pytest.raises(AwsError, match="usable face"):
        service.index_record("TE-00002", b"jpg")


def test_search_maps_matches(aws):
    service, _, rek_stub = aws
    rek_stub.add_response("search_faces_by_image", {"FaceMatches": [
        {"Similarity": 97.5, "Face": {"FaceId": "f1", "ExternalImageId": "TE-00007"}},
    ]}, {"CollectionId": "test-collection", "Image": {"Bytes": b"q"}, "MaxFaces": 5,
         "FaceMatchThreshold": ANY, "QualityFilter": "NONE"})
    result = service.search(b"q")
    assert result.face_detected and result.matches[0].record_code == "TE-00007"
    assert result.matches[0].similarity == 97.5


def test_search_without_face_is_not_an_error(aws):
    service, _, rek_stub = aws
    rek_stub.add_client_error("search_faces_by_image", service_error_code="InvalidParameterException")
    result = service.search(b"q")
    assert not result.face_detected and not result.matches and "did not detect a face" in result.message


def test_auth_errors_are_explained(aws):
    service, _, rek_stub = aws
    rek_stub.add_client_error("search_faces_by_image", service_error_code="UnrecognizedClientException")
    with pytest.raises(AwsError, match="credentials"):
        service.search(b"q")


def test_prompt_contains_witness_details():
    prompt = SuspectDescription(gender="man", age_range="middle-aged", hair="short curly", eyes="narrow",
                                marks="scar on left cheek", accessories=["spectacles"]).to_prompt()
    for text in ("forensic", "pencil", "middle-aged man", "short curly hair", "narrow eyes",
                 "scar on left cheek", "spectacles"):
        assert text in prompt


class _FakeClient:
    def __init__(self):
        self.calls = []

    def text_to_image(self, prompt, **kwargs):
        self.calls.append((prompt, kwargs))
        return Image.new("RGB", (64, 80), (200, 120, 60))


def test_generate_sketch_post_processes_and_omits_negative_prompt_for_flux():
    client = _FakeClient()
    image, prompt = generate_sketch(SuspectDescription(gender="woman"), model="black-forest-labs/FLUX.1-schnell",
                                    seed=7, client=client)
    _, kwargs = client.calls[0]
    assert "negative_prompt" not in kwargs and kwargs["seed"] == 7
    r, g, b = image.getpixel((10, 10))
    assert r == g == b  # converted to greyscale sketch

    generate_sketch(SuspectDescription(), model="stabilityai/stable-diffusion-xl-base-1.0", client=client)
    assert "negative_prompt" in client.calls[1][1]
