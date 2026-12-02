# CI por alcance del PR

En los PR, el proyecto mantiene lint, secretos, validación de manifiestos y el humo fijo. Puede seleccionar los tests de las
familias afectadas si su mapa declara expresamente todas las rutas cambiadas. `main`, la ejecución nocturna y cualquier duda
exigen la batería completa, incluida la mutación y los escaneos que el stack declare.

## Selector

La CI activa lee `.harness/ci-map.json`, que pertenece al proyecto. Adapta sus familias y las pruebas de humo. El ejemplo `.harness/examples/ci-map.json` muestra un mapa para otro stack.
Cada `paths` contiene rutas exactas o prefijos de directorio terminados en `/`. Cada `tests` contiene patrones que interpreta el
runner del stack. `smoke` contiene las pruebas que se ejecutan siempre en un PR seleccionado. Una ruta puede afectar varias
familias. El resultado conserva el orden del mapa y elimina patrones repetidos.

```sh
node .harness/ci-scope.mjs --event pull_request --base SHA_BASE --head SHA_HEAD --config scripts/ci-map.json
```

El único stdout es JSON con `mode` (`full` o `affected`), `reason`, `tests` y `families`. Los SHA son commits completos. El checkout
necesita ambas revisiones y su ancestro común, por ejemplo con `fetch-depth: 0`. Se comparan los tres puntos de Git, sin detectar
renombrados, de modo que se evalúan tanto la ruta retirada como la nueva.

El selector devuelve `full` si el mapa falta o es inválido, si no puede leer el diff, si este está vacío o si encuentra una ruta
sin familia. También protege siempre `.github/`, `.harness/`, `bin/`, los archivos de configuración/esquema/manifiesto del arnés,
`init.sh`, `init.ps1`, `scripts/verify.sh`, el propio mapa y las rutas de `sensitive`. Antes de añadir una familia, contrasta las
dependencias entre sus módulos y pruebas. Los archivos de dependencias, migraciones, contratos compartidos y generadores deben
figurar en `sensitive` si un cambio puede afectar al conjunto.

El esquema es `.harness/ci-map.schema.json`. El selector valida el mapa en ejecución y falla hacia la batería completa. El
workflow debe tratar también cualquier fallo del selector o JSON inesperado como `full`, o fallar el check.

## Ejemplo de integración

`.harness/examples/ci-selective.yml` muestra un proyecto Node con `node --test`, un job de selección, un check final fijo y un
reportero aislado. Adapta los comandos al stack, la imagen y los runners a los del repositorio. La selección controla tests y
mutación. Los checks rápidos obligatorios de cada proyecto siguen ejecutándose en ambos modos. El mapa puede declarar `affectedRunner`, un vector de ejecutable y argumentos fijos, por ejemplo `["python3", "-m", "pytest", "--"]` o `["node", "--test"]`. El adaptador añade los patrones seleccionados como argumentos separados mediante `execFile`, sin shell ni interpolación. Las pruebas pueden vivir en cualquier directorio del producto; los patrones no pueden comenzar por `-`. El ejecutor debe soportar tanto el humo como las familias del mapa. Si falta o no es válido, se usa la batería completa. Un fallo al ejecutar las pruebas falla el check. En ambos modos ejecuta la instalación y el lint declarados. En modo completo el arnés comprueba el entorno (`init --environment-only`) y ejecuta explícitamente lint, tests, build y cada objetivo de mutación configurado, incluso si el producto usa otro layout. `init` sin la opción conserva su comportamiento habitual. El check independiente de Motor sigue presente: ejecuta su suite en modo completo o si la selección incluye sus pruebas; en un PR de producto ajeno al motor termina correctamente sin repetirlas. También comprueba vulnerabilidades y configuración con Trivy y somete el selector a mutación real.

La ejecución nocturna del ejemplo es a las 03:17 UTC. GitHub puede retrasarla. Usa el mismo grupo de concurrencia de `main` para
el push y el nocturno, y conserva un check final con `always()` que rechace fallo, cancelación o salto de cualquier job requerido.

## Incidencias de main

El job aislado necesita `contents: read`, `actions: read` e `issues: write`. El resto conserva permisos de lectura. Ejecuta el
reportero solo para `push` o `schedule` de `main`, con código obtenido del commit de esa ejecución. Usa un grupo de concurrencia
fijo por workflow para serializar sus escrituras. El ejemplo utiliza estos permisos dentro del mismo workflow y evita
`pull_request_target` y la ejecución privilegiada de código o artefactos de PR.

```sh
node .harness/ci-report.mjs --event push --branch main --workflow 'Harness CI' --status failure --run-url URL_DEL_RUN --attempt NUMERO_DE_INTENTO
```

`GITHUB_TOKEN` y `GITHUB_REPOSITORY` se pasan por entorno. En Actions el intento se obtiene del evento de origen: `workflow_run.run_attempt` del payload en un workflow separado y `GITHUB_RUN_ATTEMPT` al informar desde la propia ejecución. Fuera de Actions se indica con `--attempt`. El reportero consulta la API de Actions para verificar workflow,
evento, rama y repositorio de origen. Usa `run_number` y `run_attempt` y los resultados posteriores completados para ignorar resultados antiguos. Una ejecución posterior pendiente o cancelada conserva el aviso del fallo anterior. Busca todas las páginas
de issues con la etiqueta `harness-ci`, mediante un marcador estable por workflow. Un fallo crea o reabre la misma issue y
actualiza su cuerpo. Una ejecución correcta la cierra. Los reintentos idénticos conservan la issue sin volver a escribirla.

Los repositorios nuevos reciben `.github/workflows/incidencias-ci.yml`. Observa el diseño estático de main. Al añadir otra puerta independiente, añade su nombre exacto a `workflow_run.workflows` y comprueba su fallo y su recuperación. El manifiesto clasifica este observador como propio del proyecto para conservar sus suscripciones al actualizar el arnés. Harness CI ya notifica sus propios resultados.

La incidencia enlaza el run para que el responsable pueda aplicar el arreglo o la reversión. El reportero conserva el fallo del
check si GitHub rechaza sus operaciones. No hace cambios en el código del proyecto.

## La CI propia de cada proyecto

Este documento es de la plantilla y `harness-upgrade` lo sustituye en cada actualización. Lo que sea solo de tu proyecto (sus
familias, sus tiempos, sus integraciones) va en `docs/ci-proyecto.md`, que es del proyecto y nadie pisa.
