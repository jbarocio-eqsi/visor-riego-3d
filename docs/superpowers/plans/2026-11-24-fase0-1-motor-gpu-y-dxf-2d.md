# Fase 0–1: Motor GPU + Diseño DXF sobre ortofoto (2D) — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Levantar WebODM/ODX con GPU y medirlo contra CPU (Fase 0), y entregar el tramo mínimo de punta a punta (Fase 1): crear un proyecto (vuelo nuevo vía WebODM, tarea existente de WebODM o GeoTIFF subido), ver su ortofoto e importar el DXF de RainCAD sobrepuesto en 2D, en red local.

**Architecture:** Aplicación aparte de WebODM. Backend FastAPI que habla con WebODM por su REST API (JWT), guarda ortofoto/DSM/DTM como COG en disco, sirve teselas propias con rio-tiler (igual para tareas WebODM y GeoTIFF importados) y convierte DXF → GeoJSON WGS84 con ezdxf + pyproj. Frontend Vite + TypeScript + CesiumJS (sin Cesium ion) que muestra teselas y capas GeoJSON. Se usa Cesium desde ya para que la Fase 2 (3D) reutilice el mismo visor.

**Tech Stack:** Python ≥3.12, uv, FastAPI, httpx, SQLAlchemy 2, PostgreSQL (prod) / SQLite (tests), ezdxf, pyproj, rasterio, rio-cogeo, rio-tiler, pytest, ruff · Node 24, Vite, TypeScript, CesiumJS, Vitest · Docker Compose · WebODM/ODX GPU (`./webodm.sh start --gpu`) en Ubuntu.

**Spec:** `docs/superpowers/specs/2026-11-19-visor-riego-design.md` (secciones 5.2, 5.3, 5.4 parcial, 5.7 fases 0–1).

## Global Constraints

- Servidor: Ubuntu con NVIDIA RTX; WebODM corre aparte con `./webodm.sh start --gpu`; **WebODM no se expone a internet** (en Fase 1 tampoco el visor: solo red local, sin login — los usuarios llegan en Fase 4).
- El diseño se dibuja siempre sobre la ortofoto de la tarea **completa**; cada versión del diseño guarda la tarea/base sobre la que se importó.
- DXF en coordenadas reales UTM; EPSG del dibujo elegible, por defecto el EPSG de la ortofoto del proyecto.
- Altura del diseño desde DTM (no aplica en 2D, pero la tarea completa debe pedir `dtm: true` y `dsm: true` desde ya).
- Fotos se suben solo desde la red local.
- Sin contraseñas, tokens ni datos de clientes en el código ni en git: credenciales de WebODM en `.env` (ignorado), con `.env.example` versionado.
- No ejecutar nada contra el servidor ni su WebODM sin confirmación del usuario.
- Textos de interfaz en español.

## Review Focus

1. **DXF en EPSG equivocado o en pies** → el diseño cae lejos de la ortofoto. Esperado: la importación devuelve advertencia `fuera_de_ortofoto` si el bbox del diseño no intersecta la ortofoto, y advertencia `unidades` si `$INSUNITS` no es 0 (sin unidad) ni 6 (metros). Pruebas en Task 6 y Task 8.
2. **DXF vacío o con entidades no soportadas** (3D faces, splines, bloques anidados raros, imágenes) → no truena. Esperado: entidades omitidas contadas por tipo en `summary.skipped`; DXF sin ninguna entidad soportada → 422 con mensaje "El DXF no contiene entidades soportadas". Pruebas en Task 6 y Task 8.
3. **Capas y atributos con acentos/ñ** ("Válvulas", "Aspersión") desde AutoCAD en Windows → se conservan correctos en GeoJSON y en la interfaz. Prueba en Task 6.
4. **Token JWT de WebODM caduca durante un procesamiento largo** → el cliente reautentica una vez ante 401 y reintenta. Prueba en Task 2.
5. **Tarea completada sin algún asset** (p. ej. sin `dtm.tif`) o **GeoTIFF importado sin CRS** → el proyecto queda listo con lo que hay y marca el faltante; GeoTIFF sin CRS se rechaza con 422 "La ortofoto no tiene sistema de coordenadas". Pruebas en Task 4, Task 8 y Task 9.

