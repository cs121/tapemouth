from contextlib import asynccontextmanager

from fastapi import FastAPI

from api.routes.v1 import build_routes
from app.config import APP_NAME, VERSION, data_root
from services.generation import Workstation
from services.job_manager import JobManager


def create_app(root=None):
    workstation = Workstation(root if root is not None else data_root())
    jobs = JobManager(workstation, history=workstation.root / "jobs" / "api")

    @asynccontextmanager
    async def lifespan(_app):
        jobs.open_history()
        try:
            yield
        finally:
            jobs.close()

    app = FastAPI(
        title=APP_NAME, version=VERSION, lifespan=lifespan,
        docs_url=None, redoc_url=None,
    )
    app.include_router(build_routes(workstation, jobs))
    return app


app = create_app()



