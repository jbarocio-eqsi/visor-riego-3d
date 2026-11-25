# Visor de Riego 3D sobre WebODM con GPU — Diseño

Fecha: 2026-11-19 · Estado: borrador para aprobación

## 1. Intención (por qué)

EQSI diseña sistemas de riego a partir de levantamientos con drones DJI Mini 3 / Mini 5 (vuelos planeados en Litchi Hub/Pilot). Hoy:

1. Vuelo → fotos.
2. WebODM genera la ortofoto (lento con muchas imágenes).
3. La ortofoto georreferenciada (GeoTIFF, **coordenadas reales UTM**) se inserta en AutoCAD y el diseño se dibuja con RainCAD.
4. **No existe** forma de ver ese diseño de vuelta sobre la ortofoto y sobre un modelo 3D interactivo, ni de compartirlo con el cliente.

El objetivo es (a) acelerar el procesamiento usando la GPU NVIDIA RTX del servidor local y (b) construir un visor web donde el diseño de RainCAD (DXF) se sobreponga a la ortofoto en 2D y se monte sobre el modelo 3D, compartible con clientes por enlace.

La investigación (nov-2026) no encontró ninguna herramienta (DroneDeploy, Pix4Dfields, WebODM) que muestre un diseño CAD de riego sobre el modelo 3D; en la práctica se diseña en otro software. Ese es el valor diferencial.

## 2. Metas, no-metas, anti-metas

**Metas**
- G1. Procesamiento con GPU en el servidor; medir la mejora contra CPU con un vuelo real (~300 fotos).
- G2. Vista previa rápida: ortofoto preliminar en minutos, antes del procesamiento completo.
- G3. Importar el DXF exportado de AutoCAD/RainCAD y sobreponerlo a la ortofoto sin alineación manual (coordenadas reales).
- G4. Visor 3D interactivo: modelo texturizado/terreno con las líneas del diseño siguiendo el relieve, capas encendibles por capa de RainCAD, ficha de atributos de aspersores/válvulas.
- G5. Compartir un proyecto con un cliente mediante enlace de solo lectura; el equipo entra con usuario.

**No-metas (por ahora)**
- No dibujar ni editar el diseño en la herramienta: RainCAD sigue siendo la fuente.
- No reemplazar el motor fotogramétrico (no pipeline propio).
- No planear vuelos (Litchi lo cubre).
- Curvas de nivel: fuera de la primera entrega, pero la arquitectura debe permitirlas (salen del mismo DSM).

**Anti-metas (sería un fracaso aunque "funcione")**
- Que el diseño quede desplazado respecto a la ortofoto o "flotando"/enterrado en 3D.
- Que el cliente pueda ver proyectos de otros clientes o que el servidor quede expuesto sin control.
- Que actualizar WebODM rompa el visor.
- Que sea más lento o más pasos que el flujo actual.

## 3. Restricciones

- Servidor local Ubuntu con NVIDIA RTX (modelo, VRAM y RAM por confirmar con `nvidia-smi` / `free -h`).
- Vuelos típicos ≤ ~300 fotos.
- Drones sin RTK: precisión absoluta del GPS de varios metros (sobre todo en altura). El diseño se dibuja sobre la misma ortofoto, así que la coherencia 2D es relativa a ella; la altura absoluta del 3D no es confiable sin puntos de control (GCP). WebODM ya soporta GCP.
- WebODM ahora usa el motor **ODX** (fork de ODM; modo GPU `./webodm.sh start --gpu`). En ODM clásico la GPU acelera solo extracción de características (~10×) y densificación (~2.5×); ganancia total reportada 15–45 %. Por eso G1 incluye medir.
- Licencia: WebODM/ODX son AGPL. El visor es una aplicación aparte que consume su API, no se modifica WebODM.
- No incluir datos de clientes ni credenciales en el código.

## 4. Enfoques considerados