---

## Estructura de archivos

```
C:\Claude\ODM\
  .gitignore  .env.example  docker-compose.yml  README.md
  infra/
    servidor.md              # instalación Ubuntu + drivers + WebODM GPU
    check_gpu.sh             # verificación hardware y GPU en Docker
    benchmark.sh             # CPU vs GPU con el mismo vuelo
  backend/
    pyproject.toml  Dockerfile
    app/
      main.py                # crea FastAPI, monta routers
      config.py              # Settings (pydantic-settings)
      db.py                  # engine, session, Base
      models.py              # Project, DesignVersion
      storage.py             # rutas en disco por proyecto
      webodm/client.py       # cliente REST WebODM
      raster/ingest.py       # COG + metadatos
      raster/tiles.py        # teselas PNG
      design/dxf_import.py   # DXF → GeoJSON
      api/projects.py        # proyectos, ortofoto, teselas
      api/designs.py         # importar y leer diseños
      api/webodm_flows.py    # vuelo nuevo, vincular tarea, sync
    tests/ (conftest.py + un test_*.py por módulo)
  frontend/
    package.json  vite.config.ts  index.html  Dockerfile  nginx.conf
    src/main.ts  src/api.ts  src/viewer.ts  src/layers.ts  src/ui/*.ts
    src/layers.test.ts
```

---

### Task 1: Repositorio y esqueleto del backend

**Files:**
- Create: `.gitignore`, `.env.example`, `README.md`, `backend/pyproject.toml`, `backend/app/main.py`, `backend/app/config.py`, `backend/tests/conftest.py`
- Test: `backend/tests/test_health.py`

**Interfaces:**
- Produces: `app.main.create_app(settings: Settings | None = None) -> FastAPI`; `app.config.Settings` con campos `database_url: str = "sqlite:///./data/visor.db"`, `data_dir: Path = Path("./data")`, `webodm_url: str = "http://localhost:8000"`, `webodm_username: str = ""`, `webodm_password: str = ""` (prefijo env `VISOR_`); fixture pytest `client` (TestClient sobre `create_app` con `tmp_path` como `data_dir` y SQLite en `tmp_path`).

- [ ] **Step 1:** `git init` en `C:\Claude\ODM`; `.gitignore` con `.env`, `data/`, `__pycache__/`, `.venv/`, `node_modules/`, `dist/`, `muestras/`, `bench/`. `.env.example` con las variables `VISOR_*` vacías.
- [ ] **Step 2:** `uv init --app backend`, dependencias: `fastapi uvicorn[standard] httpx sqlalchemy psycopg[binary] pydantic-settings python-multipart ezdxf pyproj rasterio rio-cogeo rio-tiler`; dev: `pytest ruff mercantile`.
- [ ] **Step 3: Test que falla**

```python
def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}
```

- [ ] **Step 4:** `cd backend && uv run pytest tests/test_health.py -v` → FAIL.
- [ ] **Step 5:** Implementar `create_app` con `GET /api/health`.
- [ ] **Step 6:** `uv run pytest -v && uv run ruff check .` → PASS.
- [ ] **Step 7:** Commit `chore: esqueleto backend y repositorio`.

---

### Task 2: Cliente REST de WebODM

**Files:**
- Create: `backend/app/webodm/__init__.py`, `backend/app/webodm/client.py`
- Test: `backend/tests/test_webodm_client.py`

