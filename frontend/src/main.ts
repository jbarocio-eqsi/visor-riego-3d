import "cesium/Build/Cesium/Widgets/widgets.css";
import "./style.css";
import { showProject } from "./ui/project";
import { showProjects } from "./ui/projects";

const app = document.querySelector<HTMLElement>("#app")!;
let page: AbortController | undefined;

function navigate(): void {
  page?.abort();
  page = new AbortController();
  const project = /^#\/proyectos\/(\d+)$/.exec(location.hash);
  if (project) {
    void showProject(app, Number(project[1]), page.signal);
  } else {
    void showProjects(app, page.signal);
  }
}

window.addEventListener("hashchange", navigate);
window.addEventListener("pagehide", () => page?.abort());
window.addEventListener("pageshow", (event) => {
  if (event.persisted) navigate();
});
navigate();
