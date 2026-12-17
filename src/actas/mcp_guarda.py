"""Autenticación y rechazos de `/mcp` (ADR 0004): el token, su hash y la guarda ASGI delante del SDK.

Rechazos, en este orden: método ≠ POST (405, `Allow: POST`), `Host` fuera de la lista (403, DNS rebinding),
cualquier `Origin` (403: Hermes no es un navegador) y Bearer ausente o que no es de ningún consumidor (401). Nunca se
compara el token en claro: se compara su SHA-256 con `hmac.compare_digest`, con el de TODOS los consumidores (#32). El
consumidor que entra queda en `scope["state"]["consumidor_mcp"]`, que las herramientas leen de la petición (`request.state`).

Consumidores (adenda 1 del ADR 0004): `ACTAS_MCP_TOKEN_SHA256` es «compartido» y `ACTAS_MCP_TOKEN_SHA256_<X>`, el consumidor
«x» en minúsculas (`_PASARELA` → «pasarela», la centralita del Nodo). El `_` se conserva: el nombre va a la columna
`auditoria_mcp.consumidor`, cuyo CHECK es `^[a-z][a-z0-9_]{0,31}$` (migración 0011).
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from collections.abc import Iterable, Mapping

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

PREFIJO_TOKEN = "tmcp_"  # noqa: S105 — prefijo público del formato, no un secreto
CABECERAS = {"Cache-Control": "no-store"}
# Alias a nivel de módulo: si se muta, la importación falla (a diferencia de una anotación, que no se evalúa).
Cabeceras = dict[str, str] | None
Rechazo = Response | None

VARIABLE_MCP = "ACTAS_MCP_TOKEN_SHA256"
COMPARTIDO = "compartido"
_SUFIJO_MCP = re.compile(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*")
_LARGO_CONSUMIDOR = 32
_SHA256 = re.compile(r"[0-9a-f]{64}")


class ConfiguracionNoValida(ValueError):
    """Una variable de entorno del MCP que impide arrancar. El mensaje nombra la variable o el consumidor, nunca su valor."""


def tokens_mcp(entorno: Mapping[str, str]) -> tuple[tuple[str, str], ...]:
    """(consumidor, SHA-256) del Bearer de cada consumidor del MCP, ordenados por nombre.

    Una variable vacía no crea consumidor; un nombre o un hash mal formados, o dos consumidores con el mismo hash, impiden
    arrancar."""
    por_consumidor: dict[str, str] = {}
    prefijo = VARIABLE_MCP + "_"
    for variable, valor in entorno.items():
        if variable == VARIABLE_MCP:
            nombre = COMPARTIDO
        elif variable.startswith(prefijo):
            sufijo = variable.removeprefix(prefijo)
            if len(sufijo) > _LARGO_CONSUMIDOR or not _SUFIJO_MCP.fullmatch(sufijo):
                raise ConfiguracionNoValida(f"variable de token del MCP no válida: {variable!r}")
            nombre = sufijo.lower()
            if nombre == COMPARTIDO:
                raise ConfiguracionNoValida(f"«{COMPARTIDO}» es {VARIABLE_MCP}, sin sufijo: sobra {variable!r}")
        else:
            continue
        sha = valor.strip().lower()
        if not sha:
            continue
        if not _SHA256.fullmatch(sha):
            raise ConfiguracionNoValida(f"el hash de {variable} (consumidor {nombre!r}) no es un SHA-256 hexadecimal")
        por_consumidor[nombre] = sha
    vistos: dict[str, str] = {}
    for nombre, sha in sorted(por_consumidor.items()):
        if sha in vistos:
            raise ConfiguracionNoValida(f"los consumidores {vistos[sha]!r} y {nombre!r} comparten token")
        vistos[sha] = nombre
    return tuple(sorted(por_consumidor.items()))


def nuevo_token() -> str:
    return PREFIJO_TOKEN + secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def token_valido(recibido: str, esperado_sha256: str) -> bool:
    """Compara los SHA-256 en tiempo constante: ni el token ni su hash se comparan con `==`."""
    return hmac.compare_digest(hash_token(recibido).encode(), esperado_sha256.encode())


class Consumidores:
    """Los consumidores del MCP y el SHA-256 de su Bearer (#32, C7 de la centralita MCP).

    El hash del token recibido se compara en tiempo constante con el de TODOS, sin salir al primero: el tiempo no dice qué
    consumidor existe. Lo que se registra es el nombre, nunca el token ni su hash (tampoco en el `repr`).
    """

    def __init__(self, por_consumidor: Iterable[tuple[str, str]]) -> None:
        self._hashes = tuple((nombre, sha.encode()) for nombre, sha in por_consumidor)

    def __bool__(self) -> bool:
        return bool(self._hashes)

    def __repr__(self) -> str:
        return f"Consumidores({[nombre for nombre, _ in self._hashes]!r})"

    @staticmethod
    def _igual(a: bytes, b: bytes) -> bool:
        return hmac.compare_digest(a, b)

    def consumidor(self, token: str) -> str | None:
        """El consumidor dueño del token, o None (también con un token vacío)."""
        recibido = hash_token(token).encode()
        encontrado = None
        for nombre, sha in self._hashes:
            if self._igual(recibido, sha):
                encontrado = nombre
        return encontrado if token else None


def _rechazo(status: int, titulo: str, cabeceras: Cabeceras = None) -> Response:
    return JSONResponse(
        {"type": "about:blank", "title": titulo, "status": status},
        status_code=status,
        media_type="application/problem+json",
        headers=CABECERAS | (cabeceras or {}),
    )


class GuardaMcp:
    """ASGI delante del SDK: método, Host, Origin y Bearer."""

    def __init__(self, app: ASGIApp, hosts: tuple[str, ...], consumidores: Consumidores) -> None:
        self.app, self.hosts, self.consumidores = app, frozenset(hosts), consumidores

    def _rechazar(self, request: Request) -> Rechazo:
        if request.method != "POST":
            return _rechazo(405, "Método no permitido", {"Allow": "POST"})
        if request.headers.get("host", "") not in self.hosts:
            return _rechazo(403, "Host no admitido")
        if "origin" in request.headers:
            return _rechazo(403, "Origin no admitido")
        autorizacion = request.headers.get("authorization", "")
        esquema, _, token = autorizacion.partition(" ")
        consumidor = self.consumidores.consumidor(token.strip()) if esquema.lower() == "bearer" else None
        if consumidor is None:
            return _rechazo(401, "Token no válido", {"WWW-Authenticate": "Bearer"})
        request.state.consumidor_mcp = consumidor
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return
        respuesta = self._rechazar(Request(scope))
        if respuesta is not None:
            await respuesta(scope, receive, send)
            return
        await self.app(scope, receive, send)
