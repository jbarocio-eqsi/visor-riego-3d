from dataclasses import replace
from json import JSONDecodeError

import httpx
from pytest import fixture, mark
from rio_cogeo.cogeo import cog_validate

from app.api.webodm_flows import get_webodm_client
from app.webodm.client import TaskInfo, TaskStatus, WebODMError

TASK_ID = "5aba87e4-d3a1-4888-968a-b55f4fe78538"
REMOTE_PROJECT_ID = 7


class FakeWebODM:
    def __init__(self, make_geotiff):
        self.make_geotiff = make_geotiff
        self.task = TaskInfo(
            id=TASK_ID,
            project=REMOTE_PROJECT_ID,
            name="Vuelo",
            status=TaskStatus.QUEUED,
            running_progress=0.0,
            available_assets=[],
            last_error=None,
            processing_time=0,
            images_count=3,
        )
        self.failure = None
        self.created_projects = []
        self.created_tasks = []
        self.task_reads = []
        self.downloads = []

    def list_projects(self):
        return [{"id": REMOTE_PROJECT_ID, "name": "Parcela", "extra": "ignored"}]

    def list_tasks(self, project_id):
        assert project_id == REMOTE_PROJECT_ID
        return [self.task]

    def create_project(self, name):
        self.created_projects.append(name)
        return REMOTE_PROJECT_ID

    def create_task(self, project_id, images, options, gcp=None, name=None):
        assert project_id == REMOTE_PROJECT_ID
        self.created_tasks.append(
            (
                options,
                [(path.name, path.read_bytes()) for path in images],
                (gcp.name, gcp.read_bytes()) if gcp is not None else None,
            )
        )
        if self.failure is not None:
            raise self.failure
        return TASK_ID

    def get_task(self, project_id, task_id):
        assert (project_id, task_id) == (REMOTE_PROJECT_ID, TASK_ID)
        self.task_reads.append(task_id)
        return self.task

    def download_asset(self, project_id, task_id, asset, dest):
        assert (project_id, task_id) == (REMOTE_PROJECT_ID, TASK_ID)
        self.downloads.append((asset, dest))
        return self.make_geotiff(dest, bands=3 if asset == "orthophoto.tif" else 1)


@fixture
def webodm(client, make_geotiff):
    fake = FakeWebODM(make_geotiff)
    client.app.dependency_overrides[get_webodm_client] = lambda: fake
    yield fake
    client.app.dependency_overrides.pop(get_webodm_client)


@fixture
def project_url(client):
    response = client.post("/api/projects", json={"name": "Parcela"})
    assert response.status_code == 201
    return f"/api/projects/{response.json()['id']}"


def link_task(client, project_url):
    return client.post(
        f"{project_url}/link",
        json={"webodm_project_id": REMOTE_PROJECT_ID, "webodm_task_id": TASK_ID},
    )


def test_list_webodm_projects_with_tasks(client, webodm):
    response = client.get("/api/webodm/projects")
    assert response.status_code == 200
    assert response.json() == [
        {
            "id": REMOTE_PROJECT_ID,
            "name": "Parcela",
            "tasks": [
                {"id": TASK_ID, "name": "Vuelo", "status": 10, "images_count": 3}
            ],
        }
    ]


def test_new_flight_streams_sanitized_images_and_gcp(
    client, webodm, project_url, tmp_path
):
    response = client.post(
        f"{project_url}/flight",
        files=[
            ("images", ("../DJI_0001.JPG", b"one")),
            ("images", (r"C:\flight\DJI_0002.tiff", b"two")),
            ("images", ("DJI_0003.PNG", b"three")),
            ("gcp", ("../survey.txt", b"control points")),
        ],
    )

    assert response.status_code == 200
    assert response.json()["source"] == "webodm"
    assert response.json()["state"] == "procesando"
    assert webodm.created_projects == ["Parcela"]
    assert webodm.created_tasks == [
        (
            {"dsm": True, "dtm": True},
            [
                ("DJI_0001.JPG", b"one"),
                ("DJI_0002.tiff", b"two"),
                ("DJI_0003.PNG", b"three"),
            ],
            ("gcp_list.txt", b"control points"),
        )
    ]
    assert not (tmp_path / project_url.removeprefix("/api/") / "uploads").exists()
    assert client.post(f"{project_url}/sync").status_code == 200
    assert webodm.task_reads == [TASK_ID]


