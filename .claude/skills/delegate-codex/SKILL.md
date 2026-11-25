---
name: delegate-codex
description: Delega una tarea de programación o una revisión de código a OpenAI Codex CLI (`codex exec` / `codex exec review`) dentro de un git worktree aislado.
---

# Delegar tarea o revisión a Codex (`codex exec`)

Usa este skill cuando Claude Code actúe como orquestador y quiera asignar una tarea enfocada de implementación o una segunda revisión de código a **Codex**.

## A. Modo implementación (`codex exec`)

1. Crea un worktree aislado:
   ```powershell
   git worktree add -b feat/<id> C:\Claude\_worktrees\ODM\<id> <rama-base>
   ```
2. Escribe `<worktree>\.tasks\<id>.md` con objetivo, archivos permitidos, fuera de alcance, criterios de aceptación y verificación.
3. Ejecuta Codex en modo no interactivo apuntando al worktree:
   ```powershell
   codex exec -C "C:\Claude\_worktrees\ODM\<id>" -s workspace-write --approve-for-me -o "C:\Claude\_worktrees\ODM\<id>\.tasks\<id>.codex-out.md" "Lee .tasks/<id>.md y AGENTS.md. Implementa exactamente lo pedido dentro del alcance permitido, ejecuta las verificaciones y reporta archivos modificados y resultados."
   ```
   - Añade `-m <modelo>` si quieres fijar un modelo específico.
   - Añade `--json` si necesitas eventos JSONL en lugar de texto plano.
   - Si algún flag varía en tu versión local, consulta `codex exec --help`.

4. Revisa `<worktree>\.tasks\<id>.codex-out.md` y el diff:
   ```powershell
   git -C "C:\Claude\_worktrees\ODM\<id>" status -sb
   git -C "C:\Claude\_worktrees\ODM\<id>" diff
   ```

## B. Modo revisión cruzada (`codex exec review`)

Úsalo para que Codex audite cambios hechos por Antigravity (o por ti) antes de hacer merge:

```powershell
Set-Location "C:\Claude\_worktrees\ODM\<id>"
codex exec review --base <rama-base> -o ".tasks\<id>.review.md" "Revisa bugs, regresiones, manejo de errores, seguridad y cobertura de pruebas. Reporta hallazgos concretos por archivo y línea."
```

También puedes usar `--uncommitted` en lugar de `--base <rama-base>` si los cambios aún no están en commit.

## C. Limpieza

Tras validar pruebas e integrar los cambios a tu rama base:
```powershell
git worktree remove "C:\Claude\_worktrees\ODM\<id>"
```
