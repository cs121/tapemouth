import os
from pathlib import Path

from models.render_job import RenderJob
from services.storage import atomic_write


class JobHistory:
    def __init__(self, root: Path):
        self.root = root
        self.owner = None

    def open(self):
        self.root.mkdir(parents=True, exist_ok=True)
        owner = (self.root / ".owner").open("a+b")
        try:
            if os.name == "nt":
                import msvcrt

                owner.seek(0)
                msvcrt.locking(owner.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            owner.close()
            raise RuntimeError(f"Another process is using the {self.root.name} job history.") from exc
        self.owner = owner
        try:
            paths = sorted(self.root.glob("*.json"), key=lambda path: path.stat().st_mtime_ns)
            jobs = []
            for path in paths:
                job = RenderJob.model_validate_json(path.read_bytes())
                if job.status in ("queued", "processing"):
                    job.status = "failed"
                    job.error = "Render process stopped before this job finished."
                    self.save(job)
                jobs.append(job)
            return jobs
        except Exception:
            self.close()
            raise

    def save(self, job):
        atomic_write(self.root / f"{job.job_id}.json", job.model_dump_json().encode())

    def discard(self, job_id):
        (self.root / f"{job_id}.json").unlink(missing_ok=True)

    def close(self):
        if self.owner is not None:
            self.owner.close()
            self.owner = None

