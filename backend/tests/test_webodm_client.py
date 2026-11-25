from collections.abc import Callable
from email import policy
from email.parser import BytesParser
from pathlib import Path

import httpx
import pytest

from app.webodm.client import FULL_TASK_OPTIONS, TaskStatus, WebODMClient, WebODMError


def test_default_client_has_unbounded_read_timeout() -> None:
    client = WebODMClient("https://webodm.example", "user", "test")
    try:
        assert client._http.timeout.read is None
        assert client._http.timeout.connect == 30.0
    finally:
        client.close()


def test_auth_header_uses_jwt_prefix() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/token-auth/":
            assert request.method == "POST"
            assert request.content == b"username=user&password=test"
            return httpx.Response(200, json={"token": "abc"})
        assert request.url.path == "/api/projects/"
        assert request.headers["Authorization"] == "JWT abc"
        return httpx.Response(200, json=[])

    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        client = WebODMClient("https://webodm.example", "user", "test", http)
        assert client.list_projects() == []


def test_create_task_sends_images_and_options(tmp_path: Path) -> None:
    images = [tmp_path / "one.jpg", tmp_path / "two.jpg"]
    for path in images:
        path.write_bytes(path.name.encode())

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/token-auth/":
            return httpx.Response(200, json={"token": "abc"})
        assert request.method == "POST"
        assert request.url.path == "/api/projects/7/tasks/"
        header = f"Content-Type: {request.headers['Content-Type']}\r\n\r\n"
        message = BytesParser(policy=policy.default).parsebytes(
            header.encode() + request.content
        )
        uploads = []
        fields = {}
        for part in message.iter_parts():
            field = part.get_param("name", header="content-disposition")
            if field == "images":
                uploads.append((part.get_filename(), part.get_payload(decode=True)))
            else:
                fields[field] = part.get_payload(decode=True)
        assert uploads == [("one.jpg", b"one.jpg"), ("two.jpg", b"two.jpg")]
        assert fields["options"] == (
            b'[{"name":"dsm","value":true},{"name":"dtm","value":true}]'
        )
        return httpx.Response(201, json={"id": "12"})

    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        client = WebODMClient("https://webodm.example", "user", "test", http)
        assert client.create_task(7, images, FULL_TASK_OPTIONS) == "12"


def test_get_task_parses_status() -> None:
    statuses = iter([40, None])

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/token-auth/":
            return httpx.Response(200, json={"token": "abc"})
        assert request.url.path == "/api/projects/7/tasks/12/"
        return httpx.Response(200, json={
            "id": "12", "project": 7, "name": None, "status": next(statuses),
            "running_progress": 0.5, "available_assets": [], "last_error": None,
            "processing_time": 100, "images_count": 2,
        })

    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        client = WebODMClient("https://webodm.example", "user", "test", http)
        assert client.get_task(7, "12").status is TaskStatus.COMPLETED
        assert client.get_task(7, "12").status is None


def test_get_task_unknown_status_is_none() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/token-auth/":
            return httpx.Response(200, json={"token": "abc"})
        assert request.url.path == "/api/projects/7/tasks/12/"
        return httpx.Response(200, json={"id": "12", "project": 7, "status": 99})

    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        client = WebODMClient("https://webodm.example", "user", "test", http)
        assert client.get_task(7, "12").status is None


def _retry_handler(
    result: httpx.Response,
    paths: list[str],
    headers: list[str],
) -> Callable[[httpx.Request], httpx.Response]:
    auth_calls = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal auth_calls
        paths.append(request.url.path)
        if request.url.path == "/api/token-auth/":
            auth_calls += 1
            return httpx.Response(200, json={"token": f"token-{auth_calls}"})
        headers.append(request.headers["Authorization"])
        if len(headers) == 1:
            return httpx.Response(401)
        return result

    return handle


def test_reauth_once_on_401() -> None:
    paths: list[str] = []
    headers: list[str] = []
    handle = _retry_handler(httpx.Response(200, json=[{"id": 7}]), paths, headers)
    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        client = WebODMClient("https://webodm.example", "user", "test", http)
        assert client.list_projects() == [{"id": 7}]
    assert paths == ["/api/token-auth/", "/api/projects/"] * 2
    assert headers == ["JWT token-1", "JWT token-2"]


def test_second_401_raises() -> None:
    paths: list[str] = []
    handle = _retry_handler(httpx.Response(401, text="unauthorized"), paths, [])
    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        client = WebODMClient("https://webodm.example", "user", "test", http)
        with pytest.raises(WebODMError, match="401.*unauthorized"):
            client.list_projects()
    assert paths == ["/api/token-auth/", "/api/projects/"] * 2


def test_download_asset_streams_to_file(tmp_path: Path) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/token-auth/":
            return httpx.Response(200, json={"token": "abc"})
        assert request.url.path == "/api/projects/7/tasks/12/download/dsm.tif"
        return httpx.Response(200, stream=httpx.ByteStream(b"mock raster"))

    dest = tmp_path / "assets" / "rasters" / "dsm.tif"
    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        client = WebODMClient("https://webodm.example", "user", "test", http)
        assert client.download_asset(7, "12", "dsm.tif", dest) == dest
    assert dest.read_bytes() == b"mock raster"


def test_create_task_reupload_after_401(tmp_path: Path) -> None:
    images = [tmp_path / "a.jpg", tmp_path / "b.jpg"]
    images[0].write_bytes(b"img-a")
    images[1].write_bytes(b"img-b")
    paths: list[str] = []
    headers: list[str] = []
    retry = _retry_handler(httpx.Response(200, json={"id": "5"}), paths, headers)

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path != "/api/token-auth/":
            assert request.method == "POST"
            content_type = request.headers["Content-Type"]
            prefix = f"Content-Type: {content_type}\r\n\r\n".encode()
            message = BytesParser(policy=policy.default).parsebytes(
                prefix + request.content
            )
            uploads = [
                (part.get_filename(), part.get_payload(decode=True))
                for part in message.iter_parts()
                if part.get_param("name", header="content-disposition") == "images"
            ]
            assert uploads == [("a.jpg", b"img-a"), ("b.jpg", b"img-b")]
        return retry(request)

    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        client = WebODMClient("https://webodm.example", "user", "test", http)
        assert client.create_task(1, images, FULL_TASK_OPTIONS) == "5"

    assert paths == ["/api/token-auth/", "/api/projects/1/tasks/"] * 2
    assert headers == ["JWT token-1", "JWT token-2"]


def test_auth_response_without_token_raises_webodm_error() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/token-auth/"
        return httpx.Response(200, json={})

    with httpx.Client(transport=httpx.MockTransport(handle)) as http:
        client = WebODMClient("https://webodm.example", "user", "test", http)
        with pytest.raises(WebODMError, match="did not contain a token"):
            client.list_projects()
