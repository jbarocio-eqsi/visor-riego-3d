---
name: delegate-antigravity
description: Delega una tarea de programación o refactorización a Antigravity CLI (`agy -p`) con modelo Flash ligero dentro de un git worktree aislado y revisa el diff resultante.
---

# Delegar tarea a Antigravity (`agy`)

> **DESHABILITADO (2026-11-25):** el usuario retiró Antigravity por falta de cuota de tokens. No uses este skill. Delega en Codex (`delegate-codex`); si Codex no tiene cuota, usa un subagente Sonnet. Ver «Regla de delegación vigente» en `CLAUDE.md`.

Usa este skill cuando Claude Code actúe como orquestador y quiera asignar una tarea de implementación, refactorización, frontend o pruebas a **Antigravity (`agy`)** sin consumir cuota de Anthropic.

## 1. Preparación (aislamiento y contrato)

1. Crea un worktree aislado fuera del repo principal:
   ```powershell
   git worktree add -b feat/<id> C:\Claude\_worktrees\ODM\<id> <rama-base>
   ```
2. Crea `<worktree>\.tasks\<id>.md` con formato breve:
   - **Objetivo:** qué debe quedar funcionando.
   - **Archivos permitidos:** lista de rutas/directorios que puede tocar.
   - **Fuera de alcance:** qué NO debe modificar.
   - **Criterios de aceptación:** comportamiento esperado.
   - **Verificación:** comandos exactos de test/lint/build a ejecutar.

## 2. Ejecución headless con modelo ligero

Antes de la primera ejecución de la sesión, puedes consultar `agy models` para confirmar el identificador exacto del tier **Flash** disponible (ej. `gemini-3.8-flash`).

Ejecuta `agy` desde el directorio del worktree:

```powershell
Set-Location "C:\Claude\_worktrees\ODM\<id>"
agy -p "Lee .tasks/<id>.md y AGENTS.md. Implementa exactamente lo pedido sin salirte del alcance. Ejecuta los comandos de verificación al terminar y resume archivos modificados y resultados." --model gemini-3.8-flash --effort medium --mode auto --output-format json
```

### Guía de costo / esfuerzo
- Tareas mecánicas o acotadas: `--effort low`
- Features estándar o múltiples archivos: `--effort medium`
- Refactors complejos o bugs difíciles: `--effort high` (o el modelo Pro disponible en `agy models`)
- Si el CLI indica que `--model gemini-3.8-flash` no coincide con tu cuenta, ejecuta `agy models` y usa el modelo Flash listado.

## 3. Verificación e integración

1. Entra al worktree y revisa qué cambió:
   ```powershell
   Set-Location "C:\Claude\_worktrees\ODM\<id>"
   git status -sb
   git diff
   ```
2. Verifica que pasen las pruebas y que no haya cambios fuera de alcance.
3. Tras aprobar e integrar los cambios a la rama base, vuelve a `C:\Claude\ODM` y limpia:
   ```powershell
   Set-Location "C:\Claude\ODM"
   git worktree remove "C:\Claude\_worktrees\ODM\<id>"
   ```
