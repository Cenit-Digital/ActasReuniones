# Tooling — agentes y verificación

> Refuerzan el arnés, no lo reemplazan. Los agentes de nivel ejecutan y revisan lo que delega el plan; los especialistas son **opcionales y de solo lectura**: los convoca el planificador cuando aportan valor y no sustituyen a la revisión del cambio.

## Agentes de nivel (`.claude/agents/`)

La política de niveles está en `AGENTS.md`; el modelo de cada uno, en `docs/modelos.md`.

| Agente              | Nivel     | Para qué                                                   |
| ------------------- | --------- | ---------------------------------------------------------- |
| `worker_fast`       | fast      | Tareas mecánicas y de exploración con salida comprobable   |
| `worker_balanced`   | balanced  | Implementa lo que el plan delega, con un test por criterio |
| `reviewer_frontier` | frontier  | Revisión independiente, solo lectura                       |
| `verificador_hallazgos` | frontier | Confirma o descarta cada hallazgo con evidencia, solo lectura |

Sirven para todo el repositorio, `src/` y sus tests incluidos.

**Revisión en dos pasos (nivel crítico y riesgo 2).** `reviewer_frontier` (o varios revisores en paralelo, mejor de familias de modelo distintas: el de Claude Code y el de Codex) propone hallazgos; `verificador_hallazgos` parte de que cada uno es falso y solo confirma lo que reproduce con evidencia. Como mucho tres rondas por cambio; un hallazgo descartado no vuelve sin evidencia nueva. Así la revisión no se convierte en una lista infinita de opiniones.

Los cuatro existen también, con el mismo cuerpo, para las demás herramientas: `.github/agents/*.agent.md` (Copilot, con una lista de modelos de respaldo), `.codex/agents/*.toml` (Codex) y `.opencode/agents/*.md` (OpenCode, con la línea `model:` comentada hasta que elijas proveedor). Cada uno lleva el modelo de su herramienta según `docs/modelos.md`, que dice qué se leyó en la documentación y qué no se ha ejecutado. Los especialistas solo existen en `.claude/agents/`.

## Especialistas (opt-in, solo lectura)

| Agente              | Cuándo usarlo                                                        | Qué devuelve                      |
| ------------------- | -------------------------------------------------------------------- | --------------------------------- |
| `security_reviewer` | Cambios que tocan entrada de usuario, auth, IO, red o terceros       | Veredicto por severidad           |
| `a11y_seo_auditor`  | Features con UI web (accesibilidad y SEO)                            | Veredicto por impacto             |
| `mentor`            | Cuando la persona quiere una explicación didáctica de un cambio      | Responde en el chat, no bloquea   |

Revisan y reportan; no editan `src/`. Son `optional` en `harness.manifest.json`: si tu proyecto no los necesita (p. ej. `a11y_seo_auditor` sin UI web), bórralos y `harness-upgrade` no los repone; los que conserves se actualizan con el resto. Para recuperar uno que borraste (o adoptar uno nuevo de la plantilla), cópialo de su tag: `git show vX.Y.Z:.claude/agents/mentor.md`.

## Verificación: sin hooks de tests

`.claude/settings.json` no trae hooks que corran los tests (el único hook es la guarda de shell, más abajo) ni `init` tras cada edición o cada turno. Un hook es síncrono (Claude espera a que acabe) y, si sale con 1 en rojo como `harness test`, no condiciona nada: solo sale un aviso con la primera línea de stderr. Con una suite de minutos son minutos de espera por edición sin que nada se haga cumplir. La verificación vive en tres sitios:

- **Cierre de tarea:** `bin/harness init` y `bin/harness test` en verde (`AGENTS.md` §5); en nivel crítico, además, la mutación que fija el plan.
- **Revisión local del diff** antes de cualquier `git push`, a cargo de la persona (`AGENTS.md`, «Política de trabajo»).
- **CI:** el workflow `harness-ci.yml` ejecuta `init` y los tests en cada PR, y «Diseño (Impeccable)» (`impeccable.yml`) pasa el detector de diseño por la web del proyecto (`docs/impeccable.md`); conviene que la protección de `main` exija esos checks.

Si un proyecto quiere un hook, que sea barato (p. ej. el lint del fichero tocado) y, si tarda, `async: true`; nunca la suite completa en cada edición.

## Guarda de shell (hooks de Claude Code y Codex)