**Interfaces:**
- Produces:
  - `class TaskStatus(IntEnum): QUEUED=10; RUNNING=20; FAILED=30; COMPLETED=40; CANCELED=50`
  - `@dataclass TaskInfo: id: int; project: int; name: str | None; status: TaskStatus | None; running_progress: float; available_assets: list[str]; last_error: str | None; processing_time: int; images_count: int`
  - `class WebODMError(Exception)`
  - `class WebODMClient(base_url: str, username: str, password: str, http: httpx.Client | None = None)` con:
    - `create_project(name: str) -> int` — `POST /api/projects/` form `name`
    - `list_projects() -> list[dict]`, `list_tasks(project_id: int) -> list[TaskInfo]` (`GET /api/projects/{pid}/tasks/`)
    - `create_task(project_id: int, images: list[Path], options: dict[str, object], gcp: Path | None = None, name: str | None = None) -> int` — `POST /api/projects/{pid}/tasks/`, multipart `images` repetido (el GCP va como un archivo más en `images`, así lo acepta WebODM), form `options` = `json.dumps([{"name": k, "value": v} ...])`
    - `get_task(project_id: int, task_id: int) -> TaskInfo` — `GET /api/projects/{pid}/tasks/{tid}/`
    - `download_asset(project_id: int, task_id: int, asset: str, dest: Path) -> Path` — `GET .../download/{asset}` en streaming a disco
  - Constante `FULL_TASK_OPTIONS = {"dsm": True, "dtm": True}` (Fase 3 añadirá la preliminar).
- Autenticación: `POST /api/token-auth/` form `username`,`password` → `token`; header `Authorization: JWT <token>`. Ante 401 reautentica **una** vez y reintenta; segundo 401 → `WebODMError`. Errores HTTP ≥400 distintos de 401 → `WebODMError` con código y cuerpo.

- [ ] **Step 1: Tests que fallan** (usar `httpx.MockTransport`):
  - `test_auth_header_uses_jwt_prefix` — la petición a `/api/projects/` lleva `Authorization: JWT abc`.
  - `test_create_task_sends_images_and_options` — multipart con 2 partes `images` y `options == '[{"name": "dsm", "value": true}, {"name": "dtm", "value": true}]'`.
  - `test_get_task_parses_status` — JSON con `status: 40` → `TaskInfo.status is TaskStatus.COMPLETED`; `status: null` → `None`.
  - `test_reauth_once_on_401` — primer GET 401, segundo 200 → 2 llamadas a `/api/token-auth/`, resultado correcto.
  - `test_second_401_raises` — 401 dos veces → `WebODMError`.
  - `test_download_asset_streams_to_file` — el archivo destino tiene el contenido del mock.
- [ ] **Step 2:** `uv run pytest tests/test_webodm_client.py -v` → FAIL.
- [ ] **Step 3:** Implementar `client.py`.
- [ ] **Step 4:** Tests → PASS; `ruff check`.
- [ ] **Step 5:** Commit `feat: cliente REST de WebODM con reautenticación`.

---

### Task 3: Fase 0 — Servidor, GPU y referencia CPU vs GPU

Depende de acceso al servidor. **Cada comando contra el servidor se confirma con el usuario antes de ejecutarlo.** Puede hacerse en paralelo a las Tasks 4–10.

**Files:**
- Create: `infra/servidor.md`, `infra/check_gpu.sh`, `infra/benchmark.sh`, `infra/benchmark-resultados.md`

**Interfaces:**
- Produces: `infra/benchmark.sh <carpeta_imagenes> <cpu|gpu>` → crea `bench/<modo>-<fecha>/` con `log.txt`, `benchmark.txt` (salida de la opción `--time`) y `resumen.txt` (tiempo total en segundos).

- [ ] **Step 1:** `check_gpu.sh` imprime `nvidia-smi`, `free -h`, `df -h`, `lscpu | head -20` y ejecuta `docker run --rm --gpus all ubuntu:24.04 nvidia-smi`. Esperado: la RTX listada dentro del contenedor. Si falla, `servidor.md` documenta instalar driver NVIDIA + `nvidia-container-toolkit` + `sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker`.
- [ ] **Step 2:** `servidor.md`: clonar WebODM, `./webodm.sh start --gpu`, crear un usuario de servicio para el visor, verificar en la interfaz que el nodo de procesamiento es GPU. Verificación: `curl -s -X POST http://<servidor>:8000/api/token-auth/ -d username=... -d password=...` devuelve `{"token": ...}`.
- [ ] **Step 3:** `benchmark.sh` ejecuta el motor standalone `webodm/odx:gpu` sobre una copia del vuelo, con `--gpus all` en modo `gpu` y sin él en modo `cpu`, con `--time --dsm --dtm`, midiendo el total con `date +%s`. Antes, confirmar con `docker run --rm webodm/odx:gpu --help | grep -- --time` que la opción existe; si no, registrar solo total y log.
- [ ] **Step 4:** Correr con un vuelo real de ~300 fotos en ambos modos; anotar tiempos totales y por etapa en `benchmark-resultados.md`, junto con el `available_assets` real de una tarea completada en WebODM (confirma los nombres `dsm.tif`, `dtm.tif` usados en Task 9; si difieren, corregir `ASSET_NAMES` de Task 9).
- [ ] **Step 5:** Commit `docs: instalación GPU y referencia CPU vs GPU`.

