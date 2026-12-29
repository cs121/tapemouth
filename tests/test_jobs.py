from threading import Event
from types import SimpleNamespace
from uuid import uuid4

from models.preset import GenerationRequest
from services.job_manager import JobManager


def test_cancel_queued_and_running_jobs():
    started = Event()
    release = Event()

    class BlockedWorkstation:
        def specifications(self, request):
            return range(request.count)

        def export(self, *_args, **_kwargs):
            started.set()
            assert release.wait(5)
            return SimpleNamespace(preset_id=uuid4()), SimpleNamespace(asset_id=uuid4())

    jobs = JobManager(BlockedWorkstation(), workers=1)
    try:
        request = GenerationRequest(count=3)
        active = jobs.submit(request)
        assert started.wait(5)
        queued = jobs.submit(request)
        assert jobs.cancel(queued.job_id).status == "cancelled"
        jobs.cancel(active.job_id)
    finally:
        release.set()
        jobs.close()
    assert jobs.get(active.job_id).status == "cancelled"
    assert len(jobs.get(active.job_id).asset_ids) == 1
    assert jobs.get(queued.job_id).asset_ids == []

