import hashlib
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from emergency_vehicle import web


def _multipart_request(server, path, fields, files):
    boundary = "test-boundary-9876"
    parts = []
    for name, value in fields.items():
        parts.extend([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
            str(value).encode(),
            b"\r\n",
        ])
    for field_name, filename, content in files:
        parts.extend([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'.encode(),
            b"Content-Type: image/jpeg\r\n\r\n",
            content,
            b"\r\n",
        ])
    parts.append(f"--{boundary}--\r\n".encode())
    request = urllib.request.Request(
        server.address + path,
        data=b"".join(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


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


def test_class_filter_and_statistics_use_import_class_metadata(server):
    second_image = web.DATA_ROOT / "images" / "train" / "ambulance.jpg"
    second_image.write_bytes(b"ambulance image")
    manifest = web.dataset_manager.load_manifest(web.DATA_ROOT)
    manifest["images"]["train/ambulance.jpg"] = {"sourceClass": 0}
    web.dataset_manager.save_manifest(web.DATA_ROOT, manifest)

    status, body = _request(server, "/api/images?split=train&classId=0")
    assert status == 200
    assert json.loads(body)["images"] == ["ambulance.jpg"]

    status, body = _request(server, "/api/stats")
    assert status == 200
    stats = json.loads(body)
    assert stats["classes"][0]["totalImportedImages"] == 1
    assert stats["classes"][3]["totalImportedImages"] == 1
    assert stats["overall"]["totalImportedImages"] == 2
    assert stats["overall"]["unannotatedImages"] == 2


def test_training_start_endpoint_only_builds_requested_job(server, monkeypatch, tmp_path):
    captured = {}

    class FakeTrainingManager:
        jobs_root = tmp_path / "jobs"

        def start(self, job_id, command, metadata):
            captured.update(job_id=job_id, command=command, metadata=metadata)
            return {"jobId": job_id, "status": "starting"}

    monkeypatch.setattr(web, "_training", FakeTrainingManager())
    status, body = _request(server, "/api/training/start", {
        "baseModel": "yolo11n.pt",
        "startingCheckpoint": "base:yolo11n.pt",
        "phase": 2,
        "epochs": 4,
        "batchSize": 8,
        "imageSize": 640,
        "device": "cpu",
        "patience": 2,
    })

    assert status == 202
    assert json.loads(body)["status"] == "starting"
    assert "--phase" in captured["command"]
    assert captured["command"][captured["command"].index("--phase") + 1] == "2"
    assert captured["metadata"]["phase"] == 2
    assert captured["metadata"]["output"] != str(web.ROOT / "models" / "best.pt")


def test_checkpoint_list_does_not_expose_plate_checkpoint(server):
    status, body = _request(server, "/api/checkpoints")
    assert status == 200
    checkpoints = json.loads(body)["checkpoints"]
    assert {item["id"] for item in checkpoints if item["kind"] == "pretrained"} == {
        "base:yolo11n.pt",
        "base:yolo11s.pt",
    }
    assert all("models/best.pt" not in item.get("path", "") for item in checkpoints)


def test_duplicate_check_is_read_only_and_import_keeps_class_ownership(server, monkeypatch):
    def fake_signature(data):
        digest = hashlib.sha256(data).hexdigest()
        phash = "0000000000000000" if data == b"test image" else "ffffffffffffffff"
        return digest, phash

    monkeypatch.setattr(web.dataset_manager, "_signature", fake_signature)
    checked = web.dataset_manager.check_images(
        web.DATA_ROOT,
        [("copy.jpg", b"test image"), ("police.jpg", b"new image")],
        lambda split, name: web._source_class(split, name),
    )
    assert [item["status"] for item in checked] == ["duplicate", "ready"]
    assert not (web.DATA_ROOT / "images" / "val").exists()

    imported = web.dataset_manager.import_images(
        web.DATA_ROOT,
        [("police.jpg", b"new image")],
        1,
        {"train": 0.7, "val": 0.2, "test": 0.1},
        lambda split, name: web._source_class(split, name),
    )
    assert imported[0]["status"] == "imported"
    manifest = web.dataset_manager.load_manifest(web.DATA_ROOT)
    key = f'{imported[0]["split"]}/{imported[0]["storedName"]}'
    assert manifest["images"][key]["sourceClass"] == 1


def test_multipart_import_check_and_import_routes(server, monkeypatch):
    observed = {}

    def check(root, files, source_class):
        observed["checked"] = files
        return [{"filename": files[0][0], "status": "ready"}]

    def import_files(root, files, class_id, ratios, source_class):
        observed["imported"] = (files, class_id, ratios)
        return [{"filename": files[0][0], "status": "imported", "split": "val"}]

    monkeypatch.setattr(web.dataset_manager, "check_images", check)
    monkeypatch.setattr(web.dataset_manager, "import_images", import_files)
    image = ("files", "folder\\sample.jpg", b"sample bytes")
    status, body = _multipart_request(server, "/api/import/check", {}, [image])
    assert status == 200
    assert json.loads(body)["results"][0]["status"] == "ready"
    assert observed["checked"] == [("foldersample.jpg", b"sample bytes")]

    status, body = _multipart_request(
        server,
        "/api/import",
        {"classId": 1, "ratios": json.dumps({"train": 0.7, "val": 0.2, "test": 0.1})},
        [image],
    )
    assert status == 200
    assert json.loads(body)["results"][0]["split"] == "val"
    assert observed["imported"][1] == 1
    assert observed["imported"][2] == {"train": 0.7, "val": 0.2, "test": 0.1}


def test_model_test_endpoint_passes_checkpoint_and_confidence(server, monkeypatch):
    observed = {}

    def predict(image, model_kind, confidence, checkpoint_id):
        observed.update(
            image=image,
            model_kind=model_kind,
            confidence=confidence,
            checkpoint_id=checkpoint_id,
        )
        return [{"classId": 1, "confidence": confidence}]

    monkeypatch.setattr(web, "_predict", predict)
    status, body = _request(server, "/api/test", {
        "split": "train",
        "name": "car.jpg",
        "model": "pretrained",
        "checkpointId": "base:yolo11n.pt",
        "confidence": 0.6,
    })
    assert status == 200
    assert json.loads(body)["detections"][0]["confidence"] == 0.6
    assert observed["image"].name == "car.jpg"
    assert observed["model_kind"] == "pretrained"
    assert observed["confidence"] == 0.6
    assert observed["checkpoint_id"] == "base:yolo11n.pt"


def test_testing_corrections_are_saved_outside_training_splits(server, monkeypatch, tmp_path):
    test_image = tmp_path / "outside-test.jpg"
    test_image.write_bytes(b"uploaded test image")
    monkeypatch.setattr(web, "_test_image_path", lambda test_id: test_image)
    original_training_images = list((web.DATA_ROOT / "images" / "train").iterdir())
    boxes = [{
        "classId": 2,
        "x": 0.5,
        "y": 0.5,
        "width": 0.4,
        "height": 0.3,
    }]
    status, body = _multipart_request(
        server,
        "/api/candidate",
        {"testId": "a" * 24, "classId": 2, "boxes": json.dumps(boxes)},
        [],
    )
    assert status == 200
    result = json.loads(body)
    assert result["status"] == "candidate-not-in-dataset"
    candidates = web.DATA_ROOT / "candidates"
    assert (candidates / result["image"]).read_bytes() == b"uploaded test image"
    assert (candidates / result["labels"]).read_text(encoding="utf-8").startswith("2 ")
    assert list((web.DATA_ROOT / "images" / "train").iterdir()) == original_training_images


def test_reviewed_snapshot_filters_phase_classes_and_unreviewed_labels(tmp_path):
    root = tmp_path / "source"
    for split in ("train", "val", "test"):
        (root / "images" / split).mkdir(parents=True)
        (root / "labels" / split).mkdir(parents=True)
    (root / "images" / "train" / "ordinary.jpg").write_bytes(b"ordinary")
    (root / "images" / "train" / "police.jpg").write_bytes(b"police")
    (root / "images" / "train" / "draft.jpg").write_bytes(b"draft")
    (root / "labels" / "train" / "ordinary.txt").write_text(
        "3 0.5 0.5 0.4 0.3\n", encoding="utf-8"
    )
    (root / "labels" / "train" / "police.txt").write_text(
        "1 0.5 0.5 0.4 0.3\n", encoding="utf-8"
    )
    (root / "labels" / "train" / "draft.txt").write_text(
        "0 0.5 0.5 0.4 0.3\n", encoding="utf-8"
    )
    (root / "labels" / ".approved.json").write_text(
        json.dumps(["train/ordinary.txt", "train/police.txt"]), encoding="utf-8"
    )

    snapshot = tmp_path / "snapshot"
    summary = web.dataset_manager.create_reviewed_snapshot(root, snapshot, phase=2)
    assert summary["images"]["train"] == 2
    assert summary["boxes"]["voertuig"] == 1
    assert summary["boxes"]["politie"] == 1
    assert not (snapshot / "images" / "train" / "draft.jpg").exists()
    assert (snapshot / "labels" / "train" / "police.txt").read_text(
        encoding="utf-8"
    ).startswith("1 ")


def test_saved_edge_box_remains_valid_for_training_snapshot(server, tmp_path):
    web._save_labels("train", "car.jpg", [{
        "classId": 2,
        "x": 0.4976914,
        "y": 0.493486,
        "width": 0.9953828,
        "height": 0.690735,
    }])

    snapshot = tmp_path / "edge-box-snapshot"
    summary = web.dataset_manager.create_reviewed_snapshot(
        web.DATA_ROOT,
        snapshot,
        phase=4,
    )

    assert summary["boxes"]["brandweer"] == 1
    assert (snapshot / "labels" / "train" / "car.txt").read_text(
        encoding="utf-8"
    ) == "2 0.497691 0.493486 0.995382 0.690735\n"


def test_evaluation_worker_publishes_completed_result(monkeypatch, tmp_path):
    output_path = tmp_path / "evaluation.json"
    log_path = tmp_path / "evaluation.log"
    published = {}
    monkeypatch.setattr(web, "_evaluation_jobs", published)

    class FakeProcess:
        def wait(self):
            output_path.write_text('{"precision": 0.9}', encoding="utf-8")
            return 0

    monkeypatch.setattr(web.subprocess, "Popen", lambda *args, **kwargs: FakeProcess())
    web._evaluation_worker("a" * 24, ["fake-evaluator"], output_path, log_path)

    assert published["a" * 24]["status"] == "completed"
    assert published["a" * 24]["result"] == {"precision": 0.9}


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
