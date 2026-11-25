from pathlib import Path


def project_dir(data_dir: Path, project_id: int) -> Path:
    return data_dir / "projects" / str(project_id)


def ensure_project_dir(data_dir: Path, project_id: int) -> Path:
    directory = project_dir(data_dir, project_id)
    (directory / "designs").mkdir(parents=True, exist_ok=True)
    (directory / "uploads").mkdir(parents=True, exist_ok=True)
    return directory