def test_flight_rejects_duplicate_image_names(client, webodm, project_url):
    response = client.post(
        f"{project_url}/flight",
        files=[
            ("images", ("DJI_0001.JPG", b"one")),
            ("images", ("../DJI_0001.JPG", b"two")),
        ],
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "Imagen duplicada: DJI_0001.JPG"}
    assert webodm.created_projects == []
    assert webodm.created_tasks == []


@mark.parametrize(
    ("filename", "detail"),
    [
        ("", "Nombre de imagen no válido: "),
        ("bad.gif", "Extensión de imagen no permitida: bad.gif"),
    ],
)
def test_flight_rejects_invalid_image_names(client, webodm, project_url, filename, detail):
    response = client.post(
        f"{project_url}/flight",
        files=[("images", ("one.jpg", b"one")), ("images", (filename, b"two"))],
    )

    assert response.status_code == 422
    assert response.json() == {"detail": detail}
    assert webodm.created_projects == []


@mark.parametrize("files", [[], [("images", ("one.jpg", b"one"))]])
def test_flight_requires_two_images(client, webodm, project_url, files):
    response = client.post(f"{project_url}/flight", files=files)
    assert response.status_code == 422
    assert response.json() == {"detail": "Sube al menos 2 imágenes"}
    assert webodm.created_projects == []


def test_flight_rejected_while_processing(client, webodm, project_url):
    assert link_task(client, project_url).json()["state"] == "procesando"

    response = client.post(
        f"{project_url}/flight",
        files=[("images", ("one.jpg", b"one")), ("images", ("two.jpg", b"two"))],
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "El proyecto ya se está procesando"}
    assert webodm.created_projects == []
    assert webodm.created_tasks == []


@mark.parametrize("status", [TaskStatus.RUNNING, TaskStatus.QUEUED, None])
def test_sync_in_progress(client, webodm, project_url, status):
    assert link_task(client, project_url).status_code == 200
    webodm.task = replace(webodm.task, status=status, running_progress=0.4)

    response = client.post(f"{project_url}/sync")

    assert response.status_code == 200
    assert response.json()["state"] == "procesando"
    assert response.json()["progress"] == 0.4


def test_completed_sync_without_dtm_and_second_sync_skips_client(
    client, webodm, project_url, tmp_path
):
    assert link_task(client, project_url).status_code == 200
    webodm.task = replace(
        webodm.task,
        status=TaskStatus.COMPLETED,
        available_assets=["orthophoto.tif", "dsm.tif"],
    )

    response = client.post(f"{project_url}/sync")

    assert response.status_code == 200
    project = response.json()
    assert project["state"] == "listo"
    assert project["source"] == "webodm"
    assert project["epsg"] == 32614
    assert len(project["bounds_wgs84"]) == 4
    assert project["assets"] == {"ortho": True, "dsm": True, "dtm": False}
    directory = tmp_path / project_url.removeprefix("/api/")
    assert cog_validate(directory / "ortho.tif")[0]
    assert cog_validate(directory / "dsm.tif")[0]
    assert not (directory / "dtm.tif").exists()
    assert client.post(f"{project_url}/sync").json() == project
    assert [asset for asset, _ in webodm.downloads] == ["orthophoto.tif", "dsm.tif"]
    assert webodm.task_reads == [TASK_ID, TASK_ID]


