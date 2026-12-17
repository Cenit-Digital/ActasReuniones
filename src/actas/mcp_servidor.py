"""`/mcp`: servidor MCP de solo lectura de las actas para el agente Hermes (ADR 0004).

Streamable HTTP sin estado y con respuesta JSON, en su propio puerto (8081, `ACTAS_MCP_PUERTO`): el del panel (8080) es el
de Traefik y exige su secreto y su usuario; este solo lo alcanzan, por NetworkPolicy, los pods de Hermes. Tres herramientas,
todas con `readOnlyHint`, sobre las mismas consultas del panel (`actas.lectura_mcp`). Sin escrituras, sin audio y sin sala ni
claves. Cada llamada se audita con el consumidor que la hace (#32, adenda 1 del ADR 0004), que deja la guarda en la petición.

El logger del SDK sube a WARNING: registra cada petición y las búsquedas son texto de la persona.
"""

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

import anyio
import psycopg
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.streamable_http_manager import StreamableHTTPASGIApp
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field
from starlette.applications import Starlette
from starlette.routing import Route

from actas import escritura_mcp as escritura
from actas import lectura_mcp as lectura
from actas.base import Repositorio
from actas.conformidad import ConformidadNoValida
from actas.mcp_guarda import Consumidores, GuardaMcp

log = logging.getLogger("actas.mcp")

MAX_CUERPO = 64 * 1024
SOLO_LECTURA = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
# Escrituras (#32, ADR 0005): ninguna borra nada (cancelar deja la reunión `cancelada`), pero ninguna es de solo lectura, así
# que Hermes pide siempre el botón. Las capas (E o ⚠ con la solicitud de C6) las pone la centralita del Nodo.
ESCRITURA = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
# Solo la centralita del Nodo escribe: pide el botón de un socio y, en las ⚠, la solicitud de C6. Hermes directo y cualquier
# otro consumidor solo leen (adenda 1 del ADR 0004).
CONSUMIDOR_ESCRITURA = "pasarela"
NO_AUTORIZADO = "No autorizado: las escrituras solo pasan por la centralita del Nodo"
AVISO_SIN_AUDITORIA = "Hecho, pero no se pudo auditar en Actas"
CHECK_BASE = "La base no lo admite: revisa la hora."


# `Repositorio` abre una conexión por operación y el rol del panel tiene su CONNECTION LIMIT: el MCP no hace más de dos llamadas
# a la vez (cada una, entre 2 y 3 conexiones seguidas).
LIMITE_LLAMADAS = 2


def consumidor(ctx: Context) -> str | None:
    """El consumidor que dejó la guarda en la petición (#32), o None si la petición no pasó por ella."""
    peticion = ctx.request_context.request
    estado = getattr(peticion, "state", None)
    valor = getattr(estado, "consumidor_mcp", None)
    return valor if isinstance(valor, str) else None


async def _ejecutar(
    repo: Repositorio,
    ctx: Context,
    herramienta: str,
    consulta: Callable[[Repositorio], dict[str, Any]],
    escritura: bool = False,
) -> str:
    """Ejecuta la consulta, la audita con el consumidor que llama y devuelve JSON. Cualquier fallo es un error genérico (el
    mensaje de PostgreSQL puede llevar texto de una reunión). Si no se puede auditar, no sale ningún dato; sin consumidor
    conocido, tampoco se ejecuta: no se atribuye a nadie una llamada que no hizo. Una escritura ya hecha cuya auditoría falla
    devuelve su resultado con un aviso, no un error (que la pasarela reintentaría). Una escritura de un consumidor que no es la
    centralita del Nodo no se ejecuta y queda auditada como error. Los errores de dominio (`ConformidadNoValida`, que incluye
    `FormularioNoValido`) tienen mensajes fijos del código y salen tal cual; un CHECK de la base, con un mensaje fijo."""
    quien = consumidor(ctx)
    if quien is None:
        log.error("herramienta %s: sin consumidor", herramienta)
        raise ToolError("No se pudo auditar la llamada")
    inicio = time.perf_counter()
    mensaje: str | None = None
    datos: dict[str, Any] = {}
    try:
        if escritura and quien != CONSUMIDOR_ESCRITURA:
            raise lectura.ConsultaNoValida(NO_AUTORIZADO)
        datos = await asyncio.to_thread(consulta, repo)
        resultado = "ok"
    except lectura.NoEncontrada:
        resultado, mensaje = "error", "Reunión no encontrada"
    except (lectura.ConsultaNoValida, ConformidadNoValida) as exc:  # mensajes fijos
        resultado, mensaje = "error", str(exc)
    except psycopg.errors.CheckViolation:  # la hora pasó entre la comprobación y la base, como en el panel
        resultado, mensaje = "error", CHECK_BASE
    except Exception as exc:  # noqa: BLE001 — solo el tipo, nunca el mensaje
        log.error("herramienta %s: %s", herramienta, type(exc).__name__)
        resultado, mensaje = "error", "Error interno"
    ms = round((time.perf_counter() - inicio) * 1000)
    try:
        await asyncio.to_thread(repo.auditar_mcp, herramienta, resultado, ms, quien)
    except Exception as exc:  # noqa: BLE001
        log.error("auditoría de %s: %s", herramienta, type(exc).__name__)
        if not (escritura and resultado == "ok"):
            raise ToolError("No se pudo auditar la llamada") from None
        # La escritura ya está confirmada: un error haría reintentar a la pasarela y repetirla (otra reunión, otra
        # grabación). Queda la auditoría del Nodo y, en lo que crea, `pedido_por = hermes`.
        datos = {**datos, "aviso": AVISO_SIN_AUDITORIA}
    if mensaje is not None:
        raise ToolError(mensaje)
    return json.dumps(datos, ensure_ascii=False, separators=(",", ":"), default=str)


