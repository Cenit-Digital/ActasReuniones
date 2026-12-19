# language: es
Característica: MCP de solo lectura de las actas para el agente Hermes
  Para que Hermes pueda responder «¿qué se decidió en la última reunión sobre X?» sin ver datos personales de más
  Como panel de actas
  Quiero publicar `/mcp` solo en la red interna, solo con lecturas y con los datos personales enmascarados

  Antecedentes:
    Dado el puerto del MCP (8081) con `ACTAS_MCP_TOKEN_SHA256` y `ACTAS_MCP_HOSTS` configurados

  Escenario: Un token por consumidor (#32)
    Dado `ACTAS_MCP_TOKEN_SHA256` (el consumidor «compartido») y `ACTAS_MCP_TOKEN_SHA256_PASARELA` («pasarela»)
    Cuando cada uno llama a una herramienta con su token
    Entonces los dos entran, `auditoria_mcp` guarda el nombre del consumidor que llamó y un token de nadie recibe 401

  Escenario: Una configuración de consumidores mal formada no arranca
    Dado un nombre de consumidor no válido (o `_COMPARTIDO`), un hash que no es un SHA-256 o dos consumidores con el mismo hash
    Cuando arranca el panel
    Entonces no arranca y el error nombra la variable o los consumidores, nunca el hash

  Escenario: Sin token o con otro no se entra
    Cuando se hace POST a /mcp sin Authorization, con otro Bearer o con otro esquema
    Entonces responde 401 con `WWW-Authenticate: Bearer`

  Escenario: Solo se admite POST
    Cuando se hace GET, PUT, DELETE, PATCH u OPTIONS a /mcp
    Entonces responde 405 con `Allow: POST`

  Escenario: El host debe ser el interno y Hermes no es un navegador
    Cuando se hace POST con un token bueno y un `Host` fuera de la lista, o con cualquier `Origin`
    Entonces responde 403

  Escenario: Sin configuración no hay servidor
    Dado que no hay ningún consumidor con su hash o falta la lista de hosts
    Cuando arranca el panel
    Entonces no se abre el puerto del MCP; y el del panel (8080) nunca sirve `/mcp`

  Escenario: Tres herramientas de solo lectura y cinco escrituras (#32)
    Cuando se pide `tools/list`
    Entonces salen `listar_reuniones`, `leer_acta` y `buscar_en_actas`, con `readOnlyHint: true`
    Y `programar_reunion`, `modificar_reunion`, `cancelar_reunion`, `grabar` y `parar_grabacion`, sin `readOnlyHint` ni `destructiveHint`
    Y no hay recursos ni prompts

  Escenario: Solo la centralita del Nodo escribe (#32, ADR 0005)
    Dado un consumidor que no es «pasarela»
    Cuando llama a cualquiera de las cinco escrituras
    Entonces responde «No autorizado», no se escribe nada y la llamada queda auditada como error

  Escenario: Programar y grabar como el panel, con el usuario hermes (#32, C080 y C081)
    Dada la sala «Despacho» y los socios activos Pablo y Roberto
    Cuando la pasarela programa la reunión o la graba ahora con la sala por su nombre y los socios por su clave o su nombre
    Entonces la reunión queda `programada` o `pedida` con `pedido_por = hermes` y una conformidad por socio de la versión vigente
    Y la salida lleva los nombres de los socios y de la sala, nunca su `push`, su correo, el `sala_id` ni la clave

  Escenario: Lo que el panel rechaza, el MCP también (#32)
    Dado un socio desconocido, dado de baja o un nombre de dos socios, una sala que no existe o una hora pasada
    Cuando la pasarela programa o graba
    Entonces sale el error de dominio del panel y no hay reunión ni conformidades nuevas

  Escenario: Un texto que puede ser dos personas no graba (#32, ADR 0005)
    Dado un texto que es la clave de un socio y el nombre de otro, o la clave de uno de baja y el nombre de un activo
    Cuando la pasarela graba con ese texto
    Entonces sale «solo se graba a los socios conocidos» y no se escribe nada
    Y la sala gana por su nombre exacto; sin él, solo vale si coincide una sin mayúsculas

  Escenario: Una escritura hecha no se repite porque falle la auditoría (#32, ADR 0005)
    Dado que la auditoría de Actas falla después de grabar
    Cuando la pasarela llama a `grabar`
    Entonces recibe el resultado con «Hecho, pero no se pudo auditar en Actas» y no un error que la haga reintentar

  Escenario: Cancelar, modificar y parar (#32)
    Cuando la pasarela cancela o modifica una reunión que ya no está programada, o para sin grabación activa
    Entonces sale «Solo se cancela una reunión programada.», «Solo se modifica una reunión programada.» o «No hay ninguna grabación activa.»
    Y cancelar nunca borra nada: la reunión queda `cancelada`

  Escenario: Nunca salen el push, el correo, la sala ni el trabajo
    Dado una reunión con socios, sala y trabajo de transcripción
    Cuando se lee por el MCP
    Entonces salen los nombres de los socios y ni su `push`, ni su correo, ni `sala_id`, ni `trabajo_id`; un socio desconocido sale como «Socio»

  Escenario: Una reunión en la papelera no se lee ni se busca
    Dado una reunión en la papelera
    Cuando se llama a `leer_acta` o a `buscar_en_actas`
    Entonces no sale nada de ella

  Escenario: El correo no sale y del teléfono solo salen 3 dígitos
    Dado un segmento con «escribe a ana@mail.com o llama al +34 612 345 678»
    Cuando se lee por el MCP
    Entonces sale «escribe a [correo] o llama al ···678»; y los años, las fechas con hora y los números cortos no se tocan

  Escenario: El enmascarado alcanza a los fragmentos de la búsqueda
    Dado un fragmento de `ts_headline` con centinelas y caracteres cambiados
    Cuando se busca por el MCP
    Entonces sale texto plano enmascarado, sin centinelas y sin cifras sueltas de un número cortado

  Escenario: Buscar no sirve para adivinar lo enmascarado
    Cuando se busca «612», «ana@mail.com» o «ana arroba mail»
    Entonces responde un error; y «presupuesto», «acta 2026» o «sala 4» se buscan con normalidad

  Escenario: Las actas largas se paginan
    Dado una reunión con más de 200 segmentos o de 20 000 caracteres
    Cuando se llama a `leer_acta`
    Entonces sale una página con `siguiente`, y con `desde` = `siguiente` la siguiente, hasta `siguiente` nulo

  Escenario: Cada llamada se audita sin contenido
    Cuando se llama a cualquier herramienta
    Entonces `auditoria_mcp` recibe una fila con herramienta, consumidor, resultado y duración, y ningún argumento, id ni contenido

  Escenario: El panel solo puede insertar en la auditoría
    Dado el rol `actas_panel`
    Cuando intenta leer, modificar o borrar `auditoria_mcp`
    Entonces la base lo deniega; y rechaza filas mal formadas, también un consumidor que no es `^[a-z][a-z0-9_]{0,31}$`

  Escenario: Si no se puede auditar, no sale nada
    Dado que la auditoría falla
    Cuando se llama a una herramienta
    Entonces responde un error y ningún dato

  Escenario: Un fallo interno no cuenta nada
    Dado una consulta que lanza un error con texto de una reunión en su mensaje
    Cuando se llama a la herramienta
    Entonces el agente recibe «Error interno» y ni el log ni la respuesta llevan el mensaje

  Escenario: El token se emite con la CLI y no se imprime
    Cuando se ejecuta `python -m actas.mcp_token emitir --fichero RUTA`
    Entonces el token queda en RUTA con permisos 0600, la salida es solo su SHA-256 y no se sobrescribe un fichero existente
