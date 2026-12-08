"""Launch and monitor explicitly requested training subprocesses."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path


class TrainingJobManager:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.jobs_root = self.root / "runs" / "emergency_vehicle" / "jobs"
        self._lock = threading.RLock()
        self._active_id: str | None = None
        self._process: subprocess.Popen | None = None
        self._stop_requested_at: float | None = None

    def _job_dir(self, job_id: str) -> Path:
        if not job_id.isalnum():
            raise ValueError("Invalid training job ID.")
        return self.jobs_root / job_id

    @staticmethod
    def _write_json(path: Path, value: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, path)

    def start(self, job_id: str, command: list[str], metadata: dict) -> dict:
        with self._lock:
            if not job_id.isalnum():
                raise ValueError("Invalid training job ID.")
            if self.jobs_root.is_dir():
                for existing_dir in self.jobs_root.iterdir():
                    if not existing_dir.is_dir() or self._read_json(existing_dir / "job.json") is None:
                        continue
                    state = self._reconcile(
                        existing_dir.name,
                        self._read_json(existing_dir / "manager.json") or {},
                    )
                    if state.get("status") in {"starting", "running", "stopping"}:
                        raise RuntimeError("A training job is already running.")
            job_dir = self._job_dir(job_id)
            job_dir.mkdir(parents=True, exist_ok=False)
            self._write_json(job_dir / "job.json", {
                **metadata,
                "jobId": job_id,
                "command": command,
                "createdAt": time.time(),
            })
            self._write_json(job_dir / "manager.json", {"status": "starting"})
            self._active_id = job_id
            self._stop_requested_at = None
            thread = threading.Thread(
                target=self._run,
                args=(job_id, command),
                name=f"emergency-training-{job_id}",
                daemon=True,
            )
            thread.start()
        return {"jobId": job_id, "status": "starting"}

    @staticmethod
    def _pid_is_running(pid: object) -> bool:
        if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
            return False
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False
        return True

    @staticmethod
    def _read_json(path: Path) -> dict | None:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return value if isinstance(value, dict) else None

    def _finish(self, job_id: str, return_code: int | None) -> dict:
        job_dir = self._job_dir(job_id)
        progress = self._read_json(job_dir / "progress.json") or {}
        requested_stop = (job_dir / "stop").exists()
        status = "failed" if return_code is None else (
            "stopped" if requested_stop
            else "completed" if return_code == 0
            else "failed"
        )
        state = {
            **progress,
            "status": status,
            "completedAt": time.time(),
        }
        if return_code is not None:
            state["returnCode"] = return_code
        else:
            state["error"] = "Training process ended before its status was recorded."
        self._write_json(job_dir / "manager.json", state)
        if self._active_id == job_id:
            self._active_id = None
            self._process = None
            self._stop_requested_at = None
        return state

    def _reconcile(self, job_id: str, state: dict) -> dict:
        if state.get("status") not in {"starting", "running", "stopping"}:
            return state
        process = self._process if self._active_id == job_id else None
        if process is not None:
            return_code = process.poll()
            return state if return_code is None else self._finish(job_id, return_code)
        if self._active_id == job_id and state.get("status") in {"starting", "stopping"}:
            return state
        if self._pid_is_running(state.get("pid")):
            return state
        return self._finish(job_id, None)

    def _run(self, job_id: str, command: list[str]) -> None:
        job_dir = self._job_dir(job_id)
        log_path = job_dir / "train.log"
        try:
            with log_path.open("ab") as log:
                process = subprocess.Popen(
                    command,
                    cwd=self.root,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,
                )
                with self._lock:
                    self._process = process
                    self._write_json(job_dir / "manager.json", {
                        "status": "running",
                        "pid": process.pid,
                    })
                while process.poll() is None:
                    with self._lock:
                        stop_at = self._stop_requested_at
                    if stop_at is not None and time.monotonic() - stop_at > 90:
                        process.terminate()
                        break
                    time.sleep(0.25)
                return_code = process.wait()
            with self._lock:
                self._finish(job_id, return_code)
        except OSError as exc:
            self._write_json(job_dir / "manager.json", {
                "status": "failed",
                "error": str(exc),
                "completedAt": time.time(),
            })
        finally:
            with self._lock:
                self._process = None
                self._stop_requested_at = None
                if self._active_id == job_id:
                    self._active_id = None

    def stop(self, job_id: str | None = None) -> dict:
        with self._lock:
            target_id = job_id or self._active_id
            if not target_id:
                raise ValueError("There is no training job to stop.")
            job_dir = self._job_dir(target_id)
            state = self._reconcile(
                target_id,
                self._read_json(job_dir / "manager.json") or {},
            )
            if state.get("status") not in {"starting", "running", "stopping"}:
                raise ValueError("That training job is not running.")
            (job_dir / "stop").touch()
            self._stop_requested_at = time.monotonic()
            self._write_json(job_dir / "manager.json", {**state, "status": "stopping"})
        return {"jobId": target_id, "status": "stopping"}

    def job(self, job_id: str) -> dict:
        job_dir = self._job_dir(job_id)
        metadata = self._read_json(job_dir / "job.json")
        if metadata is None:
            raise FileNotFoundError(f"Training job not found: {job_id}")
        with self._lock:
            state = self._reconcile(
                job_id,
                self._read_json(job_dir / "manager.json") or {},
            )
        progress = self._read_json(job_dir / "progress.json") or {}
        state = {**progress, **state}
        log_path = job_dir / "train.log"
        if log_path.is_file():
            with log_path.open("r", encoding="utf-8", errors="replace") as log:
                state["logs"] = "".join(log.readlines()[-80:])
        else:
            state["logs"] = ""
        state.update({
            "jobId": job_id,
            "phase": metadata.get("phase"),
            "output": metadata.get("output"),
            "resumeFrom": metadata.get("resumeFrom"),
        })
        return state

    def latest(self) -> dict:
        if not self.jobs_root.is_dir():
            return {"status": "idle", "logs": ""}
        jobs = sorted(
            (path for path in self.jobs_root.iterdir() if path.is_dir()),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        for path in jobs:
            if self._read_json(path / "job.json") is not None:
                return self.job(path.name)
        return {"status": "idle", "logs": ""}

    def list_jobs(self) -> list[dict]:
        if not self.jobs_root.is_dir():
            return []
        jobs = sorted(
            (path for path in self.jobs_root.iterdir() if path.is_dir()),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        results = []
        for path in jobs:
            if self._read_json(path / "job.json") is not None:
                item = self.job(path.name)
                results.append({
                    key: item.get(key)
                    for key in ("jobId", "status", "phase", "output", "resumeFrom", "epoch", "epochs")
                })
        return results


def python_command(script: Path, arguments: list[str]) -> list[str]:
    return [sys.executable, "-u", str(script), *arguments]