| | Enfoque | Pros | Contras |
|---|---|---|---|
| **A (elegido)** | WebODM/ODX con GPU como motor + visor de riego propio que consume su API | Velocidad GPU en días; esfuerzo en lo diferencial; motor intercambiable | Dos piezas que mantener |
| B | Plugin dentro de WebODM | Una sola app | Acoplado al sistema de plugins; visor 3D limitado; se rompe con actualizaciones |
| C | Pipeline propio (COLMAP 4/GLOMAP CUDA + OpenMVS) | Control y velocidad máximos | Meses para igualar a WebODM (GCP, calidad de ortofoto) |

Elegido A por el usuario: resuelve velocidad y diseño 3D por separado, y deja abierta la puerta a cambiar de motor.

## 5. Diseño

### 5.1 Componentes

```
[Litchi] → fotos → [Visor: subir/crear proyecto] ──API──> [WebODM/ODX GPU (Docker)]
                                   │                          │ ortofoto, DSM, malla 3D
                                   ▼                          ▼
                     [Backend visor] <──── descarga de resultados
                       · importa DXF (RainCAD)
                       · reproyecta UTM → WGS84
                       · muestrea DSM para altura de líneas
                       · convierte malla → 3D Tiles
                       · proyectos, usuarios, enlaces de cliente
                                   │
                                   ▼
                     [Frontend visor (navegador)]
                       · 2D: ortofoto + capas del diseño
                       · 3D: modelo + diseño pegado al terreno
```

### 5.2 Procesamiento y vista previa (G1, G2)
- WebODM/ODX en Docker con GPU en el servidor.
- Por cada vuelo, el visor lanza dos tareas: **preliminar** (`fast-orthophoto`, solo ortofoto) y **completa** (ortofoto + DSM + **DTM** + malla texturizada). La preliminar solo sirve para revisar cobertura y calidad del vuelo; **el diseño se dibuja siempre sobre la ortofoto de la tarea completa** (decisión del usuario), porque sin RTK ambas pueden diferir metros.
- La tarea completa se marca como "base de diseño" del proyecto. Cada versión del DXF queda ligada a la tarea sobre la que se dibujó. Si el proyecto se reprocesa, el visor avisa que los diseños existentes corresponden a otra base y no la sustituye en automático.
- Los GCP (si se usan) se suben desde el visor junto con las fotos y se envían a WebODM por su API, para que el visor sea el único punto de entrada.
- Las fotos se suben solo desde la red local de la oficina (decisión del usuario); el acceso por internet es solo para ver.
- Progreso de cada tarea visible en el visor.

**Importar proyectos antiguos** (decisión del usuario): dos vías de alta además del vuelo nuevo:
1. Vincular una tarea ya procesada en WebODM (por proyecto/tarea) y descargar sus resultados.
2. Subir a mano un GeoTIFF de ortofoto (y DSM/DTM o malla si existen) más el DXF histórico. Sin malla, el 3D usa el DTM/DSM como terreno con la ortofoto encima.
- Fase 0: prueba de referencia CPU vs GPU con un vuelo real, registrando tiempo por etapa.

### 5.3 Importación del diseño (G3)
- Entrada: DXF exportado desde AutoCAD (formato más abierto que DWG).
- El usuario indica el sistema de coordenadas del dibujo (EPSG UTM); por defecto se propone el de la ortofoto del proyecto.
- Se conservan capas, colores y tipos de entidad:
  - Polilíneas/líneas → tuberías (principal, lateral, etc. según capa).
  - Polígonos/hatch cerrados → áreas/sectores de riego.
  - Bloques (INSERT) con atributos → aspersores, válvulas, goteros; se guarda posición, rotación y atributos (modelo, boquilla, radio si existe).
  - Textos → etiquetas.
- La estructura real de capas y bloques de RainCAD **se confirma con un DXF de muestra** antes de fijar el mapeo.
- Un proyecto puede tener varias versiones del diseño (re-importar sin perder la anterior).

