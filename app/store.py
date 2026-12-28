from __future__ import annotations

import copy
import json
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from . import config
from .httpkit import resign_image_proxy_url

ID_RE = re.compile(r"^[a-f0-9]{8,32}$")
_write_lock = threading.RLock()


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def valid_id(value: str) -> bool:
    return bool(value and ID_RE.match(value))


def _atomic_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    with _write_lock:
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        last_err: OSError | None = None
        for attempt in range(25):
            try:
                tmp.write_text(payload, encoding="utf-8")
                # On Windows, readers of path can briefly block os.replace.
                # Retry instead of leaving a stale job.json behind.
                os.replace(tmp, path)
                return
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.02 + min(attempt, 10) * 0.015)
            except OSError as exc:
                last_err = exc
                time.sleep(0.02)
            finally:
                if tmp.exists() and attempt == 24:
                    try:
                        tmp.unlink()
                    except OSError:
                        pass
        if last_err:
            raise last_err


class Store:
    def __init__(self):
        config.ensure_dirs()
        self._probe_mem: dict[str, dict] = {}

    # -- probes -----------------------------------------------------------
    def save_probe(self, probe: dict) -> str:
        pid = probe.get("probe_id") or new_id()
        probe["probe_id"] = pid
        self._probe_mem[pid] = copy.deepcopy(probe)
        try:
            _atomic_json(config.PROBE_DIR / f"{pid}.json", probe)
        except OSError:
            pass
        # Keep the cache small.
        try:
            files = sorted(config.PROBE_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
            for old in files[80:]:
                old.unlink(missing_ok=True)
        except OSError:
            pass
        return pid

    def load_probe(self, pid: str) -> dict | None:
        if not valid_id(pid):
            return None
        if pid in self._probe_mem:
            return copy.deepcopy(self._probe_mem[pid])
        path = config.PROBE_DIR / f"{pid}.json"
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if time.time() - float(data.get("created_at") or 0) > 24 * 3600:
            return None
        self._probe_mem[pid] = data
        return copy.deepcopy(data)

    # -- jobs -------------------------------------------------------------
    def job_dir(self, job_id: str) -> Path:
        if not valid_id(job_id):
            raise ValueError("bad job id")
        return config.JOBS_DIR / job_id

    def job_json(self, job_id: str) -> Path:
        return self.job_dir(job_id) / "job.json"

    def create_job(self, probe: dict, options: dict) -> dict:
        job_id = new_id()
        job_dir = self.job_dir(job_id)
        job_dir.mkdir(parents=True, exist_ok=True)
        now = time.time()
        steps: list[dict] = []
        job = {
            "id": job_id,
            "url": probe.get("url") or "",
            "resolved_url": probe.get("resolved_url") or probe.get("url") or "",
            "probe_id": probe.get("probe_id") or "",
            "platform": probe.get("platform") or "generic",
            "platform_name": probe.get("platform_name") or "",
            "platform_mark": probe.get("platform_mark") or "",
            "platform_color": probe.get("platform_color") or "",
            "platform_short": probe.get("platform_short") or "",
            "title": probe.get("title") or "未命名作品",
            "author": probe.get("author_name") or "",
            "cover": probe.get("cover") or "",
            "duration": probe.get("duration") or 0,
            "description": probe.get("description") or "",
            "tags": probe.get("tags") or [],
            "capabilities": probe.get("capabilities") or {},
            "source": probe.get("source") or "",
            "options": options,
            "status": "queued",
            "steps": steps,
            "results": [],
            "progress": {"percent": 0, "stage": "排队中，马上开始…", "detail": ""},
            "error": None,
            "logs": [],
            "created_at": now,
            "updated_at": now,
            "finished_at": 0,
        }
        self.save_job(job)
        return job

    def save_job(self, job: dict) -> None:
        job["updated_at"] = time.time()
        _atomic_json(self.job_json(job["id"]), job)

    def get_job(self, job_id: str) -> dict | None:
        if not valid_id(job_id):
            return None
        path = self.job_json(job_id)
        # On Windows a concurrent os.replace() can briefly make the file
        # unreadable (sharing violation). Retry a few times before reporting 404.
        for attempt in range(7):
            if not path.is_file():
                if attempt < 6:
                    time.sleep(0.025)
                    continue
                return None
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (PermissionError, FileNotFoundError):
                time.sleep(0.025 + attempt * 0.01)
            except Exception:
                time.sleep(0.02)
        return None

    def update_job(self, job_id: str, **fields) -> dict | None:
        job = self.get_job(job_id)
        if not job:
            return None
        job.update(fields)
        self.save_job(job)
        return job

    def list_jobs(self, limit: int = 40) -> list[dict]:
        jobs: list[dict] = []
        if not config.JOBS_DIR.is_dir():
            return jobs
        for d in config.JOBS_DIR.iterdir():
            if not d.is_dir() or not valid_id(d.name):
                continue
            p = d / "job.json"
            if not p.is_file():
                continue
            for attempt in range(4):
                try:
                    job = json.loads(p.read_text(encoding="utf-8"))
                    if isinstance(job, dict) and job.get("id"):
                        jobs.append(job)
                    break
                except (PermissionError, FileNotFoundError):
                    time.sleep(0.02 + attempt * 0.015)
                except Exception:
                    break
        jobs.sort(key=lambda j: float(j.get("created_at") or 0), reverse=True)
        return jobs[:limit]

    def delete_job(self, job_id: str) -> bool:
        if not valid_id(job_id):
            return False
        d = self.job_dir(job_id)
        if not d.exists():
            return False
        # Refuse to touch anything that is not a direct child of JOBS_DIR.
        root = config.JOBS_DIR.resolve()
        target = d.resolve()
        if target.parent != root:
            return False
        shutil.rmtree(target, ignore_errors=False)
        self._probe_mem.pop(job_id, None)
        return True


def public_job(job: dict) -> dict:
    j = copy.deepcopy(job)
    j.pop("logs", None)
    j["active"] = j.get("status") in ("queued", "running")
    # Jobs created before v1.0.7 carry unsigned /api/image URLs; re-sign them
    # on the way out so old job cards keep loading their cover previews.
    if j.get("cover"):
        j["cover"] = resign_image_proxy_url(j["cover"])
    results = []
    for idx, item in enumerate(j.get("results") or []):
        r = dict(item)
        r["url"] = f"/api/jobs/{j['id']}/files/{idx}?inline=1"
        r["download_url"] = f"/api/jobs/{j['id']}/files/{idx}?download=1"
        results.append(r)
    j["results"] = results
    if results:
        j["zip_url"] = f"/api/jobs/{j['id']}/zip"
    return j
