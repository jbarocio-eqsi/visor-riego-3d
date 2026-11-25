import { api } from "../api";

export async function showProjects(root: HTMLElement, signal: AbortSignal): Promise<void> {
  root.innerHTML = `
    <section class="projects">
      <h1>Proyectos</h1>
      <form>
        <label>Nombre del proyecto <input name="name" required></label>
        <button>Nuevo proyecto</button>
      </form>
      <p class="error" role="alert" hidden></p>
      <ul aria-label="Proyectos existentes"></ul>
    </section>`;
  const form = root.querySelector("form")!;
  const button = form.querySelector("button")!;
  const name = form.querySelector("input")!;
  const error = root.querySelector<HTMLElement>(".error")!;
  const list = root.querySelector("ul")!;
  function report(reason: unknown): void {
    if (signal.aborted) return;
    error.textContent = reason instanceof Error ? reason.message : "No se pudo completar la solicitud.";
    error.hidden = false;
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!name.value.trim()) {
      report(new Error("Escribe un nombre para el proyecto."));
      name.focus();
      return;
    }
    button.disabled = true;
    error.hidden = true;
    try {
      const project = await api.createProject(name.value.trim(), signal);
      if (!signal.aborted) location.hash = `#/proyectos/${project.id}`;
    } catch (reason) {
      report(reason);
    } finally {
      button.disabled = false;
    }
  });

  try {
    const projects = await api.listProjects(signal);
    if (signal.aborted) return;
    if (!projects.length) {
      const empty = document.createElement("li");
      empty.textContent = "Aún no hay proyectos.";
      list.append(empty);
    }
    for (const project of projects) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.href = `#/proyectos/${project.id}`;
      link.textContent = project.name;
      item.append(link, ` · ${project.state}`);
      list.append(item);
    }
  } catch (reason) {
    report(reason);
  }
}
