import { api, type Project } from "../api";
import { groupByLayer } from "../layers";
import {
  createViewer,
  refreshTerrain,
  setLayerVisible,
  setLinesAlwaysVisible,
  setViewMode,
  showDesign,
  showOrtho,
} from "../viewer";

const warningMessages = new Map([
  ["fuera_de_ortofoto", "El diseño no cae sobre la ortofoto: revisa el EPSG del dibujo"],
  ["unidades", "El dibujo no está en metros"],
  ["coordenadas_invalidas", "Algunas entidades tienen coordenadas fuera de la proyección: revisa el EPSG del dibujo"],
]);

export async function showProject(root: HTMLElement, id: number, signal: AbortSignal): Promise<void> {
  root.innerHTML = `
    <header class="project-heading">
      <a href="#/">Volver a proyectos</a>
      <h1>Cargando proyecto…</h1>
      <p class="error" role="alert" hidden></p>
    </header>
    <div class="project-layout" hidden>
      <aside class="controls" aria-label="Controles del proyecto">
        <div class="status" aria-live="polite">
          <p class="state"></p>
          <p class="upload-status" hidden></p>
          <progress max="1" aria-label="Progreso del procesamiento" hidden></progress>
          <p class="project-error" hidden></p>
        </div>
        <div class="view-mode-controls">
          <button id="btn-2d" class="btn-mode active" aria-pressed="true">2D</button>
          <button id="btn-3d" class="btn-mode" aria-pressed="false" disabled>3D</button>
          <label class="lines-visible-label" id="lines-visible-label" hidden>
            <input type="checkbox" id="lines-always-visible" checked>
            Líneas siempre visibles
          </label>
        </div>
        <details>
          <summary>Subir vuelo</summary>
          <form id="flight">
            <label>Imágenes (mínimo 2) <input type="file" name="images" multiple required accept=".jpg,.jpeg,.tif,.tiff,.png"></label>
            <label>Archivo GCP (opcional) <input type="file" name="gcp"></label>
            <button>Subir vuelo</button>
          </form>
        </details>
        <details id="webodm">
          <summary>Vincular tarea de WebODM</summary>
          <form id="link">
            <label>Tarea <select name="task" required disabled><option value="">Elige una tarea</option></select></label>
            <p class="webodm-status" aria-live="polite" hidden></p>
            <button disabled>Vincular tarea</button>
          </form>
        </details>
        <details>
          <summary>Subir ortofoto</summary>
          <form id="ortho">
            <label>Ortofoto GeoTIFF <input type="file" name="file" required accept=".tif,.tiff"></label>
            <label>DSM (opcional) <input type="file" name="dsm" accept=".tif,.tiff"></label>
            <label>DTM (opcional) <input type="file" name="dtm" accept=".tif,.tiff"></label>
            <button>Subir ortofoto</button>
          </form>
        </details>
        <details>
          <summary>Importar DXF</summary>
          <form id="design">
            <label>Archivo DXF <input type="file" name="file" required accept=".dxf"></label>
            <label>EPSG <input type="number" name="epsg" min="1" step="1"></label>
            <button>Importar DXF</button>
          </form>
        </details>
        <ul class="warnings" aria-label="Advertencias del diseño" aria-live="polite" hidden></ul>
        <p class="skipped-entities" aria-live="polite" hidden></p>
        <fieldset>
          <legend>Capas del diseño</legend>
          <div class="layers"></div>
        </fieldset>
      </aside>
      <div class="map" aria-label="Visor 2D"></div>
    </div>`;

  const title = root.querySelector("h1")!;
  const layout = root.querySelector<HTMLElement>(".project-layout")!;
  const map = root.querySelector<HTMLElement>(".map")!;
  const error = root.querySelector<HTMLElement>(".error")!;
  const projectError = root.querySelector<HTMLElement>(".project-error")!;
  const state = root.querySelector<HTMLElement>(".state")!;
  const uploadStatus = root.querySelector<HTMLElement>(".upload-status")!;
  const progress = root.querySelector("progress")!;
  const epsg = root.querySelector<HTMLInputElement>("[name=epsg]")!;
  const warnings = root.querySelector<HTMLElement>(".warnings")!;
  const skippedEntities = root.querySelector<HTMLElement>(".skipped-entities")!;
  const panel = root.querySelector<HTMLElement>(".layers")!;
  const webOdm = root.querySelector<HTMLDetailsElement>("#webodm")!;
  const tasks = webOdm.querySelector("select")!;
  const webOdmStatus = webOdm.querySelector<HTMLElement>(".webodm-status")!;
  const buttons = Array.from(root.querySelectorAll("button"));
  const linkButton = webOdm.querySelector("button")!;

  // Botones 2D/3D
  const btn2D = root.querySelector<HTMLButtonElement>("#btn-2d")!;
  const btn3D = root.querySelector<HTMLButtonElement>("#btn-3d")!;
  const linesVisibleLabel = root.querySelector<HTMLElement>("#lines-visible-label")!;
  const linesAlwaysVisibleCheckbox = root.querySelector<HTMLInputElement>("#lines-always-visible")!;

  let project: Project | undefined;
  let viewer: ReturnType<typeof createViewer> | undefined;
  let previousEpsg: number | null | undefined;
  let orthoBounds: string | undefined;
  let designVersion: number | undefined;
  let pollTimer: number | undefined;
  let busy = true;
  let syncPending = false;
  let tasksLoading = false;
  let currentMode: "2D" | "3D" = "2D";

  signal.addEventListener("abort", () => {
    window.clearTimeout(pollTimer);
    viewer?.destroy();
  }, { once: true });

  function report(reason: unknown): void {
    if (signal.aborted) return;
    error.textContent = reason instanceof Error ? reason.message : "No se pudo completar la solicitud.";
    error.hidden = false;
  }

  function updateButtons(): void {
    for (const button of buttons) button.disabled = busy || syncPending;
    linkButton.disabled ||= !tasks.value;
    // Los botones de modo no se bloquean con busy/syncPending, pero sí sin visor o sin relieve
    btn2D.disabled = !viewer;
    btn3D.disabled = !viewer || !hasRelief(project);
  }

  function hasRelief(proj: Project | undefined): boolean {
    return !!(proj?.assets?.dtm || proj?.assets?.dsm);
  }

  function displayWarnings(codes: string[]): void {
    warnings.replaceChildren();
    warnings.hidden = !codes.length;
    for (const code of codes) {
      const item = document.createElement("li");
      item.textContent = warningMessages.get(code) ?? code;
      warnings.append(item);
    }
  }

  async function displayProject(next: Project, refreshOrtho = false): Promise<void> {
    if (signal.aborted) return;
    project = next;
    title.textContent = next.name;
    state.textContent = `Estado: ${next.state}`;
    progress.hidden = next.state !== "procesando";
    progress.value = next.progress;
    projectError.textContent = next.error ?? "";
    projectError.hidden = !next.error;
    if (next.epsg !== previousEpsg) {
      previousEpsg = next.epsg;
      epsg.value = next.epsg?.toString() ?? "";
    }

    // Actualizar disponibilidad del botón 3D según assets
    btn3D.disabled = !viewer || !hasRelief(next);

    if (viewer && next.assets.ortho && next.bounds_wgs84) {
      const bounds = next.bounds_wgs84.join(",");
      if (refreshOrtho || bounds !== orthoBounds) {
        showOrtho(viewer, id, next.bounds_wgs84);
        orthoBounds = bounds;
        // Un DTM nuevo (ortofoto reemplazada o procesamiento terminado) invalida las alturas cacheadas
        if (currentMode === "3D" && hasRelief(next)) refreshTerrain(viewer, id);
      }
    }
    // Si el relieve desapareció estando en 3D, volver a 2D
    if (currentMode === "3D" && !hasRelief(next)) setMode("2D");

    const latest = next.designs.at(-1);
    if (!latest || latest.version === designVersion) return;
    displayWarnings(latest.warnings);
    const collection = await api.latestDesign(id, signal);
    if (signal.aborted) return;
    if (viewer) showDesign(viewer, collection);
    const unchecked = new Set(Array.from(panel.querySelectorAll<HTMLInputElement>("input:not(:checked)"),
      (input) => input.value));
    panel.replaceChildren();
    for (const name of groupByLayer(collection).keys()) {
      const label = document.createElement("label");
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.value = name;
      checkbox.checked = !unchecked.has(name);
      checkbox.addEventListener("change", () => setLayerVisible(name, checkbox.checked));
      label.append(checkbox, name);
      panel.append(label);
    }
    designVersion = latest.version;
  }

  function scheduleSync(): void {
    window.clearTimeout(pollTimer);
    if (!signal.aborted && !busy && project?.state === "procesando") {
      pollTimer = window.setTimeout(syncProject, 10_000);
    }
  }

  async function syncProject(): Promise<void> {
    if (signal.aborted || busy || project?.state !== "procesando") return;
    syncPending = true;
    updateButtons();
    try {
      const next = await api.sync(id, signal);
      error.hidden = true;
      await displayProject(next, next.state === "listo");
    } catch (reason) {
      report(reason);
    } finally {
      syncPending = false;
      updateButtons();
      scheduleSync();
    }
  }

  function onSubmit(formId: string, action: (data: FormData) => Promise<void>): void {
    const form = root.querySelector<HTMLFormElement>(`#${formId}`)!;
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (busy || syncPending || signal.aborted) return;
      const data = new FormData(form);
      for (const [name, value] of Array.from(data)) {
        if (value instanceof File && !value.name) data.delete(name);
      }
      const inputs = Array.from(form.querySelectorAll<HTMLInputElement>("input[type=file]"));
      busy = true;
      window.clearTimeout(pollTimer);
      updateButtons();
      error.hidden = true;
      if (formId === "flight" || formId === "ortho") {
        uploadStatus.hidden = false;
        uploadStatus.textContent = "Subiendo archivos… no cierres esta página";
      }
      try {
        await action(data);
        for (const input of inputs) input.value = "";
      } catch (reason) {
        report(reason);
      } finally {
        uploadStatus.hidden = true;
        uploadStatus.textContent = "";
        busy = false;
        updateButtons();
        scheduleSync();
      }
    });
  }

  onSubmit("ortho", async (data) => displayProject(await api.uploadOrtho(id, data, signal), true));
  onSubmit("flight", async (data) => displayProject(await api.uploadFlight(id, data, signal)));
  onSubmit("link", async () => {
    const option = tasks.selectedOptions[0];
    const next = await api.linkTask(id, Number(option.dataset.projectId), option.value, signal);
    await displayProject(next, next.state === "listo");
  });
  onSubmit("design", async (data) => {
    if (!data.get("epsg")) data.delete("epsg");
    const imported = await api.importDesign(id, data, signal);
    if (signal.aborted) return;
    displayWarnings(imported.warnings);
    const skipped = imported.summary.skipped;
    const entries = skipped && typeof skipped === "object" ? Object.entries(skipped) : [];
    skippedEntities.hidden = !entries.length;
    skippedEntities.textContent = entries.length
      ? `Entidades omitidas: ${entries.map(([type, count]) => `${type} (${count})`).join(", ")}`
      : "";
    await displayProject(await api.getProject(id, signal));
  });

  tasks.addEventListener("change", updateButtons);
  webOdm.addEventListener("toggle", async () => {
    if (!webOdm.open || tasksLoading || !tasks.disabled || signal.aborted) return;
    tasksLoading = true;
    webOdmStatus.hidden = false;
    webOdmStatus.textContent = "Cargando tareas…";
    try {
      const remote = await api.webOdmProjects(signal);
      if (signal.aborted) return;
      for (const project of remote) {
        if (!project.tasks.length) continue;
        const group = document.createElement("optgroup");
        group.label = project.name;
        for (const task of project.tasks) {
          const option = new Option(task.name ?? task.id, task.id);
          option.dataset.projectId = String(project.id);
          group.append(option);
        }
        tasks.append(group);
      }
      tasks.disabled = tasks.options.length <= 1;
      webOdmStatus.hidden = !tasks.disabled;
      webOdmStatus.textContent = "No hay tareas disponibles.";
    } catch (reason) {
      if (!signal.aborted) {
        webOdmStatus.textContent = reason instanceof Error ? reason.message : "No se pudieron cargar las tareas.";
      }
    } finally {
      tasksLoading = false;
      updateButtons();
    }
  });

  function setMode(mode: "2D" | "3D"): void {
    if (!viewer || currentMode === mode) return;
    currentMode = mode;
    const is3D = mode === "3D";
    setViewMode(viewer, mode, id, linesAlwaysVisibleCheckbox.checked, project?.bounds_wgs84 ?? null);
    btn3D.setAttribute("aria-pressed", String(is3D));
    btn2D.setAttribute("aria-pressed", String(!is3D));
    btn3D.classList.toggle("active", is3D);
    btn2D.classList.toggle("active", !is3D);
    linesVisibleLabel.hidden = !is3D;
    map.setAttribute("aria-label", is3D ? "Visor 3D" : "Visor 2D");
  }

  btn2D.addEventListener("click", () => setMode("2D"));
  btn3D.addEventListener("click", () => setMode("3D"));

  // Listener interruptor "Líneas siempre visibles"
  linesAlwaysVisibleCheckbox.addEventListener("change", () => {
    if (viewer && currentMode === "3D") {
      setLinesAlwaysVisible(viewer, linesAlwaysVisibleCheckbox.checked);
    }
  });

  updateButtons();
  try {
    const initial = await api.getProject(id, signal);
    if (signal.aborted) return;
    layout.hidden = false;
    try {
      viewer = createViewer(map);
    } catch {
      map.textContent = "No se pudo iniciar el visor 2D.";
    }
    await displayProject(initial);
  } catch (reason) {
    if (!project) title.textContent = "Proyecto";
    report(reason);
  } finally {
    busy = false;
    updateButtons();
    scheduleSync();
  }
}