---

### Task 4: Ingesta de rásteres (COG + metadatos)

**Files:**
- Create: `backend/app/raster/__init__.py`, `backend/app/raster/ingest.py`
- Modify: `backend/tests/conftest.py` (fixture `make_geotiff(path, epsg=32614, origin=(500000, 2000100), size=(100, 100), pixel=1.0, crs=True) -> Path`, RGB uint8)
- Test: `backend/tests/test_raster_ingest.py`

**Interfaces:**
- Produces:
  - `@dataclass RasterInfo: epsg: int; bounds_wgs84: tuple[float, float, float, float]  # (oeste, sur, este, norte)`
  - `class RasterWithoutCRS(ValueError)`
  - `to_cog(src: Path, dst: Path) -> RasterInfo` — valida CRS con rasterio, convierte con `rio_cogeo.cog_translate` (perfil `deflate`), bounds con `rasterio.warp.transform_bounds(crs, "EPSG:4326", ...)`.

- [ ] **Step 1: Tests que fallan:**
  - `test_to_cog_returns_epsg_and_bounds` — fixture → `info.epsg == 32614`; `info.bounds_wgs84[0] == pytest.approx(-99.0, abs=1e-6)` (500000 E es el meridiano central de la zona 14); `norte > sur`.
  - `test_to_cog_output_is_valid_cog` — `rio_cogeo.cog_validate(dst)[0] is True`.
  - `test_raster_without_crs_raises` — fixture `crs=False` → `RasterWithoutCRS`.
- [ ] **Step 2:** FAIL → implementar → PASS.
- [ ] **Step 3:** Commit `feat: ingesta de rásteres a COG`.

---

### Task 5: Teselas PNG desde COG

**Files:**
- Create: `backend/app/raster/tiles.py`
- Test: `backend/tests/test_raster_tiles.py`

**Interfaces:**
- Consumes: COG de Task 4.
- Produces: `render_tile(cog: Path, z: int, x: int, y: int) -> bytes | None` — `rio_tiler.io.Reader(cog).tile(x, y, z)` → `.render(img_format="PNG")`; `None` si `TileOutsideBounds`.

- [ ] **Step 1: Tests que fallan:**
  - `test_tile_inside_returns_png` — x,y de `mercantile.tile(lon_centro, lat_centro, 18)` del COG fixture → bytes que empiezan con `b"\x89PNG"`.
  - `test_tile_outside_returns_none` — `mercantile.tile(0, 0, 18)` → `None`.
- [ ] **Step 2:** FAIL → implementar → PASS.
- [ ] **Step 3:** Commit `feat: render de teselas`.

---

### Task 6: Importador DXF → GeoJSON

**Files:**
- Create: `backend/app/design/__init__.py`, `backend/app/design/dxf_import.py`
- Modify: `backend/tests/conftest.py` (fixture `make_dxf(path, build: Callable[[Modelspace, Drawing], None], insunits: int = 6) -> Path` con `ezdxf.new("R2018")`)
- Test: `backend/tests/test_dxf_import.py`

