# Orquestación en ODM (Visor de riego)

Lee `AGENTS.md` para las reglas técnicas, stack y comandos de verificación del proyecto. En este repositorio **Claude Code actúa como Orquestador**, delegando implementación a **Codex (`codex`)**. **Antigravity (`agy`) está deshabilitado** (poca cuota de tokens): no lo uses.

## Regla de delegación vigente (cambio del usuario, 2026-11-25)

1. **Toda la programación se delega a Codex** (`delegate-codex`): backend, frontend, pruebas y refactors. El orquestador no programa; planifica, escribe contratos, revisa diffs y corre verificaciones.
2. **Si Codex se queda sin tokens o capacidad de uso** (error «usage limit»): delega la continuación a un **subagente Claude Sonnet** (herramienta Agent, `model: sonnet`), con contratos cortos y sobre los worktrees ya creados. Revisa su diff igual que el de cualquier worker.
3. **Cuando Codex vuelva a estar disponible** (el error indica la hora de reinicio), **vuelve a delegarle** el trabajo nuevo y las revisiones (`codex exec review`).
4. Nunca uses `agy`, ni siquiera con otro modelo, salvo que el usuario lo reactive.

## Modelos y ahorro de tokens (ventana de 5h + Remote Control)

1. **Orquestador (`claude`):** usa **`sonnet`** (no `opus`) para preservar la ventana de 5 horas.
   - Si usas **Remote Control (`--remote-control` / `/rc`)**, **no** uses `ANTHROPIC_BASE_URL` apuntando al proxy HTTP de Headroom en esta sesión principal (Claude Code bloquea Remote Control con URLs no oficiales). Usa `headroom mcp` si quieres compresión aquí.
2. **Antigravity (`agy -p`): DESHABILITADO.** Ver «Regla de delegación vigente». Fallback cuando Codex no tenga cuota: subagente Sonnet.
3. **Programador Codex (`codex exec`):** usa un modelo ligero/mini (ej. `gpt-5.1-codex-mini` con `-c model_reasoning_effort="medium"` o `"low"`) y, si `headroom` está disponible, lánzalo detrás de Headroom (`headroom wrap codex ...` o proxy local).
4. **Cero edición directa en el orquestador:** Claude Code planifica, escribe `.tasks/<id>.md`, lanza workers, revisa `git diff` y corre verificaciones. Evita spammear subagentes internos de Claude sobre archivos grandes; si lanzas un `claude -p` puntual en background, usa `--model haiku` (ahí sí puedes pasar `ANTHROPIC_BASE_URL=http://127.0.0.1:8787`).

## Flujo de trabajo en ODM

1. **Rama base actual:** verifica con `git branch --show-current` antes de crear worktrees.
2. **Worktrees aislados:** crea cada worktree fuera de `C:\Claude\ODM`:
   ```powershell
   git worktree add -b feat/<id> C:\Claude\_worktrees\ODM\<id> <rama-base>
   ```
3. **Contratos de tarea:** escribe la especificación corta en `<worktree>\.tasks\<id>.md` (`.tasks/` está en `.gitignore`).
4. **Delegación:**
   - Usa `delegate-codex` para todo: backend (`backend/`), frontend Cesium (`frontend/`), refactors y `codex exec review` sobre las ramas. `delegate-antigravity` está deshabilitado.
   - Sin cuota de Codex: subagente Sonnet (ver regla vigente arriba).
   - El sandbox de Codex no tiene red ni ejecuta `npm`/`uv` sin conexión: el orquestador instala dependencias (`uv sync`, `npm ci`) en el worktree antes de lanzar y verifica tests/lint después.
   - `codex exec -m gpt-5.1-codex-mini` no funciona con la cuenta de ChatGPT: omite `-m` y usa el modelo por defecto con `-c model_reasoning_effort="medium"`. `codex exec review --uncommitted` no admite prompt personalizado.
5. **Integración y permisos remotos:** revisa `git diff`, valida `backend` (`uv run pytest`, `uv run ruff check .`) y `frontend` (`npm run build`, `npm test`), pide confirmación al usuario para `git commit` / `git merge` si aplica, y limpia con `git worktree remove`.
