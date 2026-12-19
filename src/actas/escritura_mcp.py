"""Lo que el MCP escribe en Actas (#32, C080 y C081; ADR 0005): programar, modificar y cancelar una reunión, grabar ahora y parar.

Siempre por las mismas validaciones y funciones que «Grabar», «Programar», «Modificar», «Cancelar» y «Parar» del panel
(`formulario.validar_grabar`, `planificador.validar_programacion` y `titulo`/`tope`, y `Repositorio.pedir`, `programar`,
`modificar_programada`, `cancelar` y `pedir_parada`), con el usuario `hermes` en `pedido_por` y en los eventos. El trigger
`comprobar_conformidades` y `conformidad.validar` no cambian: una reunión sigue sin grabarse sin la conformidad de cada socio.
Decisión de Pablo del 28-11-2026 (C081): «Herramienta INTERNA y consentimiento de los socios dado. Programar y grabar: ⚠ con el
botón de un socio». Quién puede llamar (solo la centralita del Nodo, que pide la solicitud de C6 en las ⚠ y el botón nativo en
las E) lo decide `mcp_servidor.py`.

Los argumentos llevan nombres, nunca identificadores internos: la sala por su nombre y cada socio por su clave corta (`push`) o
por su nombre, si es de un solo socio activo. La salida es la de la lista blanca: nunca `push`, correo, `sala_id` ni la clave de
la sala; los nombres de los socios, como en `lectura_mcp`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from actas import planificador
from actas.base import Repositorio, es_uuid
from actas.enmascarar import enmascarar
from actas.formulario import FormularioNoValido, validar_grabar
from actas.lectura_mcp import ConsultaNoValida, NoEncontrada

Fila = dict[str, Any]

USUARIO = "hermes"
TOPE_TEXTO = 64


def _clave(texto: Any) -> str:
    return texto.strip().casefold() if isinstance(texto, str) else ""


def _sala(repo: Repositorio, nombre: Any) -> tuple[str, str]:
    """(sala_id, nombre) de la sala con ese nombre. La base solo garantiza nombres únicos tal cual (con mayúsculas): gana el
    nombre exacto y, si no lo hay, vale el que coincide sin mayúsculas ni espacios solo si es uno."""
    salas = repo.salas()
    for s in salas:
        if s["nombre"] == nombre:
            return str(s["id"]), str(s["nombre"])
    buscada = _clave(nombre)
    parecidas = [s for s in salas if buscada and _clave(s["nombre"]) == buscada]
    if len(parecidas) != 1:
        raise FormularioNoValido("no hay ninguna sala con ese nombre")
    return str(parecidas[0]["id"]), str(parecidas[0]["nombre"])


def _socios(repo: Repositorio, socios: Any) -> tuple[list[str], dict[str, str]]:
    """Los `push` de los socios pedidos y el nombre de cada activo. Cada texto se busca entre TODOS los socios (activos o
    no), por su clave corta o por su nombre: tiene que señalar a una sola persona y estar activa. Uno desconocido, dado de
    baja o que pueda ser dos personas es un error: no se graba a quien no se sabe quién es."""
    todos = repo.socios()
    activos = {str(s["push"]): str(s["nombre"]) for s in todos if s["activo"]}
    if not isinstance(socios, Sequence) or isinstance(socios, str):
        raise FormularioNoValido("socios: la lista de socios que se graban")
    elegidos: list[str] = []
    for pedido in socios:
        if not isinstance(pedido, str) or len(pedido) > TOPE_TEXTO:
            raise FormularioNoValido("solo se graba a los socios conocidos")
        clave = _clave(pedido)
        personas = {str(s["push"]) for s in todos if s["push"] == pedido or (clave and _clave(s["nombre"]) == clave)}
        if len(personas) != 1 or next(iter(personas)) not in activos:
            raise FormularioNoValido("solo se graba a los socios conocidos (un socio activo por clave o por nombre)")
        elegidos.append(next(iter(personas)))
    return elegidos, activos


def _nombres(socios: Sequence[str], activos: Mapping[str, str]) -> list[str]:
    return [enmascarar(activos[s], 64) for s in socios]


def _programacion(repo: Repositorio, version: str, datos: Mapping[str, Any], ahora: datetime) -> tuple[Any, str, list[str]]:
    sala_id, sala = _sala(repo, datos.get("sala"))
    elegidos, activos = _socios(repo, datos.get("socios"))
    pedida = validar_grabar(elegidos, version, activos, (version,))
    programacion = planificador.validar_programacion(
        str(datos.get("titulo") or ""),
        sala_id,
        str(datos.get("para") or ""),
        str(datos.get("tope_min")),
        str(datos.get("repetir") or "no"),
        str(datos.get("espera_min")),
        pedida,
        ahora,
    )
    return programacion, sala, _nombres(pedida.socios, activos)


def _hora(para: datetime) -> str:
    return para.astimezone(planificador.MADRID).isoformat()


def programar_reunion(repo: Repositorio, version: str, datos: Mapping[str, Any], ahora: datetime) -> Fila:
    """«Programar» del panel: la reunión `programada` y una conformidad por socio (función `programar`)."""
    p, sala, socios = _programacion(repo, version, datos, ahora)
    rid = repo.programar(p, USUARIO)
    return {"reunion_id": rid, "estado": "programada", "para": _hora(p.para), "sala": sala, "socios": socios}


def _reunion_id(rid: Any) -> str:
    if not isinstance(rid, str) or not es_uuid(rid):
        raise NoEncontrada
    return rid


def modificar_reunion(repo: Repositorio, version: str, rid: Any, datos: Mapping[str, Any], ahora: datetime) -> Fila:
    """«Modificar» del panel (@a49): solo una reunión todavía programada; reescribe sus conformidades."""
    rid = _reunion_id(rid)
    p, sala, socios = _programacion(repo, version, datos, ahora)
    hecho = repo.modificar_programada(rid, p, USUARIO)
    if hecho is None:
        raise NoEncontrada
    if not hecho:
        raise ConsultaNoValida("Solo se modifica una reunión programada.")
    return {"reunion_id": rid, "estado": "programada", "para": _hora(p.para), "sala": sala, "socios": socios}


def cancelar_reunion(repo: Repositorio, rid: Any, serie: bool) -> Fila:
    """«Cancelar» del panel (@a50): programada → cancelada, sin borrar nada. `serie`: tampoco se programa la siguiente."""
    rid = _reunion_id(rid)
    hecho = repo.cancelar(rid, USUARIO, serie is True)
    if hecho is None:
        raise NoEncontrada
    if not hecho:
        raise ConsultaNoValida("Solo se cancela una reunión programada.")
    return {"reunion_id": rid, "estado": "cancelada"}


def grabar(repo: Repositorio, version: str, datos: Mapping[str, Any]) -> Fila:
    """«Grabar ahora» del panel: la reunión `pedida` y una conformidad por socio, en la misma transacción (`pedir`)."""
    sala_id, sala = _sala(repo, datos.get("sala"))
    elegidos, activos = _socios(repo, datos.get("socios"))
    pedida = validar_grabar(elegidos, version, activos, (version,))
    titulo = planificador.titulo(str(datos.get("titulo") or ""))
    tope = planificador.tope(str(datos.get("tope_min") or max(planificador.TOPES_MIN)))
    rid = repo.pedir(pedida, USUARIO, sala_id, titulo, tope)
    return {"reunion_id": rid, "estado": "pedida", "sala": sala, "socios": _nombres(pedida.socios, activos), "tope_min": tope}


def parar_grabacion(repo: Repositorio) -> Fila:
    """«Parar» del panel: pide parar la grabación activa (deja de captar voz)."""
    rid = repo.pedir_parada()
    if rid is None:
        raise ConsultaNoValida("No hay ninguna grabación activa.")
    return {"reunion_id": rid, "parada_pedida": True}