**Interfaces:**
- Produces:
  - `@dataclass ImportResult: geojson: dict; summary: dict; warnings: list[str]` con `summary = {"por_tipo": {kind: n}, "skipped": {dxftype: n}, "capas": [{"nombre": str, "color": str, "n": int}], "bbox_wgs84": [o, s, e, n] | None}`
  - `class EmptyDesign(ValueError)`
  - `dxf_to_geojson(path: Path, source_epsg: int) -> ImportResult`
  - `__main__`: `python -m app.design.dxf_import <archivo.dxf> <epsg>` imprime `summary` y `warnings` en JSON.
- Reglas (solo modelspace):
  - `LINE`, `LWPOLYLINE`, `POLYLINE` 2D abiertos → `LineString`, `kind="linea"`; cerrados → `Polygon`, `kind="area"`. Bulges, `ARC` y `CIRCLE` se aproximan con `flattening(sagitta=0.05)` (5 cm); `CIRCLE` → `Polygon`, `ARC` → `LineString`.
  - `HATCH` → `Polygon` con la trayectoria exterior aplanada, `kind="area"`.
  - `INSERT` → `Point`, `kind="bloque"`, `bloque` (nombre), `rotacion` (grados), `atributos` (`{tag: text}`). No se explota el bloque.
  - `TEXT`/`MTEXT` → `Point`, `kind="texto"`, `texto` (MTEXT con `plain_text()`).
  - Otros tipos → contados en `summary["skipped"]`.
  - Propiedades comunes: `capa`, `color` (`#rrggbb`; BYLAYER → color de la capa; true color si existe; ACI → RGB con `ezdxf.colors.aci2rgb`), `handle`.
  - Reproyección `pyproj.Transformer.from_crs(source_epsg, 4326, always_xy=True)`.
  - Advertencia `"unidades"` si `doc.header.get("$INSUNITS", 0) not in (0, 6)`.
  - Ninguna entidad soportada → `EmptyDesign`.

- [ ] **Step 1: Tests que fallan:**
  - `test_line_on_central_meridian` — LINE (500000, 2000000)→(500000, 2000100), EPSG 32614 → lon de ambos vértices `== pytest.approx(-99.0, abs=1e-9)`.
  - `test_closed_polyline_is_polygon` — LWPOLYLINE cerrada de 4 vértices → `Polygon`, `kind == "area"`, anillo cerrado (primer == último).
  - `test_insert_keeps_block_and_attributes` — bloque `ASP-01` con ATTRIB `MODELO="5004"`, `RADIO="10.5"`, rotación 30 → `bloque == "ASP-01"`, `atributos == {"MODELO": "5004", "RADIO": "10.5"}`, `rotacion == 30`.
  - `test_bylayer_color_resolved` — capa `Principal` con ACI 1 → `color == "#ff0000"`.
  - `test_accented_layer_names_preserved` — capa `Válvulas` → `capa == "Válvulas"` y en `summary["capas"]`; el GeoJSON serializado con `json.dumps(..., ensure_ascii=False)` contiene `"Válvulas"`.
  - `test_unsupported_entities_counted` — un `SPLINE` + una `LINE` → `summary["skipped"] == {"SPLINE": 1}` y 1 feature.
  - `test_empty_dxf_raises` — sin entidades → `EmptyDesign`.
  - `test_feet_units_warning` — `insunits=2` → `"unidades" in result.warnings`.
- [ ] **Step 2:** FAIL → implementar → PASS.
- [ ] **Step 3:** Commit `feat: importador DXF a GeoJSON`.
- [ ] **Step 4 (cuando el usuario entregue la muestra en `muestras/`):** `uv run python -m app.design.dxf_import ../muestras/<archivo>.dxf <epsg>`; revisar con el usuario capas, bloques, atributos y `skipped`. Cada ajuste de reglas que pida la muestra entra con su propio test y commit `fix: ...`.

---

### Task 7: Persistencia (modelos y almacenamiento en disco)

**Files:**
- Create: `backend/app/db.py`, `backend/app/models.py`, `backend/app/storage.py`
- Test: `backend/tests/test_models.py`

