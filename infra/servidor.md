# Servidor de procesamiento con GPU

Servidor Ubuntu 24.04 con una NVIDIA RTX, Docker Engine y Docker Compose.

## Verificar la GPU

Desde la raíz del repositorio, ejecuta:

```bash
bash infra/check_gpu.sh
```

La RTX debe aparecer en la salida de `nvidia-smi` del servidor y del contenedor.

Si falla la prueba, instala el controlador NVIDIA recomendado para la RTX con `sudo ubuntu-drivers install` y reinicia si se actualizó el controlador. Comprueba que `nvidia-smi` funciona en el servidor. Configura el repositorio APT según la guía de instalación de NVIDIA Container Toolkit y ejecuta:

```bash
sudo apt-get update
sudo apt-get install -y nvidia-container-toolkit
sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker
```

Vuelve a ejecutar `bash infra/check_gpu.sh` y comprueba que se lista la RTX en el contenedor.

## Instalar WebODM

```bash
git clone https://github.com/WebODM/WebODM --config core.autocrlf=input --depth 1
cd WebODM
./webodm.sh start --gpu
```

Abre `http://<servidor>:8000` y completa la configuración inicial. Desde la administración de usuarios, crea una cuenta de servicio para el visor y concédele acceso a los proyectos que debe consultar. En **Nodos de procesamiento**, comprueba que el nodo ODX está en línea y que ofrece procesamiento GPU. Ejecuta una tarea de prueba en ese nodo y busca `nvidia-smi detected` en el registro de procesamiento.

Comprueba la autenticación del visor desde el servidor o desde una red de confianza. Sustituye los marcadores:

```bash
curl -s -X POST 'http://<servidor>:8000/api/token-auth/' \
    --data-urlencode 'username=<usuario>' \
    --data-urlencode 'password=<contraseña>'
```

La respuesta esperada tiene la forma `{"token": "<token>"}`.

## Medir CPU y GPU

Desde la raíz del repositorio del visor, ejecuta ambos modos con la misma carpeta de unas 300 fotos:

```bash
bash infra/benchmark.sh '/ruta/al/vuelo' cpu
bash infra/benchmark.sh '/ruta/al/vuelo' gpu
```

Cada corrida copia las imágenes y guarda `log.txt` y `resumen.txt` bajo `bench/<modo>-<fecha>/`. Si ODX admite `--time` y genera el archivo de tiempos, el script coloca `benchmark.txt` junto al resumen. Pasa los resultados a [benchmark-resultados.md](benchmark-resultados.md). Copia también el campo `available_assets` de una tarea completada en WebODM y comprueba los nombres `dsm.tif` y `dtm.tif`.
