# Visor de riego

Aplicación web para visualizar ortofotos y diseños de riego en la red local. Permite procesar vuelos con WebODM, vincular tareas existentes y superponer diseños DXF sobre la ortofoto.

## Despliegue en red local

Instala Docker con Docker Compose v2 en el servidor y permite el acceso al puerto TCP 8080 desde la red local. WebODM se ejecuta por separado. Consulta [la guía del servidor](infra/servidor.md).

Desde la raíz del repositorio:

```sh
cp .env.example .env
mkdir -p data
```

Edita `.env` y completa las variables:

| Variable | Valor |
| --- | --- |
| `POSTGRES_PASSWORD` | Contraseña alfanumérica para PostgreSQL. |
| `VISOR_WEBODM_URL` | URL de WebODM accesible desde el backend. Por defecto, `http://host.docker.internal:8000`. |
| `VISOR_WEBODM_USERNAME` | Usuario de WebODM para vincular tareas y procesar vuelos. |
| `VISOR_WEBODM_PASSWORD` | Contraseña del usuario de WebODM. |

En un servidor Linux, asigna el directorio de datos al usuario del contenedor antes de arrancar:

```sh
sudo chown 10001:10001 data
docker compose up -d --build
```

Si omites `mkdir -p data` y `sudo chown 10001:10001 data`, Docker crea `data/` con el usuario `root` como propietario y el backend falla con errores de permisos.

El puerto TCP 8000 de WebODM debe ser accesible desde la red puente de Docker. Configura el firewall del servidor para permitir ese tráfico.

Abre `http://<servidor>:8080` desde la red local. En el servidor, verifica el servicio con `curl http://localhost:8080/api/health`. La respuesta esperada es `{"status":"ok"}`.

## Flujo de uso

1. Crea un proyecto.
2. Sube un vuelo para procesarlo en WebODM, vincula una tarea existente o sube directamente una ortofoto GeoTIFF.
3. Cuando la ortofoto esté lista, importa el DXF y revisa el diseño superpuesto en el visor.

La subida de vuelos admite hasta 5 000 archivos por solicitud, incluido el GCP si se adjunta. Si un vuelo supera ese límite, divídelo en lotes y sube cada lote en un proyecto distinto.

La subida se guarda temporalmente en el contenedor y luego se copia a `data/` para enviarla a WebODM. Reserva espacio en disco para el doble del tamaño del vuelo.

Consulta los registros con `docker compose logs backend`.

## Fases futuras

- **Simulación de los chorros de los aspersores en 3D.** Cada aspersor del diseño mostrará su riego sobre el terreno:
  - **Rotores:** una cortina de agua que gira alrededor del aspersor, con el alcance y el arco configurados en el diseño.
  - **Aspersores fijos:** solo el arco de riego, sin movimiento.
- Malla `.obj` a 3D Tiles, fichas de información y medición.

## Desarrollo y pruebas

Para iniciar el backend, instala Python 3.13 y uv, y ejecuta desde `backend/`:

```sh
uv sync --frozen
uv run uvicorn app.main:app --port 8001
```

En otra terminal, con Node.js 24, ejecuta desde `frontend/`:

```sh
npm ci
npm run dev
```

Ejecuta las pruebas con `uv run pytest` en `backend/` y `npm test` en `frontend/`.
