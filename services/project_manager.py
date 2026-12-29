from models.project import Project
from services.storage import atomic_write


def save_project(path, project):
    atomic_write(path, project.model_dump_json(indent=2).encode())


def load_project(path):
    return Project.model_validate_json(path.read_bytes())
