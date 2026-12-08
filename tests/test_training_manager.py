import json
import threading
from types import SimpleNamespace

from emergency_vehicle.training_manager import TrainingJobManager


def test_stale_stopping_job_is_reconciled_and_does_not_block_start(tmp_path, monkeypatch):
    manager = TrainingJobManager(tmp_path)
    stale_id = "21e47a688239"
    stale_dir = manager.jobs_root / stale_id
    stale_dir.mkdir(parents=True)
    (stale_dir / "job.json").write_text(json.dumps({"jobId": stale_id}), encoding="utf-8")
    (stale_dir / "manager.json").write_text(
        json.dumps({"status": "stopping"}), encoding="utf-8"
    )
    (stale_dir / "stop").touch()

    state = manager.job(stale_id)

    assert state["status"] == "failed"
    assert "ended before its status was recorded" in state["error"]

    started = threading.Event()

    def record_start(job_id, command):
        assert job_id == "newjob123456"
        assert command == []
        started.set()

    monkeypatch.setattr(manager, "_run", record_start)
    result = manager.start("newjob123456", [], {"phase": 1})

    assert result["status"] == "starting"
    assert started.wait(timeout=1)


def test_stop_preserves_process_id_for_later_recovery(tmp_path):
    manager = TrainingJobManager(tmp_path)
    job_id = "activejob123"
    job_dir = manager.jobs_root / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "job.json").write_text(json.dumps({"jobId": job_id}), encoding="utf-8")
    (job_dir / "manager.json").write_text(
        json.dumps({"status": "running", "pid": 12345}), encoding="utf-8"
    )
    manager._active_id = job_id
    manager._process = SimpleNamespace(poll=lambda: None)

    result = manager.stop(job_id)
    state = json.loads((job_dir / "manager.json").read_text(encoding="utf-8"))

    assert result["status"] == "stopping"
    assert state == {"status": "stopping", "pid": 12345}
