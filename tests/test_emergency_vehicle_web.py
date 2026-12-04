import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from emergency_vehicle import web


@pytest.fixture
def server(tmp_path, monkeypatch):
    data_root = tmp_path / "data"
    image_path = data_root / "images" / "train" / "car.jpg"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(b"test image")
    static_root = tmp_path / "static"
    static_root.mkdir()
    (static_root / "index.html").write_text("<html>annotation app</html>", encoding="utf-8")
    monkeypatch.setattr(web, "DATA_ROOT", data_root)
    monkeypatch.setattr(web, "STATIC_ROOT", static_root)

    instance = ThreadingHTTPServer(("127.0.0.1", 0), web._Handler)
    threading.Thread(target=instance.serve_forever, daemon=True).start()
    instance.address = f"http://127.0.0.1:{instance.server_address[1]}"
    yield instance
    instance.shutdown()
    instance.server_close()


def _request(server, path, payload=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"} if data is not None else {}
    request = urllib.request.Request(server.address + path, data=data, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def test_annotation_page_lists_images_and_serves_local_photo(server):
    status, page = _request(server, "/")
    assert status == 200 and b"annotation app" in page
    status, images = _request(server, "/api/images?split=train")
    assert status == 200
    assert json.loads(images)["images"] == ["car.jpg"]
    status, photo = _request(server, "/api/image?split=train&name=car.jpg")
    assert status == 200 and photo == b"test image"


def test_save_writes_yolo_labels_and_returns_them(server):
    boxes = [{"classId": 2, "x": 0.5, "y": 0.5, "width": 0.4, "height": 0.3}]
    status, body = _request(server, "/api/save", {
        "split": "train",
        "name": "car.jpg",
        "boxes": boxes,
    })
    assert status == 200
    assert json.loads(body) == {"saved": True, "count": 1}
    label_file = web.DATA_ROOT / "labels" / "train" / "car.txt"
    assert label_file.read_text(encoding="utf-8") == "2 0.500000 0.500000 0.400000 0.300000\n"
    status, body = _request(server, "/api/labels?split=train&name=car.jpg")
    assert status == 200
    labels = json.loads(body)
    assert labels["boxes"] == boxes
    assert labels["reviewed"] is True
    assert labels["draft"] is False


def test_save_requires_explicit_overwrite_for_existing_label(server):
    label_path = web.DATA_ROOT / "labels" / "train" / "car.txt"
    label_path.parent.mkdir(parents=True)
    original = "3 0.500000 0.500000 0.800000 0.600000\n"
    label_path.write_text(original, encoding="utf-8")
    replacement = [{"classId": 1, "x": 0.5, "y": 0.5, "width": 0.4, "height": 0.3}]

    status, body = _request(server, "/api/save", {
        "split": "train",
        "name": "car.jpg",
        "boxes": replacement,
    })
    assert status == 409
    assert label_path.read_text(encoding="utf-8") == original

    status, body = _request(server, "/api/save", {
        "split": "train",
        "name": "car.jpg",
        "boxes": replacement,
        "overwriteExisting": True,
    })
    assert status == 200
    assert label_path.read_text(encoding="utf-8").startswith("1 ")


def test_existing_machine_labels_are_marked_as_drafts(server):
    labels_dir = web.DATA_ROOT / "labels" / "train"
    labels_dir.mkdir(parents=True)
    (labels_dir / "car.txt").write_text("3 0.500000 0.500000 0.800000 0.600000\n", encoding="utf-8")

    status, body = _request(server, "/api/labels?split=train&name=car.jpg")
    assert status == 200
    labels = json.loads(body)
    assert labels["draft"] is True
    assert labels["reviewed"] is False


def test_auto_label_saves_draft_with_selected_folder_class(server, monkeypatch):
    detection = [{
        "classId": 3,
        "x": 0.5,
        "y": 0.5,
        "width": 0.8,
        "height": 0.6,
        "name": "car",
        "confidence": 0.91,
    }]
    monkeypatch.setattr(web, "_predict", lambda path, kind: detection.copy())
    status, body = _request(server, "/api/auto-label", {
        "split": "train",
        "name": "car.jpg",
        "classId": 2,
    })
    assert status == 200
    result = json.loads(body)
    assert result["draft"] is True
    assert result["boxes"] == [{
        "classId": 2,
        "x": 0.5,
        "y": 0.5,
        "width": 0.8,
        "height": 0.6,
        "confidence": 0.91,
    }]
    assert result["saved"] is True
    assert result["hasExistingLabels"] is False
    assert not (web.DATA_ROOT / "labels" / "train" / "car.txt").exists()
    status, body = _request(server, "/api/labels?split=train&name=car.jpg")
    assert status == 200
    assert json.loads(body)["boxes"] == result["boxes"]


def test_auto_label_keeps_existing_draft_without_explicit_replacement(server, monkeypatch):
    existing = [{
        "classId": 1,
        "x": 0.5,
        "y": 0.5,
        "width": 0.4,
        "height": 0.3,
    }]
    web._write_draft("train", "car.jpg", existing, 1)
    monkeypatch.setattr(web, "_predict", lambda *_: pytest.fail("existing draft should be kept"))
    status, body = _request(server, "/api/auto-label", {
        "split": "train",
        "name": "car.jpg",
        "classId": 0,
    })
    assert status == 200
    result = json.loads(body)
    assert result["skipped"] is True
    assert result["boxes"] == existing


def test_auto_label_never_replaces_existing_yolo_annotations(server, monkeypatch):
    label_path = web.DATA_ROOT / "labels" / "train" / "car.txt"
    label_path.parent.mkdir(parents=True)
    original = "3 0.500000 0.500000 0.800000 0.600000\n"
    label_path.write_text(original, encoding="utf-8")
    monkeypatch.setattr(web, "_predict", lambda path, kind: [{
        "classId": 3,
        "x": 0.5,
        "y": 0.5,
        "width": 0.4,
        "height": 0.3,
        "confidence": 0.9,
    }])

    status, body = _request(server, "/api/auto-label", {
        "split": "train",
        "name": "car.jpg",
        "classId": 1,
    })
    assert status == 200
    result = json.loads(body)
    assert result["hasExistingLabels"] is True
    assert result["boxes"][0]["classId"] == 1
    assert label_path.read_text(encoding="utf-8") == original
    assert web._draft_path("train", "car.jpg").is_file()


def test_no_detection_draft_is_visible_in_gallery_and_progress(server, monkeypatch):
    monkeypatch.setattr(web, "_predict", lambda path, kind: [])
    status, body = _request(server, "/api/auto-label", {
        "split": "train",
        "name": "car.jpg",
        "classId": 0,
    })
    assert status == 200
    assert json.loads(body)["noVehicleDetected"] is True

    status, body = _request(server, "/api/gallery?split=train")
    assert status == 200
    item = json.loads(body)["images"][0]
    assert item["noVehicleDetected"] is True
    assert item["boxes"] == []

    status, body = _request(server, "/api/progress?split=train")
    assert status == 200
    progress = json.loads(body)
    assert progress["draftImages"] == 1
    assert progress["noVehicleDetectedImages"] == 1
    assert len(progress["classes"]) == len(web.CLASS_NAMES)

    status, body = _request(server, "/api/approve", {
        "split": "train",
        "names": ["car.jpg"],
        "overwriteExisting": False,
    })
    assert status == 200
    status, body = _request(server, "/api/gallery?split=train")
    assert status == 200
    item = json.loads(body)["images"][0]
    assert item["reviewed"] is True
    assert item["noVehicleDetected"] is True


def test_bulk_approval_preserves_existing_labels_until_overwrite_is_explicit(server):
    label_path = web.DATA_ROOT / "labels" / "train" / "car.txt"
    label_path.parent.mkdir(parents=True)
    original = "3 0.500000 0.500000 0.800000 0.600000\n"
    label_path.write_text(original, encoding="utf-8")
    draft = [{
        "classId": 1,
        "x": 0.5,
        "y": 0.5,
        "width": 0.4,
        "height": 0.3,
    }]
    web._write_draft("train", "car.jpg", draft, 1)

    status, body = _request(server, "/api/approve", {
        "split": "train",
        "names": ["car.jpg"],
        "overwriteExisting": False,
    })
    assert status == 200
    assert json.loads(body)["skippedExisting"] == ["car.jpg"]
    assert label_path.read_text(encoding="utf-8") == original
    assert not web._approved_keys()

    status, body = _request(server, "/api/approve", {
        "split": "train",
        "names": ["car.jpg"],
        "overwriteExisting": True,
    })
    assert status == 200
    assert json.loads(body)["approved"] == ["car.jpg"]
    assert label_path.read_text(encoding="utf-8").startswith("1 ")
    assert "train/car.txt" in web._approved_keys()
    assert not web._draft_path("train", "car.jpg").exists()


def test_approving_existing_unreviewed_labels_does_not_rewrite_them(server):
    label_path = web.DATA_ROOT / "labels" / "train" / "car.txt"
    label_path.parent.mkdir(parents=True)
    original = "3 0.500000 0.500000 0.800000 0.600000\n"
    label_path.write_text(original, encoding="utf-8")

    status, body = _request(server, "/api/approve", {
        "split": "train",
        "names": ["car.jpg"],
        "overwriteExisting": False,
    })
    assert status == 200
    assert json.loads(body)["approved"] == ["car.jpg"]
    assert label_path.read_text(encoding="utf-8") == original
    assert "train/car.txt" in web._approved_keys()


def test_invalid_existing_annotation_is_reported_and_not_approved(server):
    label_path = web.DATA_ROOT / "labels" / "train" / "car.txt"
    label_path.parent.mkdir(parents=True)
    original = "3 0.990000 0.500000 0.400000 0.300000\n"
    label_path.write_text(original, encoding="utf-8")

    status, body = _request(server, "/api/gallery?split=train")
    assert status == 200
    item = json.loads(body)["images"][0]
    assert item["status"] == "invalid"
    assert "fit inside" in item["annotationError"]

    status, body = _request(server, "/api/approve", {
        "split": "train",
        "names": ["car.jpg"],
        "overwriteExisting": False,
    })
    assert status == 200
    assert json.loads(body)["skippedInvalid"] == ["car.jpg"]
    assert label_path.read_text(encoding="utf-8") == original
    assert not web._approved_keys()


@pytest.mark.parametrize(
    "box",
    [
        {"classId": 4, "x": 0.5, "y": 0.5, "width": 0.4, "height": 0.3},
        {"classId": 0, "x": 0.9, "y": 0.5, "width": 0.4, "height": 0.3},
    ],
)
def test_save_rejects_invalid_class_or_out_of_image_box(server, box):
    status, body = _request(server, "/api/save", {
        "split": "train",
        "name": "car.jpg",
        "boxes": [box],
    })
    assert status == 400
    assert "error" in json.loads(body)
    assert not (web.DATA_ROOT / "labels" / "train" / "car.txt").exists()


def test_image_endpoint_rejects_path_traversal(server):
    status, body = _request(server, "/api/image?split=train&name=..%5C..%5Csecret.jpg")
    assert status == 400
    assert "error" in json.loads(body)