### 5.4 Visor 2D/3D (G4)
- Un solo visor geoespacial en el navegador con modo 2D (vista cenital de la ortofoto) y 3D.
- 3D: malla texturizada de WebODM convertida a 3D Tiles para navegación fluida. La altura del diseño se toma del **DTM** (suelo desnudo), no del DSM, para que tuberías y aspersores no queden sobre copas de árboles o techos. Donde la malla tapa el suelo (vegetación), las líneas pueden dibujarse siempre visibles (sin ocultarse tras la malla) con un interruptor.
- Panel de capas por capa de RainCAD; clic en aspersor/válvula muestra su ficha; radios de cobertura opcionales.
- Herramientas mínimas: medir distancia y área.

### 5.5 Acceso y compartir (G5)
- Equipo: usuario y contraseña.
- Cliente: enlace de solo lectura por proyecto (token aleatorio, revocable, con caducidad opcional); solo ve ese proyecto. Ve la versión del diseño que el equipo marque como **publicada** (no borradores ni la ortofoto preliminar).
- El servidor se publica a internet sin abrir puertos (túnel tipo Cloudflare Tunnel o similar, con HTTPS). WebODM **no** se expone; solo el visor.

### 5.6 Preparado para el futuro
- Curvas de nivel generadas del DSM como capa más.
- Perfil de elevación a lo largo de una tubería (útil para presiones).
- Gaussian splats (ODX ya los genera) como vista fotorrealista alternativa.
- Motor intercambiable (OpenReco/COLMAP) detrás de la misma interfaz.

### 5.7 Orden de entrega
1. **Fase 0 – Motor GPU:** verificar hardware, levantar WebODM/ODX con GPU, prueba de referencia CPU vs GPU con un vuelo real.
2. **Fase 1 – Tramo mínimo:** proyecto (nuevo o importado) → ortofoto completa → importar DXF de muestra → verlo en 2D sobre la ortofoto. Uso solo en red local.
3. **Fase 2 – 3D:** malla en 3D Tiles, diseño sobre DTM, capas, fichas, medición.
4. **Fase 3 – Vista previa y versiones:** tarea preliminar, versiones de diseño, aviso de reprocesamiento.
5. **Fase 4 – Clientes:** usuarios, enlaces publicados, túnel HTTPS.
6. Después: curvas de nivel, perfiles, splats.

## 6. Decisiones del usuario
- Enfoque A.
- El diseño se hace en AutoCAD + RainCAD y se dibuja en coordenadas reales.
- Clientes verán su proyecto por enlace.
- Servidor Ubuntu; vuelos ≤ ~300 fotos.
- Se diseña siempre sobre la ortofoto completa; la preliminar es solo para revisar.
- Proyectos nuevos y también importar antiguos (tareas WebODM o GeoTIFF + DXF).
- Las fotos se suben desde la red local de la oficina.

## 7. Decisiones propias (corregibles)
- Entrada DXF en lugar de DWG.
- Dos tareas por vuelo (preliminar + completa) como "vista previa".
- Exposición por túnel con HTTPS, sin exponer WebODM.
- Altura del diseño desde DTM (no DSM).
- GCP se suben desde el visor.
- El cliente ve solo la versión publicada.
- Orden de entrega de la sección 5.7.
- Pila sugerida (a confirmar en el plan): backend Python (FastAPI, ezdxf, pyproj, rasterio/GDAL), base PostgreSQL+PostGIS, frontend con CesiumJS (3D Tiles, terreno, líneas pegadas al suelo), conversión de malla con Obj2Tiles; todo en Docker Compose junto a WebODM.

## 8. Lo que queda al constructor
- Versiones exactas, estructura del repositorio, esquema de base de datos, pruebas.
- Cómo servir la ortofoto (teselas desde WebODM o COG propio).
- Parámetros de ODX para la pasada preliminar y la completa.

## 9. Pendientes por verificar
- Hardware del servidor (GPU, VRAM, RAM, disco).
- DXF de muestra de RainCAD + su ortofoto.
- Soporte de Mini 3 en Litchi Pilot (Mini 5 Pro: vía Litchi Hub → KMZ → DJI Fly).
