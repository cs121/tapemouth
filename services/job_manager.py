from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore, Event, Lock

from audio.cancellation import RenderCancelled
from models.render_job import RenderJob
from services.job_history import JobHistory


class JobManager:
    def __init__(self, workstation, workers=2, capacity=16, history=None):
        self.workstation = workstation
        self.executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="render")
        self.slots = BoundedSemaphore(capacity)
        self.jobs = {}
        self.lock = Lock()
        self.history = JobHistory(history) if history is not None else None

    def open_history(self):
        if self.history is not None:
            self.jobs.update((job.job_id, (job, Event())) for job in self.history.open())

    def persist(self, job):
        if self.history is not None:
            self.history.save(job)

    def submit(self, request, parent=None, target=None):
        with self.lock:
            if not self.slots.acquire(blocking=False):
                raise OverflowError("Render queue is full.")
            if len(self.jobs) >= 256:
                oldest = next((key for key, (job, _) in self.jobs.items()
                               if job.status not in ("queued", "processing")), None)
                if oldest is not None:
                    try:
                        if self.history is not None:
                            self.history.discard(oldest)
                    except OSError:
                        self.slots.release()
                        raise
                    del self.jobs[oldest]
            job = RenderJob()
            cancel = Event()
            self.jobs[job.job_id] = job, cancel
            try:
                self.persist(job)
                future = self.executor.submit(self._run, job, cancel, request, parent, target)
            except (OSError, RuntimeError):
                del self.jobs[job.job_id]
                self.slots.release()
                raise
            future.add_done_callback(self._release_slot)
            return job.model_copy(deep=True)

    def _release_slot(self, _future):
        self.slots.release()

    def get(self, job_id):
        with self.lock:
            return self.jobs[job_id][0].model_copy(deep=True)

    def list(self):
        with self.lock:
            return [job.model_copy(deep=True) for job, _ in reversed(self.jobs.values())]

    def cancel(self, job_id):
        with self.lock:
            job, cancel = self.jobs[job_id]
            if job.status in ("queued", "processing"):
                cancel.set()
                if job.status == "queued":
                    job.status = "cancelled"
                    self.persist(job)
            return job.model_copy(deep=True)

    def close(self):
        with self.lock:
            for _, cancel in self.jobs.values():
                cancel.set()
        try:
            self.executor.shutdown(wait=True)
        finally:
            if self.history is not None:
                self.history.close()

    def _run(self, job, cancel, request, parent, target):
        with self.lock:
            if cancel.is_set():
                job.status = "cancelled"
                self.persist(job)
                return
            job.status = "processing"
        try:
            self.persist(job)
            for sound in self.workstation.specifications(request):
                if cancel.is_set():
                    break
                options = {"cancelled": cancel.is_set, "request": request}
                if parent is not None:
                    options["parent"] = parent
                if target is not None:
                    options["target"] = target
                preset, asset = self.workstation.export(sound, request.export_settings, **options)
                with self.lock:
                    job.preset_ids.append(preset.preset_id)
                    job.asset_ids.append(asset.asset_id)
                    job.progress = len(job.asset_ids) / request.count
                    self.persist(job)
            status = "completed" if job.progress == 1 else "cancelled"
            error = None
        except RenderCancelled:
            status, error = "cancelled", None
        except Exception as exc:
            status, error = "failed", str(exc)
        with self.lock:
            job.status, job.error = status, error
            try:
                self.persist(job)
            except OSError as exc:
                job.status = "failed"
                job.error = f"Could not save job history: {exc}"







