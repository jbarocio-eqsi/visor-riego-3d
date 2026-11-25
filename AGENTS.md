# AGENTS.md — Visor de riego (ODM)

Instrucciones técnicas compartidas para agentes programadores (**Antigravity** y **Codex**) en este repositorio.

## Descripción del proyecto
Aplicación web en red local para visualizar ortofotos (WebODM / GeoTIFF) y superponer diseños de riego DXF.

## Estructura
- `backend/`: API y procesamiento en Python >=3.12 (`uv`, FastAPI, Uvicorn, SQLAlchemy, psycopg, httpx, ezdxf, pyproj, rasterio, rio-cogeo, rio-tiler).
- `frontend/`: Visor web en TypeScript + Vite + Cesium + Vitest.
- `infra/`: Guías y configuración de despliegue (`infra/servidor.md`, `docker-compose.yml`).
- `docs/`: Documentación y notas de diseño.

## Comandos de verificación

### Backend (ejecutar desde `backend/`)
- Pruebas: `uv run pytest`
- Lint: `uv run ruff check .`
- Servidor local de desarrollo: `uv run uvicorn app.main:app --port 8001`

### Frontend (ejecutar desde `frontend/`)
- Typecheck + Build: `npm run build` (`tsc --noEmit && vite build`)
- Pruebas: `npm test` (`vitest run`)
- Servidor local de desarrollo: `npm run dev`

## Reglas para workers
1. Si existe un contrato en `.tasks/<id>.md`, cumple estrictamente su alcance y modifica solo los archivos permitidos.
2. Nunca modifiques ni leas credenciales reales en `.env`, ni alteres `data/`, `muestras/` o `bench/`.
3. No hagas `git commit` ni `git push` salvo que el contrato `.tasks/<id>.md` lo pida explícitamente.
4. No dejes archivos temporales fuera de `.tasks/`.
5. Ejecuta siempre las verificaciones relevantes (`uv run pytest`, `uv run ruff check .`, `npm run build`, `npm test`) antes de reportar la tarea como terminada.