def test_sync_download_path_differs_from_cog_path(client, webodm, project_url, tmp_path):
    assert link_task(client, project_url).status_code == 200
    webodm.task = replace(
        webodm.task,
        status=TaskStatus.COMPLETED,
        available_assets=["orthophoto.tif", "dsm.tif", "dtm.tif"],
    )

    response = client.post(f"{project_url}/sync")

    assert response.status_code == 200
    assert response.json()["assets"] == {"ortho": True, "dsm": True, "dtm": True}
    assert [dest.name for _, dest in webodm.downloads] == [
        "ortho.download.tif",
        "dsm.download.tif",
        "dtm.download.tif",
    ]
    directory = tmp_path / project_url.removeprefix("/api/")
    for name in ("ortho.tif", "dsm.tif", "dtm.tif"):
        assert cog_validate(directory / name)[0]


@mark.parametrize(
    ("status", "last_error", "error"),
    [
        (TaskStatus.COMPLETED, None, "La tarea no generó ortofoto"),
        (TaskStatus.FAILED, "Falló el ajuste", "Falló el ajuste"),
        (TaskStatus.CANCELED, None, "Procesamiento cancelado"),
    ],
)
def test_sync_error(client, webodm, project_url, status, last_error, error):
    assert link_task(client, project_url).status_code == 200
    webodm.task = replace(
        webodm.task, status=status, last_error=last_error, available_assets=["dsm.tif"]
    )

    response = client.post(f"{project_url}/sync")

    assert response.status_code == 200
    assert response.json()["state"] == "error"
    assert response.json()["error"] == error
    assert webodm.downloads == []


def test_sync_invalid_downloaded_raster_sets_error(client, webodm, project_url):
    def make_invalid_raster(dest, *, bands):
        dest.write_bytes(b"invalid raster")
        return dest

    assert link_task(client, project_url).json()["state"] == "procesando"
    webodm.make_geotiff = make_invalid_raster
    webodm.task = replace(
        webodm.task, status=TaskStatus.COMPLETED, available_assets=["orthophoto.tif"]
    )

    response = client.post(f"{project_url}/sync")

    assert response.status_code == 200
    assert response.json()["state"] == "error"
    assert response.json()["error"] == "No se pudo leer el ráster"
    assert client.get(project_url).json() == response.json()


def test_link_completed_task(client, webodm, project_url):
    webodm.task = replace(
        webodm.task, status=TaskStatus.COMPLETED, available_assets=["orthophoto.tif"]
    )

    response = link_task(client, project_url)

    assert response.status_code == 200
    assert response.json()["source"] == "webodm"
    assert response.json()["state"] == "listo"
    assert webodm.task_reads == [TASK_ID]


@mark.parametrize(
    ("failure", "detail"),
    [
        (httpx.ConnectError("offline"), "No se pudo conectar con WebODM"),
        (httpx.ReadTimeout("timeout"), "No se pudo conectar con WebODM"),
        (httpx.RemoteProtocolError("x"), "No se pudo conectar con WebODM"),
        (httpx.UnsupportedProtocol("x"), "No se pudo conectar con WebODM"),
        (JSONDecodeError("x", "", 0), "No se pudo conectar con WebODM"),
        (WebODMError("HTTP 500"), "WebODM respondió con un error: HTTP 500"),
        (
            WebODMError("a" * 200 + "tail"),
            "WebODM respondió con un error: " + "a" * 200,
        ),
    ],
)
def test_flight_failure_cleans_uploads(
    client, webodm, project_url, tmp_path, caplog, failure, detail
):
    webodm.failure = failure
    files = [("images", ("one.jpg", b"one")), ("images", ("two.jpg", b"two"))]
    response = client.post(f"{project_url}/flight", files=files)

    assert response.status_code == 502
    assert response.json() == {"detail": detail}
    if isinstance(failure, WebODMError):
        assert str(failure) in caplog.text
    assert not (tmp_path / project_url.removeprefix("/api/") / "uploads").exists()
    assert client.get(project_url).json()["state"] == "nuevo"

    webodm.failure = None
    assert client.post(f"{project_url}/flight", files=files).status_code == 200
    assert webodm.created_projects == ["Parcela"]