**Interfaces:**
- Produces:
  - `Project`: `id`, `name: str`, `source: str | None  # "webodm" | "upload"`, `webodm_project_id: int | None`, `webodm_task_id: int | None`, `state: str  # "nuevo" | "procesando" | "listo" | "error"`, `progress: float`, `error: str | None`, `epsg: int | None`, `bounds_wgs84: list[float] | None` (JSON), `assets: dict` (JSON, p. ej. `{"ortho": true, "dsm": true, "dtm": false}`), `created_at`.
  - `DesignVersion`: `id`, `project_id` (FK), `version: int` (1, 2, 3… por proyecto), `filename: str`, `source_epsg: int`, `base_ref: str  # "webodm:<task_id>" | "upload:<sha256 de ortho.tif>"`, `summary: dict` (JSON), `warnings: list` (JSON), `created_at`.
  - `next_design_version(session, project_id: int) -> int`.
  - `storage.project_dir(data_dir: Path, project_id: int) -> Path` → `data_dir/projects/<id>/` con `ortho.tif`, `dsm.tif`, `dtm.tif`, `designs/v{n}.dxf`, `designs/v{n}.geojson`, `uploads/`.
  - `db.make_engine(url: str)`, `db.init_db(engine)` (`Base.metadata.create_all`), dependencia `get_session`.
- Sin migraciones en esta fase; Alembic entra cuando haya datos reales que conservar (Fase 2).

- [ ] **Step 1: Tests que fallan:** `test_design_versions_increment_per_project` (proyecto A: 1, 2; proyecto B: 1); `test_project_dir_layout` (rutas bajo `data_dir/projects/<id>/`).
- [ ] **Step 2:** FAIL → implementar → PASS.
- [ ] **Step 3:** Commit `feat: modelos de proyecto y versiones de diseño`.

---

### Task 8: API de proyectos, ortofoto subida, teselas y diseños

**Files:**
- Create: `backend/app/api/__init__.py`, `backend/app/api/projects.py`, `backend/app/api/designs.py`; Modify: `backend/app/main.py`
- Test: `backend/tests/test_api_projects.py`, `backend/tests/test_api_designs.py`

**Interfaces:**
- Consumes: `to_cog`, `render_tile`, `dxf_to_geojson`, modelos, `storage`.
- Produces (mensajes de error en español, campo `detail`):
  - `POST /api/projects` `{"name"}` → 201 `ProjectOut` = `{id, name, source, state, progress, error, epsg, bounds_wgs84, assets, designs: [{version, filename, created_at, warnings}]}`
  - `GET /api/projects` → `list[ProjectOut]`; `GET /api/projects/{id}` → `ProjectOut` o 404.
  - `POST /api/projects/{id}/ortho` multipart `file` (obligatorio), `dsm`, `dtm` (opcionales) → guarda en streaming (`shutil.copyfileobj` desde `UploadFile.file`), `to_cog`, `source="upload"`, `state="listo"`. Sin CRS → 422 `"La ortofoto no tiene sistema de coordenadas"`.
  - `GET /api/projects/{id}/ortho/tiles/{z}/{x}/{y}.png` → 200 `image/png` o 204.
  - `POST /api/projects/{id}/designs` multipart `file` (.dxf), form opcional `epsg` (por defecto `project.epsg`) → 201 `{version, summary, warnings}`; guarda `v{n}.dxf` y `v{n}.geojson`; `base_ref` según `source`. Añade `"fuera_de_ortofoto"` si `bbox_wgs84` no intersecta `project.bounds_wgs84`. Errores: sin ortofoto → 409 `"Primero carga la ortofoto del proyecto"`; `EmptyDesign` → 422 `"El DXF no contiene entidades soportadas"`; DXF ilegible (`ezdxf.DXFStructureError`/`IOError`) → 422 `"No se pudo leer el DXF"`.
  - `GET /api/projects/{id}/designs/latest.geojson` y `/designs/{version}.geojson` → GeoJSON o 404.

