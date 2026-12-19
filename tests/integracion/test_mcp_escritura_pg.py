"""Escrituras del MCP contra PostgreSQL con el rol del panel (#32, C080 y C081; ADR 0005): las mismas funciones de la base que
«Grabar» y «Programar» del panel, con el usuario `hermes`, y las conformidades y el trigger de siempre."""

from datetime import UTC, datetime, timedelta

import pytest

from actas import escritura_mcp as em
from actas import lectura_mcp as lm
from actas.conformidad import ConformidadNoValida
from actas.estados import Estado
from actas.formulario import Socio
from actas.planificador import MADRID

VERSION = "v1"


@pytest.fixture
def datos(repo):
    repo.alta_socio(Socio("pablo123", "Pablo", "pablo@correo-privado.es"))
    repo.alta_socio(Socio("roberto9", "Roberto", None))
    repo.alta_socio(Socio("baja1", "Antiguo", None))
    repo.socio_activo("baja1", False)
    sala = repo.crear_sala("Despacho", "roomdespacho", "abcd", b"\x00" * 40, "pablo")
    return {"sala": sala}


def _para(horas: int) -> str:
    return (datetime.now(UTC) + timedelta(hours=horas)).astimezone(MADRID).strftime("%Y-%m-%dT%H:%M")


def test_programar_con_el_rol_del_panel_crea_la_reunion_y_una_conformidad_por_socio(repo_panel, repo, datos):
    r = em.programar_reunion(
        repo_panel,
        VERSION,
        {"titulo": "Socios", "para": _para(48), "sala": "despacho", "socios": ["Pablo", "roberto9"], "tope_min": 60,
         "espera_min": 15, "repetir": "no"},
        datetime.now(UTC),
    )  # fmt: skip
    assert r["estado"] == "programada" and r["sala"] == "Despacho" and r["socios"] == ["Pablo", "Roberto"]
    reunion = repo.reunion(r["reunion_id"])
    assert reunion["estado"] == Estado.PROGRAMADA and reunion["pedido_por"] == "hermes"
    assert reunion["sala_id"] == datos["sala"] and reunion["socios"] == ["pablo123", "roberto9"]
    assert repo.conformidades(r["reunion_id"]) == [("pablo123", VERSION), ("roberto9", VERSION)]
    volcado = str(r)
    for prohibido in ("pablo123", "roberto9", "correo-privado", datos["sala"], "roomdespacho"):
        assert prohibido not in volcado

    cambio = em.modificar_reunion(
        repo_panel,
        VERSION,
        r["reunion_id"],
        {"titulo": "Socios bis", "para": _para(72), "sala": "Despacho", "socios": ["pablo123"], "tope_min": 120,
         "espera_min": 30, "repetir": "semanal"},
        datetime.now(UTC),
    )  # fmt: skip
    assert cambio["socios"] == ["Pablo"]
    assert repo.conformidades(r["reunion_id"]) == [("pablo123", VERSION)]

    assert em.cancelar_reunion(repo_panel, r["reunion_id"], serie=True) == {
        "reunion_id": r["reunion_id"],
        "estado": "cancelada",
    }
    assert repo.reunion(r["reunion_id"])["estado"] == Estado.CANCELADA
    with pytest.raises(lm.ConsultaNoValida, match="Solo se cancela una reunión programada"):
        em.cancelar_reunion(repo_panel, r["reunion_id"], serie=False)
    with pytest.raises(lm.ConsultaNoValida, match="Solo se modifica una reunión programada"):
        em.modificar_reunion(
            repo_panel, VERSION, r["reunion_id"],
            {"para": _para(80), "sala": "Despacho", "socios": ["pablo123"], "tope_min": 60, "espera_min": 15,
             "repetir": "no"},
            datetime.now(UTC),
        )  # fmt: skip


def test_grabar_y_parar_como_el_panel(repo_panel, repo, datos):
    r = em.grabar(repo_panel, VERSION, {"titulo": "Ahora", "sala": "Despacho", "socios": ["Pablo", "Roberto"], "tope_min": 60})
    reunion = repo.reunion(r["reunion_id"])
    assert r["estado"] == "pedida" and reunion["estado"] == Estado.PEDIDA and reunion["pedido_por"] == "hermes"
    assert (reunion["tope_min"], reunion["titulo"]) == (60, "Ahora")
    assert repo.conformidades(r["reunion_id"]) == [("pablo123", VERSION), ("roberto9", VERSION)]

    with pytest.raises(lm.ConsultaNoValida, match="No hay ninguna grabación activa"):
        em.parar_grabacion(repo_panel)
    repo.mover(r["reunion_id"], Estado.PEDIDA, Estado.GRABANDO)
    assert em.parar_grabacion(repo_panel) == {"reunion_id": r["reunion_id"], "parada_pedida": True}
    assert repo.reunion(r["reunion_id"])["parar_pedido_en"] is not None


@pytest.mark.parametrize(
    ("cambio", "mensaje"),
    [
        ({"socios": ["Antiguo"]}, "socio"),  # dado de baja
        ({"socios": ["nadie"]}, "socio"),
        ({"socios": []}, "ningún socio"),
        ({"sala": "Cocina"}, "sala"),
        ({"para": "2020-01-01T10:00"}, "ya ha pasado"),
        ({"tope_min": 90}, "tope"),
    ],
)
def test_lo_que_no_vale_no_escribe_nada(repo_panel, repo, datos, cambio, mensaje):
    base_ = {"titulo": "x", "para": _para(24), "sala": "Despacho", "socios": ["Pablo"], "tope_min": 60, "espera_min": 15,
             "repetir": "no"}  # fmt: skip
    with pytest.raises(ConformidadNoValida, match=mensaje):  # FormularioNoValido es una ConformidadNoValida
        em.programar_reunion(repo_panel, VERSION, base_ | cambio, datetime.now(UTC))
    with repo.conexion() as c:
        assert c.execute("SELECT count(*) FROM reuniones").fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM conformidades").fetchone() == (0,)