Desde la v0.8.4 hay **un** hook, barato y sin red: `.harness/guarda.mjs`, en `PreToolUse` sobre `Bash`
(`.claude/settings.json` y `.codex/hooks.json`, con 10 s de tope). No corre tests ni compila. Separa la orden donde
la shell ejecutaría una cosa tras otra (nunca dentro de comillas) y mira las palabras de cada orden ejecutada, no el
texto: un mensaje de commit o un `grep` que mencionen `reset --hard` no cuentan. Desenvuelve `bash -c`, `eval`, `$(…)`,
las comillas invertidas, `( … )`, `{ …; }`, `if`/`for`, los envoltorios (`sudo -u x`, `env`, `nice`, `ionice`,
`timeout`, `stdbuf`, `nohup`, `xargs`), las líneas partidas con `\` y el heredoc que se le da a una shell
(`bash <<EOF`); el de `cat > f <<EOF` es texto, salvo sus `$(…)` si el delimitador va sin comillas. Sigue los `cd`
(sin sacarlos de su `( … )`) y `git -C` para saber en qué repo corre cada orden (`.harness/shell-unwrap.mjs`, copiado de
rsc-harness, más `ordenes()` de la guarda). No es un intérprete de shell: funciones, alias y variables no se resuelven,
y un `cd "$X"` deja el directorio como desconocido. Después decide:

| Caso | Claude Code | Codex |
| --- | --- | --- |
| `git commit -m` o `gh pr create\|edit --title` sin gitmoji | deniega y propone el mensaje con el gitmoji de su tipo (`fix` → 🐛, `docs` → 📝; si no, ✨) | igual |
| Destruye trabajo o historia: `reset --hard`, `clean -f` (no con `-n`), `checkout -- .`, `restore .` (no `--staged` solo), `--no-verify` o `commit -n`, `branch -D`, `dd of=/dev/…`, `mkfs`, `rm -rf` de `/`, `~`, `$HOME`, el proyecto o su `.git` (también `/*`, `~/*` o tras un `cd`) | pide confirmación (`ask`) | deniega con la explicación |
| Push forzado o borrado (`--delete`, `:rama`) de la rama por defecto, `main`, `master` o una etiqueta (sin refspec, también la rama remota que diga `push.default`, y con `matching`, todas las protegidas); `--mirror`; forzado con `--all`/`--tags` o con HEAD separado. Con `--dry-run` no cuenta | pide confirmación | deniega |
| Commit (también tras un `git add` en la misma orden, con sus opciones: `-f` añade ignorados; `-p`, `-i` y `-e` cuentan todas sus rutas y la guarda no toca el índice) o push que publica (lo de sus refspecs, o HEAD) un fichero con nombre de credencial | pide confirmación | deniega |

Lo demás pasa: push forzado a una rama de PR tras un rebase, `rm -rf node_modules`, SQL, `curl | bash` o una orden que
solo se menciona (`echo "git reset --hard"`). Si la entrada es ilegible, el script falla, la orden no corre en un repo o
git no responde, **falla abierto**: la sesión sigue y la CI comprueba lo mismo después (`docs/riesgo.md`). Un
`git add` de una credencial sin commit no pregunta: todavía no entrega nada, y el commit o el push sí preguntan. El hook
de Codex corre la guarda del repo de la sesión (`git rev-parse --show-toplevel`): un repo anidado con su propia guarda
es otro proyecto, con su propia confianza en Codex.

Avisos verificados en la documentación oficial (2026-12-06):

- **Codex no admite `ask`** en `PreToolUse`: si un hook lo devuelve, el hook falla y la orden se ejecuta. Por eso la
  guarda convierte `ask` en `deny` para Codex.
- **Codex solo carga los hooks del proyecto con dos confianzas**: la del proyecto (`projects.<ruta>.trust_level =
  "trusted"`, que Codex pregunta la primera vez que abres el repo) y la de cada hook, que se aprueba con `/hooks` y se
  guarda contra su hash (si el hook cambia, hay que aprobarlo otra vez). Sin las dos, la guarda no corre en Codex y solo
  rige la CI. Probado en vivo con Codex 0.174 (6-12-2026): el `PreToolUse` llega como `tool_name: "Bash"` con
  `tool_input.command`, también por `exec_command`, y la guarda bloquea `git reset --hard` dejando el árbol intacto.
- **Claude Code con `-p`** no tiene a quién preguntar: un `ask` no se puede contestar y la orden no se ejecuta. El bloque
  de `AGENTS.md` pide no buscar otro camino y anotarlo en la «Cola de decisiones».
- Copilot y OpenCode no ejecutan estos hooks: para ellos rige solo la comprobación de la CI.

Para probar la guarda sin un asistente:

```bash
echo '{"tool_name":"Bash","tool_input":{"command":"git reset --hard"}}' | node .harness/guarda.mjs claude
node .harness/guarda.mjs ci --base origin/main --head HEAD
```

## Permisos y modelo

`.claude/settings.json` incluye una allowlist mínima (`bin/harness …`, `node .harness/harness.mjs …`) para que los comandos del arnés no pidan confirmación en cada invocación; amplíala con los de tu stack. También fija `model: opusplan` (ver `docs/modelos.md`).
