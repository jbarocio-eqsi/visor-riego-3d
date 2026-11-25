---
name: delegate-antigravity
description: Delega una tarea de programación o refactorización a Antigravity CLI (`agy -p`) dentro de un git worktree aislado y revisa el diff resultante.
---

# Delegar tarea a Antigravity (`agy`)

Usa este skill cuando Claude Code actúe como orquestador y quiera asignar una tarea de implementación, refactorización, frontend o pruebas a **Antigravity (`agy`)**.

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

## 2. Ejecución headless

Ejecuta `agy` desde el directorio del worktree:

```powershell
Set-Location "C:\Claude\_worktrees\ODM\<id>"
agy -p "Lee .tasks/<id>.md y AGENTS.md. Implementa exactamente lo pedido sin salirte del alcance. Ejecuta los comandos de verificación al terminar y resume archivos modificados y resultados." --mode auto --effort medium --output-format json
```

### Opciones útiles para balancear tokens y control
- `--mode accept-edits`: edita archivos automáticamente sin ejecutar comandos de shell (úsalo si tú prefieres correr los tests).
- `--mode auto`: permite editar archivos y ejecutar tests/linters.
- `--effort low | medium | high | xhigh | max`: usa `low` o `medium` para tareas mecánicas/acotadas; `high` solo para cambios arquitectónicos complejos.
- `--model <modelo>`: opcional para elegir modelo específico.
- Si necesitas comprobar flags exactos de tu versión instalada, ejecuta `agy --help`.

## 3. Verificación e integración

1. Revisa qué cambió:
   ```powershell
   git -C "C:\Claude\_worktrees\ODM\<id>" status -sb
   git -C "C:\Claude\_worktrees\ODM\<id>" diff
   ```
2. Verifica que pasen las pruebas y que no haya cambios fuera de alcance.
3. Integra los cambios a la rama base y limpia:
   ```powershell
   git worktree remove "C:\Claude\_worktrees\ODM\<id>"
   ```
