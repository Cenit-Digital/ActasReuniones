# ADR 0005 — Escrituras del MCP para Hermes: programar, modificar, cancelar, grabar y parar (C080 y C081)

- **Estado:** Aceptado. Diseño de #32 (H3), aprobado por Pablo el 28-11-2026. Escenarios en `features/mcp.feature` (#32). Amplía el ADR 0004 y su adenda 1.
- **Alcance:** cinco herramientas nuevas en `POST /mcp` (puerto 8081). Solo las ejecuta el consumidor «pasarela», la centralita del Nodo:
  - `programar_reunion` (⚠), `modificar_reunion` (⚠) y `grabar` (⚠);
  - `cancelar_reunion` (E) y `parar_grabacion` (E).

## Contexto

- C080 (convocar) y C081 (grabar) del plan maestro. Programar y grabar ya existen en el panel (V3 de KubernetesInfrastructure #298, migración 0006):
  - `Repositorio.pedir` y la función `programar` crean la reunión y **una conformidad por socio** en la misma transacción;
  - el trigger `comprobar_conformidades` impide grabar sin la de cada socio.
- En el panel, quien entra por BasicAuth marca a cada socio en el formulario: una persona da las conformidades de todos.
- El diseño ofrecía tres opciones para C081: A (una aprobación por socio, código nuevo en C6), B (un botón, como el panel) y C (solo desde el panel).

## Decisión

1. **Decisión de Pablo (28-11-2026, C081):** «Herramienta INTERNA y consentimiento de los socios dado. Programar y grabar: ⚠ con el botón de un socio».
   - Es la opción B: el socio que aprueba la solicitud de C6 en el Nodo declara la conformidad de los socios que se graban, como quien marca las casillas del panel.
   - Sustituye la recomendación A del diseño.
2. **No cambia nada de la base:**
   - el trigger `comprobar_conformidades` y `conformidad.validar` no se tocan;
   - no hay SQL nuevo: las herramientas usan `Repositorio.pedir`, `programar`, `modificar_programada`, `cancelar` y `pedir_parada`, las mismas funciones que el panel.
3. **Las mismas validaciones que el panel**, en `escritura_mcp.py`:
   - `formulario.validar_grabar`, con los socios activos y la versión vigente del texto informativo (`formulario.version_vigente`, la misma que muestra «Grabar»);
   - `planificador.validar_programacion` (hora de Madrid, a un año vista como mucho, tope de 60, 120 o 180 min, espera de 15, 30 o 60 min y repetición), y `planificador.titulo` y `tope`.
4. **Usuario `hermes`** en `pedido_por` y en los eventos de la base (cabe en el CHECK `^[A-Za-z0-9._@-]{1,64}$`). Quién aprobó queda en la solicitud de C6 del Nodo, y la llamada en `nodo.auditoria_mcp` y en la `auditoria_mcp` de Actas (consumidor `pasarela`).
5. **Nombres, nunca identificadores internos:**
   - la sala, por su nombre: la base solo lo hace único tal cual (con mayúsculas), así que gana el nombre exacto y, si no lo hay, vale la coincidencia sin mayúsculas ni espacios solo si es una;
   - cada socio, por su clave corta (`push`, la que enseña la tarjeta de C6) o por su nombre, buscado entre **todos** los socios (también los de baja): el texto tiene que señalar a una sola persona y estar activa, para que la clave de uno no pueda ser el nombre de otro;
   - uno desconocido, dado de baja o ambiguo es un error de dominio y no escribe nada.
   - La salida sigue la lista blanca del ADR 0004: los nombres de los socios (enmascarados como en `lectura_mcp`) y el de la sala, nunca `push`, correo, `sala_id` ni la clave de la sala.
6. **Solo la centralita escribe** (adenda 1 del ADR 0004):
   - una escritura de otro consumidor (Hermes directo, `compartido`) no se ejecuta, responde «No autorizado» y queda auditada como error;
   - las capas las aplica el Nodo (`catalogo.json`): las ⚠, con la solicitud de C6 y el botón de un socio; las E, con el botón nativo de Hermes.
7. **Capas:**
   - `programar_reunion` y `modificar_reunion` son ⚠ y no E, porque escriben las conformidades y la reunión empieza sola a su hora: con E, programar a un minuto vista sería una puerta trasera de `grabar`;
   - `cancelar_reunion` no borra nada y `parar_grabacion` deja de captar voz: las dos son E;
   - ninguna lleva `readOnlyHint` ni `destructiveHint`.
8. **Errores:**
   - los de dominio (`ConformidadNoValida` y `FormularioNoValido`, con mensajes fijos del código) salen tal cual;
   - un CHECK de la base, con un mensaje fijo, como en el panel;
   - cualquier otro, «Error interno», sin el mensaje de PostgreSQL;
   - si la escritura ya está confirmada y falla la auditoría de Actas, la herramienta devuelve su resultado con `"aviso": "Hecho, pero no se pudo auditar en Actas"` y no un error: un error haría reintentar y repetir la escritura (otra reunión, otra grabación). La llamada sigue en `nodo.auditoria_mcp`. En lecturas y en errores, sin auditoría no sale nada («No se pudo auditar la llamada»);
   - los argumentos que el esquema de la herramienta rechaza (un tope o una espera fuera de la lista) los para el SDK antes de `_ejecutar`: no escriben nada ni llegan a la `auditoria_mcp` de Actas; quedan en la del Nodo.
   - La versión del texto informativo es la vigente al ejecutar, la misma que el panel guardaría en ese momento; un cambio de texto entre la solicitud y el botón no se detecta aquí.
9. **Fuera de este ADR:**
   - el evento de Calendar y las invitaciones (C080) van por `nodo-google` (`crear_evento` E e `invitar` ⚠, ya en producción);
   - las tareas del acta (C082) van por la factoría (`crear_requisito` E), y las que no son de software solo vuelven en la lista del resumen (decisión de Pablo);
   - borrar o mandar a la papelera un acta no es parte de este ADR.

## Consecuencias

- Un socio aprueba por los demás desde el móvil, como hoy en el panel. La tarjeta de C6 enseña los socios, la sala y la hora (`CAMPOS_RESUMEN_ACTAS` en el Nodo).
- Una reunión programada por Hermes se ve y se cancela en el panel como cualquier otra (`pedido_por = hermes`).
- Las cinco herramientas y `escritura_mcp.py` entran en la mutación (`cosmic-ray.toml`).
