---
name: Tarea
about: "Una tarea del arnés SSD: objetivo, nivel, criterios, plan y resultados"
---

## Objetivo
<!-- Qué se quiere conseguir y para quién. -->

## Nivel
<!-- trivial, pequeño, estándar o crítico, y el motivo. La persona lo corrige al aprobar el plan. -->

## Criterios de aceptación
<!-- Un criterio = un test. Cada Then afirma algo medible. -->
- Given … When … Then …

## Fuera de alcance
<!-- Lo que esta tarea NO hace, aunque parezca relacionado. Lo que ningún criterio pide no se construye. -->
- …

## Plan
<!-- Cada casilla se marca con la evidencia observada (comando y salida, test, captura), no con «debería funcionar». -->
- [ ] Plan aprobado por la persona antes de implementar
- [ ] …

## Cola de decisiones
<!-- Decisiones de producto, negocio o arquitectura que el plan no cubre: el agente no las toma. Cada una con sus
     opciones y una recomendación; se presentan al cerrar. «Ninguna» si no hay. -->

## Delegación
<!-- Salvo en trivial. Qué nivel de capacidad es cada uno en tu herramienta: docs/modelos.md -->
| Ejecutor | Nivel | Esfuerzo | Motivo | Escalar si… | Verificación automática |
| --- | --- | --- | --- | --- | --- |

## Tareas relacionadas
<!-- Se listan al planificar las tareas anteriores que esta puede dejar obsoletas:
     `node .harness/impacto-tareas.mjs --files <rutas del plan>` da los candidatos. «Ninguna» si no hay. -->

## Resultados de la ejecución
<!-- Se rellena al cerrar: nivel real, qué se hizo, enlace al PR, desviaciones, y las tareas marcadas
     `revisit` (con el issue de enmienda, si se abrió). Marcar y comentar requiere el OK de la persona. -->
