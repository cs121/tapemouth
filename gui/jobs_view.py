import json
from urllib.request import urlopen

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QListWidget, QVBoxLayout

from models.render_job import RenderJob

LOCAL_JOBS = "http://127.0.0.1:8765/api/v1/jobs"


def remote_jobs():
    with urlopen(LOCAL_JOBS, timeout=2) as response:
        return [RenderJob.model_validate(item) for item in json.load(response)]


def show_jobs(parent, local, remote):
    dialog = QDialog(parent)
    dialog.setWindowTitle("Render jobs")
    dialog.resize(640, 390)
    layout = QVBoxLayout(dialog)
    listing = QListWidget()
    for source, jobs in (("Desktop", local), ("API", remote)):
        for job in jobs:
            detail = f" · {job.error}" if job.error else ""
            listing.addItem(f"{source}  {str(job.job_id)[:8]}  {job.status}  {job.progress:.0%}{detail}")
    layout.addWidget(listing)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.exec()
