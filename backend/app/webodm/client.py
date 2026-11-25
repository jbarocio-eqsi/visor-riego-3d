from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, ExitStack, contextmanager
from dataclasses import dataclass
from enum import IntEnum
from io import BufferedReader
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from urllib.parse import quote

import httpx

FULL_TASK_OPTIONS = {"dsm": True, "dtm": True}
UploadFiles = list[tuple[str, tuple[str, BufferedReader]]]


class TaskStatus(IntEnum):
    QUEUED = 10
    RUNNING = 20
    FAILED = 30
    COMPLETED = 40
    CANCELED = 50


@dataclass
class TaskInfo:
    id: str
    project: int
    name: str | None
    status: TaskStatus | None
    running_progress: float
    available_assets: list[str]
    last_error: str | None
    processing_time: int
    images_count: int

    @classmethod
    def _from_json(cls, data: dict[str, Any]) -> TaskInfo:
        status = data.get("status")
        return cls(
            id=str(data["id"]),
            project=data["project"],
            name=data.get("name"),
            status=TaskStatus(status) if status in TaskStatus else None,
            running_progress=data.get("running_progress", 0.0),
            available_assets=data.get("available_assets", []),
            last_error=data.get("last_error"),
            processing_time=data.get("processing_time", 0),
            images_count=data.get("images_count", 0),
        )


class WebODMError(Exception):
    pass


class WebODMClient:
    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        http: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._credentials = {"username": username, "password": password}
        self._http = (
            http
            if http is not None
            else httpx.Client(timeout=httpx.Timeout(30.0, read=None, write=None))
        )
        self._owns_http = http is None
        self._token: str | None = None

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    @staticmethod
    def _check_response(response: httpx.Response) -> None:
        if response.status_code >= 400:
            response.read()
            raise WebODMError(f"HTTP {response.status_code}: {response.text}")

    def _authenticate(self) -> str:
        response = self._http.post(
            f"{self._base_url}/api/token-auth/", data=self._credentials
        )
        self._check_response(response)
        payload = response.json()
        token = payload.get("token") if isinstance(payload, dict) else None
        if not isinstance(token, str) or not token:
            raise WebODMError("Token authentication response did not contain a token")
        self._token = token
        return token

    @contextmanager
    def _request(
        self,
        method: str,
        path: str,
        *,
        upload_files: Callable[[], AbstractContextManager[UploadFiles]] | None = None,
        **kwargs: Any,
    ) -> Iterator[httpx.Response]:
        token = self._token or self._authenticate()
        url = f"{self._base_url}{path}"
        for attempt in range(2):
            with ExitStack() as stack:
                if upload_files is not None:
                    kwargs["files"] = stack.enter_context(upload_files())
                with self._http.stream(
                    method, url, headers={"Authorization": f"JWT {token}"}, **kwargs
                ) as response:
                    if response.status_code != 401 or attempt == 1:
                        self._check_response(response)
                        yield response
                        return
            token = self._authenticate()

    def _json(self, method: str, path: str, **kwargs: Any) -> Any:
        with self._request(method, path, **kwargs) as response:
            response.read()
            return response.json()

    def create_project(self, name: str) -> int:
        return self._json("POST", "/api/projects/", data={"name": name})["id"]

    def list_projects(self) -> list[dict]:
        return self._json("GET", "/api/projects/")

    def list_tasks(self, project_id: int) -> list[TaskInfo]:
        tasks = self._json("GET", f"/api/projects/{project_id}/tasks/")
        return [TaskInfo._from_json(task) for task in tasks]

    def create_task(
        self,
        project_id: int,
        images: list[Path],
        options: dict[str, object],
        gcp: Path | None = None,
        name: str | None = None,
    ) -> str:
        data = {
            "options": json.dumps(
                [{"name": key, "value": value} for key, value in options.items()],
                separators=(",", ":"),
            )
        }
        if name is not None:
            data["name"] = name
        paths = images if gcp is None else [*images, gcp]

        @contextmanager
        def open_files() -> Iterator[UploadFiles]:
            with ExitStack() as stack:
                yield [
                    ("images", (path.name, stack.enter_context(path.open("rb"))))
                    for path in paths
                ]

        result = self._json(
            "POST",
            f"/api/projects/{project_id}/tasks/",
            data=data,
            upload_files=open_files,
        )
        return str(result["id"])

    def get_task(self, project_id: int, task_id: str) -> TaskInfo:
        task_segment = quote(task_id, safe="").replace(".", "%2E")
        data = self._json("GET", f"/api/projects/{project_id}/tasks/{task_segment}/")
        return TaskInfo._from_json(data)

    def download_asset(
        self, project_id: int, task_id: str, asset: str, dest: Path
    ) -> Path:
        task_segment = quote(task_id, safe="").replace(".", "%2E")
        asset_segment = quote(asset, safe="")
        task_path = f"/api/projects/{project_id}/tasks/{task_segment}"
        path = f"{task_path}/download/{asset_segment}"
        with self._request("GET", path) as response:
            dest.parent.mkdir(parents=True, exist_ok=True)
            temporary_path: Path | None = None
            try:
                with NamedTemporaryFile(dir=dest.parent, delete=False) as file:
                    temporary_path = Path(file.name)
                    for chunk in response.iter_bytes():
                        file.write(chunk)
                temporary_path.replace(dest)
            finally:
                if temporary_path is not None:
                    temporary_path.unlink(missing_ok=True)
        return dest