def crear_servidor(repo: Repositorio, version: str) -> MCPServer:
    """`version`: la del texto informativo vigente, la misma que muestra y acepta «Grabar» (`formulario.version_vigente`)."""
    limitador: list[anyio.CapacityLimiter] = []  # uno por servidor y dentro de su bucle: se crea en la primera llamada

    async def ejecutar(
        ctx: Context, herramienta: str, consulta: Callable[[Repositorio], dict[str, Any]], escritura: bool = False
    ) -> str:
        if not limitador:
            limitador.append(anyio.CapacityLimiter(LIMITE_LLAMADAS))
        async with limitador[0]:
            return await _ejecutar(repo, ctx, herramienta, consulta, escritura)

    servidor = MCPServer(
        "actas",
        instructions=(
            "Actas de las reuniones de socios de Cenit Digital. Los correos no salen y de los teléfonos solo los 3 últimos "
            "dígitos. Pagina `leer_acta` con `siguiente`. Programar, modificar, cancelar, grabar y parar solo por la centralita "
            "del Nodo, con el botón de un socio; la sala, por su nombre, y cada socio, por su clave o su nombre."
        ),
    )

    @servidor.tool(
        name="listar_reuniones",
        description="Lista las últimas reuniones (más recientes primero) con su estado, socios y duración. 25 por página.",
        annotations=SOLO_LECTURA,
        structured_output=False,
    )
    async def listar_reuniones(ctx: Context, estado: str | None = None, pagina: int = 1) -> str:
        return await ejecutar(ctx, "listar_reuniones", lambda r: lectura.listar_reuniones(r, estado, pagina))

    @servidor.tool(
        name="leer_acta",
        description=(
            "Una página de la transcripción de una reunión: quién habló, cuándo y qué dijo. Si `siguiente` no es null, vuelve a "
            "llamar con `desde` = `siguiente`."
        ),
        annotations=SOLO_LECTURA,
        structured_output=False,
    )
    async def leer_acta(ctx: Context, reunion_id: str, desde: int = 0) -> str:
        return await ejecutar(ctx, "leer_acta", lambda r: lectura.leer_acta(r, reunion_id, desde))

    @servidor.tool(
        name="buscar_en_actas",
        description="Busca texto (sin distinguir tildes) en todas las transcripciones. 20 resultados como máximo.",
        annotations=SOLO_LECTURA,
        structured_output=False,
    )
    async def buscar_en_actas(ctx: Context, consulta: str) -> str:
        return await ejecutar(ctx, "buscar_en_actas", lambda r: lectura.buscar_en_actas(r, consulta))

    def ahora() -> datetime:
        return datetime.now(UTC)

    @servidor.tool(
        name="programar_reunion",
        description=(
            "Programa la grabación de una reunión de socios: a su hora empieza sola, con la conformidad de cada socio que se "
            "graba (la da el socio que aprueba, decisión de Pablo). `para`: hora de Madrid, AAAA-MM-DDTHH:MM. `sala`: su nombre. "
            "`socios`: la clave corta o el nombre de cada socio activo."
        ),
        annotations=ESCRITURA,
        structured_output=False,
    )
    async def programar_reunion(
        ctx: Context,
        para: Annotated[str, Field(max_length=19)],
        sala: Annotated[str, Field(max_length=64)],
        socios: Annotated[list[Annotated[str, Field(max_length=64)]], Field(max_length=16)],
        tope_min: Literal[60, 120, 180],
        espera_min: Literal[15, 30, 60],
        repetir: Literal["no", "semanal", "mensual"] = "no",
        titulo: Annotated[str, Field(max_length=120)] | None = None,
    ) -> str:
        datos = {"titulo": titulo, "para": para, "sala": sala, "socios": socios, "tope_min": tope_min,
                 "espera_min": espera_min, "repetir": repetir}  # fmt: skip
        return await ejecutar(
            ctx, "programar_reunion", lambda r: escritura.programar_reunion(r, version, datos, ahora()), escritura=True
        )

    @servidor.tool(
        name="modificar_reunion",
        description="Cambia una reunión todavía programada (hora, sala, socios, tope o espera); reescribe sus conformidades.",
        annotations=ESCRITURA,
        structured_output=False,
    )
    async def modificar_reunion(
        ctx: Context,
        reunion_id: Annotated[str, Field(max_length=36)],
        para: Annotated[str, Field(max_length=19)],
        sala: Annotated[str, Field(max_length=64)],
        socios: Annotated[list[Annotated[str, Field(max_length=64)]], Field(max_length=16)],
        tope_min: Literal[60, 120, 180],
        espera_min: Literal[15, 30, 60],
        repetir: Literal["no", "semanal", "mensual"] = "no",
        titulo: Annotated[str, Field(max_length=120)] | None = None,
    ) -> str:
        datos = {"titulo": titulo, "para": para, "sala": sala, "socios": socios, "tope_min": tope_min,
                 "espera_min": espera_min, "repetir": repetir}  # fmt: skip
        return await ejecutar(
            ctx,
            "modificar_reunion",
            lambda r: escritura.modificar_reunion(r, version, reunion_id, datos, ahora()),
            escritura=True,
        )

    @servidor.tool(
        name="cancelar_reunion",
        description="Cancela una reunión programada sin borrar nada. `serie`: tampoco se programa la siguiente de la serie.",
        annotations=ESCRITURA,
        structured_output=False,
    )
    async def cancelar_reunion(ctx: Context, reunion_id: Annotated[str, Field(max_length=36)], serie: bool = False) -> str:
        return await ejecutar(ctx, "cancelar_reunion", lambda r: escritura.cancelar_reunion(r, reunion_id, serie), escritura=True)

    @servidor.tool(
        name="grabar",
        description=(
            "Graba ahora la reunión de socios, con la conformidad de cada socio que se graba (la da el socio que aprueba, "
            "decisión de Pablo). `sala`: su nombre. `socios`: la clave corta o el nombre de cada socio activo. `tope_min`: "
            "como mucho 60, 120 o 180 minutos (180 por defecto)."
        ),
        annotations=ESCRITURA,
        structured_output=False,
    )
    async def grabar(
        ctx: Context,
        sala: Annotated[str, Field(max_length=64)],
        socios: Annotated[list[Annotated[str, Field(max_length=64)]], Field(max_length=16)],
        tope_min: Literal[60, 120, 180] = 180,
        titulo: Annotated[str, Field(max_length=120)] | None = None,
    ) -> str:
        datos = {"titulo": titulo, "sala": sala, "socios": socios, "tope_min": tope_min}
        return await ejecutar(ctx, "grabar", lambda r: escritura.grabar(r, version, datos), escritura=True)

    @servidor.tool(
        name="parar_grabacion",
        description="Para la grabación en curso, como «Parar» en el panel.",
        annotations=ESCRITURA,
        structured_output=False,
    )
    async def parar_grabacion(ctx: Context) -> str:
        return await ejecutar(ctx, "parar_grabacion", escritura.parar_grabacion, escritura=True)

    return servidor


def crear_app_mcp(repo: Repositorio, hosts: tuple[str, ...], consumidores: Consumidores, version: str) -> Starlette:
    """La app del puerto del MCP (solo `POST /mcp`). Su lifespan ejecuta el gestor de sesiones del SDK: el servidor de este
    puerto se arranca con `lifespan="on"` (el del panel va apagado)."""
    logging.getLogger("mcp").setLevel(logging.WARNING)
    servidor = crear_servidor(repo, version)
    servidor.streamable_http_app(  # construye el gestor de sesiones; el enrutado es el nuestro
        streamable_http_path="/mcp",
        json_response=True,
        stateless_http=True,
        max_request_body_size=MAX_CUERPO,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=list(hosts), allowed_origins=[]
        ),
    )
    gestor = servidor.session_manager
    guarda = GuardaMcp(StreamableHTTPASGIApp(gestor), hosts, consumidores)

    @contextlib.asynccontextmanager
    async def ciclo(_: Starlette) -> AsyncIterator[None]:
        async with gestor.run():
            yield

    return Starlette(routes=[Route("/mcp", endpoint=guarda)], lifespan=ciclo)