- [ ] **Step 1: Tests que fallan:** crear proyecto → 201, `state == "nuevo"`; subir GeoTIFF fixture → `state == "listo"`, `epsg == 32614`; GeoTIFF sin CRS → 422 con el mensaje; tesela dentro → 200 `image/png`, fuera → 204; importar DXF fixture → 201 `version == 1`, segundo → 2; DXF con LINE en `(550000, 2000000)` → `"fuera_de_ortofoto" in warnings`; DXF vacío → 422; archivo de texto con extensión .dxf → 422 `"No se pudo leer el DXF"`; DXF antes de ortofoto → 409; `latest.geojson` devuelve la v2.
- [ ] **Step 2:** FAIL → implementar → PASS.
- [ ] **Step 3:** Commit `feat: API de proyectos, teselas y diseños`.

---

### Task 9: Flujos con WebODM (vuelo nuevo, vincular tarea, sincronizar)

**Files:**
- Create: `backend/app/api/webodm_flows.py`; Modify: `backend/app/main.py` (dependencia `get_webodm_client`, sobreescribible en tests)
- Test: `backend/tests/test_api_webodm_flows.py` (cliente falso con la interfaz de Task 2)

**Interfaces:**
- Consumes: `WebODMClient`, `TaskStatus`, `FULL_TASK_OPTIONS`, `to_cog`.
- Produces:
  - `ASSET_NAMES = {"ortho": "orthophoto.tif", "dsm": "dsm.tif", "dtm": "dtm.tif"}`
  - `GET /api/webodm/projects` → `[{id, name, tasks: [{id, name, status, images_count}]}]`
  - `POST /api/projects/{id}/flight` multipart `images` (varios, obligatorio), `gcp` (.txt, opcional) → guarda en `uploads/` en streaming, crea proyecto WebODM si `webodm_project_id` es nulo, `create_task(..., FULL_TASK_OPTIONS, gcp=...)`, `source="webodm"`, `state="procesando"`, borra `uploads/` después de crear la tarea (también si falla, vía `finally`). WebODM inaccesible → 502 `"No se pudo conectar con WebODM"`.
  - `POST /api/projects/{id}/link` `{"webodm_project_id", "webodm_task_id"}` → guarda ids, `source="webodm"` y ejecuta la misma lógica que sync.
  - `POST /api/projects/{id}/sync` → `ProjectOut`. `QUEUED/RUNNING/None` → `state="procesando"`, `progress=running_progress`; `FAILED/CANCELED` → `state="error"`, `error=last_error or "Procesamiento cancelado"`; `COMPLETED` → si falta `orthophoto.tif` en `available_assets` → `state="error"`, `error="La tarea no generó ortofoto"`; si no, descarga los de `ASSET_NAMES` presentes, `to_cog` cada uno, `epsg`/`bounds` de la ortofoto, `assets` con lo que hubo, `state="listo"`. Si ya está `listo`, no hace nada.

- [ ] **Step 1: Tests que fallan:** vuelo nuevo → `create_task` recibe `options == {"dsm": True, "dtm": True}` y 3 imágenes, `uploads/` vacío después; sync RUNNING 0.4 → `progress == 0.4`; COMPLETED sin `dtm.tif` → `state == "listo"`, `assets == {"ortho": True, "dsm": True, "dtm": False}`; COMPLETED sin ortofoto → `state == "error"` con el mensaje; FAILED → `error == last_error`; segundo sync en `listo` no llama `download_asset`; link a tarea COMPLETED → `listo`; cliente que lanza `httpx.ConnectError` → 502.
- [ ] **Step 2:** FAIL → implementar → PASS.
- [ ] **Step 3:** Commit `feat: flujos de vuelo y vinculación con WebODM`.

---

### Task 10: Frontend — visor 2D con ortofoto y capas del diseño

**Files:**
- Create: `frontend/` (`npm create vite@latest frontend -- --template vanilla-ts`, más `cesium`, `vite-plugin-static-copy` para los assets de Cesium, `vitest`), `src/api.ts`, `src/viewer.ts`, `src/layers.ts`, `src/ui/projects.ts`, `src/ui/project.ts`, `src/layers.test.ts`

