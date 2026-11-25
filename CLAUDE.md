# Orquestación en ODM (Visor de riego)

Lee `AGENTS.md` para las reglas técnicas, stack y comandos de verificación del proyecto. En este repositorio **Claude Code actúa como Orquestador**, delegando implementación a **Antigravity (`agy`)** y **Codex (`codex`)**.

## Flujo de trabajo en ODM

1. **Rama base actual:** verifica con `git branch --show-current` (ej. `fase0-1` o `main`) antes de crear worktrees.
2. **Worktrees aislados:** crea cada worktree fuera de `C:\Claude\ODM` para mantener limpio el repo principal:
   ```powershell
   git worktree add -b feat/<id> C:\Claude\_worktrees\ODM\<id> <rama-base>
   ```
3. **Contratos de tarea:** escribe la especificación en `<worktree>\.tasks\<id>.md` (`.tasks/` está en `.gitignore`, no se debe commitear).
4. **Delegación:**
   - Usa el skill `delegate-antigravity` para tareas multi-archivo, frontend Cesium (`frontend/`), o refactors amplios.
   - Usa el skill `delegate-codex` para módulos puntuales de Python/FastAPI/geoespacial (`backend/`) y para hacer `codex exec review` sobre ramas generadas por Antigravity.
5. **Integración:** revisa `git -C <worktree> diff`, valida `backend` (`uv run pytest`, `uv run ruff check .`) y `frontend` (`npm run build`, `npm test`), haz merge en `<rama-base>` y limpia con `git worktree remove`.
