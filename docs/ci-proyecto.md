# CI de Actas

El mapa de `scripts/ci/mapa.json` enumera las guías y pruebas unitarias para las que se conoce el conjunto afectado. Se mantiene un humo de acceso, catálogo y estados. Las rutas desconocidas, eliminaciones de pruebas, código del producto, dependencias y CI ejecutan la batería completa.

El push a main, la nocturna de las 03:23 UTC y el arranque manual ejecutan el arnés, PostgreSQL, grabador en Chromium, panel de demostración renderizado, auditoría del lockfile y mutación. Los trabajos del proyecto que usan contenedores de PostgreSQL y navegador conservan sus runners públicos. Renovate conserva las excepciones del arnés. El control final se llama **CI de Actas**.

Cosmic Ray recibe el mismo comando de tests, operadores, distribuidor y timeout del fichero `cosmic-ray.toml`. Se reparten los módulos en ocho partes disjuntas, con hasta cuatro partes públicas simultáneas. Cada una verifica que han terminado todos sus mutantes y comunica el número de trabajos y de mutantes muertos. El umbral de `harness.config.json` se aplica al total. El servicio de CI abre o actualiza una sola incidencia de integración y la cierra cuando main vuelve a pasar; se corrige o revierte ese mismo día.