**Interfaces:**
- Consumes: endpoints de Tasks 8 y 9 (proxy de Vite `/api` → `http://localhost:8001`).
- Produces:
  - `layers.ts`: `groupByLayer(fc: FeatureCollection): Map<string, Feature[]>`; `styleFor(f: Feature): {color: string; width: number; fill: string | null; marker: "punto" | "texto" | null}` — líneas ancho 3; áreas con `fill` = color con alfa 0.25; `kind "bloque"` → `marker "punto"`; `kind "texto"` → `marker "texto"`.
  - `viewer.ts`: `createViewer(el: HTMLElement): Viewer` (CesiumJS, `baseLayer: false`, `sceneMode: SceneMode.SCENE2D`, sin widgets de ion, `Ion.defaultAccessToken = ""`); `showOrtho(viewer, projectId: number, bounds: [number, number, number, number])` con `UrlTemplateImageryProvider` (`/api/projects/{id}/ortho/tiles/{z}/{x}/{y}.png`, `rectangle` = bounds) y `flyTo` al rectángulo; `showDesign(viewer, fc): void`; `setLayerVisible(name: string, visible: boolean): void`; clic en entidad → ficha con `capa`, `bloque`, `atributos`, `texto`.
  - UI: lista de proyectos + "Nuevo proyecto"; página de proyecto con altas "Subir vuelo", "Vincular tarea de WebODM", "Subir ortofoto"; barra de progreso (polling a `/sync` cada 10 s mientras `procesando`); "Importar DXF" con EPSG prellenado; panel de capas con casillas; advertencias: `fuera_de_ortofoto` → "El diseño no cae sobre la ortofoto: revisa el EPSG del dibujo"; `unidades` → "El dibujo no está en metros".

- [ ] **Step 1: Tests que fallan (Vitest):** `groupByLayer` agrupa 3 features en 2 capas, una llamada "Válvulas"; `styleFor` de `Polygon` con `color "#ff0000"` → `fill == "rgba(255,0,0,0.25)"`; `styleFor` de `Point` con `kind "texto"` → `marker == "texto"`.
- [ ] **Step 2:** `npm test` FAIL → implementar → PASS; `npm run build` sin errores de tipos.
- [ ] **Step 3: Verificación en navegador:** `uv run uvicorn app.main:app --port 8001` + `npm run dev`; crear proyecto, subir GeoTIFF y DXF de fixture (o la muestra); comprobar que las líneas caen sobre la ortofoto, que las casillas ocultan capas y que el clic en un bloque muestra sus atributos. Adjuntar captura al reporte.
- [ ] **Step 4:** Commit `feat: visor 2D con ortofoto y diseño`.

---

### Task 11: Docker Compose y prueba de punta a punta en red local

**Files:**
- Create: `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `frontend/nginx.conf`; Modify: `README.md`

**Interfaces:**
- Servicios: `db` (postgres, volumen `pgdata`), `backend` (uvicorn :8001, volumen `./data:/app/data`, `VISOR_DATABASE_URL=postgresql+psycopg://visor:${POSTGRES_PASSWORD}@db/visor`, credenciales WebODM desde `.env`), `frontend` (nginx con `dist/`, proxy `/api` → backend, `client_max_body_size 0` y `proxy_request_buffering off` para vuelos de 2–4 GB, puerto `8080`). WebODM queda fuera de este compose; `VISOR_WEBODM_URL` apunta a él.

- [ ] **Step 1:** `docker compose up --build`; `curl http://localhost:8080/api/health` → `{"status":"ok"}`.
- [ ] **Step 2:** Con Postgres: crear proyecto, subir GeoTIFF, importar DXF, verlo en `http://localhost:8080`; `docker compose logs backend` sin errores.
- [ ] **Step 3 (en el servidor, con confirmación del usuario):** desplegar, vincular una tarea existente de WebODM y procesar un vuelo nuevo pequeño; verificar `listo` y el diseño de muestra sobre la ortofoto.
- [ ] **Step 4:** README con arranque, variables y flujo de uso. Commit `chore: despliegue con docker compose`.

---

## Fuera de este plan (planes siguientes)
Fase 2 (malla 3D Tiles, diseño sobre DTM, medición), Fase 3 (tarea preliminar, aviso de reprocesamiento), Fase 4 (usuarios, enlaces publicados, túnel HTTPS), curvas de nivel, perfiles, splats.
