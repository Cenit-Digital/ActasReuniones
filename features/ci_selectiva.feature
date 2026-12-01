# language: es
Característica: CI del servicio Actas
  Escenario: Cambio de documentación o prueba de unidad cubierta
    Dado un PR en una guía o prueba unitaria del mapa
    Cuando se seleccionan los controles
    Entonces se ejecutan lint, secretos, el humo de privacidad y las pruebas afectadas

  Escenario: Integración, cambio sensible o ruta desconocida
    Dado un cambio sin cobertura, de CI o del producto, una integración o una ejecución nocturna
    Cuando se verifican las fuentes
    Entonces pasan el arnés completo, PostgreSQL, Chromium, diseño, auditoría y Cosmic Ray
    Y la puntuación de mutación se calcula sobre la suma de todos los módulos declarados

  Escenario: Falla y se recupera main
    Dada la finalización de un push o una nocturna en main
    Cuando cambia el resultado del arnés, del diseño estático o de la imagen
    Entonces se actualiza la incidencia de ese workflow sin duplicarla

  Escenario: Conservar cada ejecución de harness en main
    Cuando se lanzan tres integraciones o dos nocturnas del mismo commit
    Entonces cada una dispone de su grupo de ejecución
    Y los commits de un mismo PR comparten su grupo

  Escenario: Se retira un secreto antes del último commit
    Dado un PR ordinario que introdujo y retiró un secreto
    Cuando se revisan el árbol final y el intervalo de commits del PR
    Entonces la puerta de secretos falla aunque el árbol esté limpio

  Escenario: El historial de secretos debe poder leerse por completo
    Dado el checkout montado en el contenedor de CI
    Cuando Git rechaza el repositorio o no puede leer un objeto del historial seleccionado
    Entonces la puerta de secretos falla aunque el árbol esté limpio
