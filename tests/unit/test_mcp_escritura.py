"""Las escrituras del MCP por HTTP (#32, C080 y C081; ADR 0005): solo la centralita del Nodo («pasarela») escribe, con las
mismas validaciones del panel, el usuario `hermes`, la salida sin `push` ni `sala_id` y la auditoría de cada intento."""

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from starlette.testclient import TestClient
from test_mcp_http import ACEPTA, HOST, Auditable

from actas import escritura_mcp as em
from actas.mcp_guarda import Consumidores, hash_token, nuevo_token
from actas.mcp_servidor import crear_app_mcp
from actas.planificador import MADRID

COMPARTIDO = nuevo_token()
PASARELA = nuevo_token()
CONSUMIDORES = Consumidores((("compartido", hash_token(COMPARTIDO)), ("pasarela", hash_token(PASARELA))))
SALA = "3f1c2b9a-0d4e-4c55-9a7e-1b2c3d4e5f60"
RID = "8a6f0c1e-2b3d-4e5f-8a9b-0c1d2e3f4a5b"
ESCRITURAS = ("programar_reunion", "modificar_reunion", "cancelar_reunion", "grabar", "parar_grabacion")


class Escribible(Auditable):
    def __init__(self) -> None:
        super().__init__()
        self.escrito: list[tuple[Any, ...]] = []
        self.parada: str | None = RID
        self.estado_cancelar: bool | None = True
        self.fallo: Exception | None = None

    def salas(self) -> list[dict[str, Any]]:
        return [{"id": SALA, "nombre": "Despacho", "room": "roomdespacho"}]

    def socios(self) -> list[dict[str, Any]]:
        return [
            {"push": "pablo123", "nombre": "Pablo", "correo": "pablo@correo-privado.es", "activo": True},
            {"push": "roberto9", "nombre": "Roberto", "correo": None, "activo": True},
            {"push": "ana1", "nombre": "Ana", "correo": None, "activo": True},
            {"push": "ana2", "nombre": "Ana", "correo": None, "activo": True},
            {"push": "baja1", "nombre": "Antiguo", "correo": None, "activo": False},
        ]

    def programar(self, p: Any, usuario: str) -> str:
        if self.fallo:
            raise self.fallo
        self.escrito.append(("programar", p, usuario))
        return RID

    def modificar_programada(self, rid: str, p: Any, usuario: str) -> bool | None:
        self.escrito.append(("modificar", rid, p, usuario))
        return self.estado_cancelar

    def cancelar(self, rid: str, usuario: str, serie: bool = False) -> bool | None:
        self.escrito.append(("cancelar", rid, usuario, serie))
        return self.estado_cancelar

    def pedir(self, peticion: Any, pedido_por: str, sala_id: str, titulo: str | None, tope_min: int) -> str:
        self.escrito.append(("pedir", peticion, pedido_por, sala_id, titulo, tope_min))
        return RID

    def pedir_parada(self) -> str | None:
        self.escrito.append(("parar",))
        return self.parada


@pytest.fixture
def repo() -> Escribible:
    return Escribible()


@pytest.fixture
def cliente(repo: Escribible) -> Iterator[TestClient]:
    app = crear_app_mcp(repo, (HOST,), CONSUMIDORES, "v1")  # type: ignore[arg-type]
    with TestClient(app, base_url=f"http://{HOST}") as c:
        yield c


def llamar(c: TestClient, token: str, herramienta: str, **args: Any) -> dict[str, Any]:
    cuerpo = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": herramienta, "arguments": args}}
    cab = {"Authorization": f"Bearer {token}", "Accept": ACEPTA, "Content-Type": "application/json"}
    r = c.post("/mcp", content=json.dumps(cuerpo), headers=cab)
    assert r.status_code == 200, r.text
    resultado: dict[str, Any] = r.json()["result"]
    return resultado


def para(horas: int = 48) -> str:
    return (datetime.now(UTC) + timedelta(hours=horas)).astimezone(MADRID).strftime("%Y-%m-%dT%H:%M")


def programar(c: TestClient, token: str = PASARELA, **extra: Any) -> dict[str, Any]:
    args = {"titulo": "Socios", "para": para(), "sala": "despacho", "socios": ["Pablo", "roberto9"], "tope_min": 60,
            "espera_min": 15, "repetir": "no"} | extra  # fmt: skip
    return llamar(c, token, "programar_reunion", **args)


def texto(r: dict[str, Any]) -> str:
    valor: str = r["content"][0]["text"]
    return valor


def test_la_pasarela_programa_por_la_funcion_del_panel_con_el_usuario_hermes(cliente: TestClient, repo: Escribible) -> None:
    r = programar(cliente)
    assert not r.get("isError"), r
    datos = json.loads(texto(r))
    assert datos["reunion_id"] == RID and datos["estado"] == "programada"
    assert datos["sala"] == "Despacho" and datos["socios"] == ["Pablo", "Roberto"]
    assert datos["para"].endswith(("+01:00", "+02:00"))  # hora de Madrid
    ((accion, p, usuario),) = repo.escrito
    assert (accion, usuario, p.sala_id, p.socios, p.version) == ("programar", "hermes", SALA, ("pablo123", "roberto9"), "v1")
    assert (p.tope_min, p.espera_min, p.repetir, p.titulo) == (60, 15, "no", "Socios")
    for prohibido in ("pablo123", "roberto9", "correo-privado", SALA, "roomdespacho"):
        assert prohibido not in texto(r)
    assert repo.auditoria[-1][:2] == ("programar_reunion", "ok") and repo.auditoria[-1][3] == "pasarela"


@pytest.mark.parametrize("herramienta", ESCRITURAS)
def test_sin_ser_la_pasarela_no_se_escribe_nada_y_queda_auditado(cliente: TestClient, repo: Escribible, herramienta: str) -> None:
    args: dict[str, Any] = {
        "programar_reunion": {"para": para(), "sala": "Despacho", "socios": ["Pablo"], "tope_min": 60, "espera_min": 15},
        "modificar_reunion": {"reunion_id": RID, "para": para(), "sala": "Despacho", "socios": ["Pablo"], "tope_min": 60,
                              "espera_min": 15},
        "cancelar_reunion": {"reunion_id": RID},
        "grabar": {"sala": "Despacho", "socios": ["Pablo"]},
        "parar_grabacion": {},
    }[herramienta]  # fmt: skip
    r = llamar(cliente, COMPARTIDO, herramienta, **args)
    assert r["isError"] and "No autorizado" in texto(r)
    assert repo.escrito == []
    assert repo.auditoria[-1][0] == herramienta and repo.auditoria[-1][1] == "error" and repo.auditoria[-1][3] == "compartido"


def test_grabar_ahora_como_el_panel(cliente: TestClient, repo: Escribible) -> None:
    r = llamar(cliente, PASARELA, "grabar", titulo="Ahora", sala="Despacho", socios=["pablo123"])
    datos = json.loads(texto(r))
    assert datos == {"reunion_id": RID, "estado": "pedida", "sala": "Despacho", "socios": ["Pablo"], "tope_min": 180}
    ((accion, peticion, pedido_por, sala, titulo, tope),) = repo.escrito
    assert (accion, peticion.socios, peticion.version, pedido_por, sala, titulo, tope) == (
        "pedir", ("pablo123",), "v1", "hermes", SALA, "Ahora", 180
    )  # fmt: skip


def test_cancelar_modificar_y_parar(cliente: TestClient, repo: Escribible) -> None:
    assert json.loads(texto(llamar(cliente, PASARELA, "cancelar_reunion", reunion_id=RID, serie=True))) == {
        "reunion_id": RID,
        "estado": "cancelada",
    }
    assert repo.escrito[-1] == ("cancelar", RID, "hermes", True)
    assert json.loads(texto(llamar(cliente, PASARELA, "parar_grabacion"))) == {"reunion_id": RID, "parada_pedida": True}
    repo.estado_cancelar, repo.parada = False, None
    r = llamar(cliente, PASARELA, "cancelar_reunion", reunion_id=RID)
    assert r["isError"] and texto(r).endswith("Solo se cancela una reunión programada.")
    r = llamar(cliente, PASARELA, "modificar_reunion", reunion_id=RID, para=para(), sala="Despacho", socios=["Pablo"],
               tope_min=60, espera_min=15)  # fmt: skip
    assert r["isError"] and texto(r).endswith("Solo se modifica una reunión programada.")
    r = llamar(cliente, PASARELA, "parar_grabacion")
    assert r["isError"] and texto(r).endswith("No hay ninguna grabación activa.")
    repo.estado_cancelar = None
    r = llamar(cliente, PASARELA, "cancelar_reunion", reunion_id=RID)
    assert r["isError"] and texto(r).endswith("Reunión no encontrada")
    r = llamar(cliente, PASARELA, "cancelar_reunion", reunion_id="no-es-un-uuid")
    assert r["isError"] and texto(r).endswith("Reunión no encontrada")


@pytest.mark.parametrize(
    ("extra", "mensaje"),
    [
        ({"socios": ["Antiguo"]}, "solo se graba a los socios conocidos"),  # dado de baja
        ({"socios": ["Ana"]}, "solo se graba a los socios conocidos"),  # nombre de dos socios
        ({"socios": []}, "ningún socio conforme"),
        ({"sala": "Cocina"}, "no hay ninguna sala con ese nombre"),
        ({"para": "2020-01-01T10:00"}, "la hora de empezar ya ha pasado"),
        ({"para": "mañana"}, "AAAA-MM-DDTHH:MM"),
    ],
)
def test_los_errores_de_dominio_salen_tal_cual_y_no_escriben(
    cliente: TestClient, repo: Escribible, extra: dict[str, Any], mensaje: str
) -> None:
    r = programar(cliente, **extra)
    assert r["isError"] and mensaje in texto(r)
    assert repo.escrito == [] and repo.auditoria[-1][1] == "error"


def test_un_check_de_la_base_es_un_mensaje_fijo(cliente: TestClient, repo: Escribible) -> None:
    repo.fallo = psycopg.errors.CheckViolation("Failing row contains (secreto)")
    r = programar(cliente)
    assert r["isError"] and texto(r).endswith("La base no lo admite: revisa la hora.") and "secreto" not in json.dumps(r)


def test_anotaciones_y_lista_de_herramientas(cliente: TestClient) -> None:
    cuerpo = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    cab = {"Authorization": f"Bearer {PASARELA}", "Accept": ACEPTA, "Content-Type": "application/json"}
    herramientas = {h["name"]: h for h in cliente.post("/mcp", content=json.dumps(cuerpo), headers=cab).json()["result"]["tools"]}
    assert set(herramientas) == {"listar_reuniones", "leer_acta", "buscar_en_actas", *ESCRITURAS}
    for nombre in ESCRITURAS:
        a = herramientas[nombre]["annotations"]
        assert a["readOnlyHint"] is False and a["openWorldHint"] is False, nombre
        assert "ctx" not in herramientas[nombre]["inputSchema"]["properties"]
    assert herramientas["programar_reunion"]["annotations"]["destructiveHint"] is False
    assert herramientas["grabar"]["annotations"]["destructiveHint"] is False
    esquema = herramientas["programar_reunion"]["inputSchema"]["properties"]
    assert esquema["tope_min"]["enum"] == [60, 120, 180] and esquema["espera_min"]["enum"] == [15, 30, 60]
    assert esquema["repetir"]["enum"] == ["no", "semanal", "mensual"]


def test_el_modulo_usa_el_usuario_hermes() -> None:
    assert em.USUARIO == "hermes"


# Lo que el esquema del SDK ya filtra por HTTP, comprobado en el módulo (defensa en profundidad).
@pytest.mark.parametrize("socios", ["Pablo", None, [3], ["x" * 65], ["pablo123", None]])
def test_socios_que_no_son_una_lista_de_textos_validos(repo: Escribible, socios: Any) -> None:
    with pytest.raises(em.FormularioNoValido):
        em.grabar(repo, "v1", {"sala": "Despacho", "socios": socios})  # type: ignore[arg-type]
    assert repo.escrito == []


@pytest.mark.parametrize("sala", [None, "", "  ", 7, "Despach"])
def test_una_sala_sin_nombre_exacto_no_vale(repo: Escribible, sala: Any) -> None:
    with pytest.raises(em.FormularioNoValido, match="sala"):
        em.grabar(repo, "v1", {"sala": sala, "socios": ["Pablo"]})  # type: ignore[arg-type]


def test_la_sala_y_el_socio_sin_distinguir_mayusculas_ni_espacios(repo: Escribible) -> None:
    r = em.grabar(repo, "v1", {"sala": "  DESPACHO ", "socios": [" pablo ", "Roberto"], "tope_min": 60})  # type: ignore[arg-type]
    assert (r["sala"], r["socios"], r["tope_min"]) == ("Despacho", ["Pablo", "Roberto"], 60)
    assert repo.escrito[0][1].socios == ("pablo123", "roberto9")


def test_cancelar_solo_con_serie_verdadera_y_un_id_valido(repo: Escribible) -> None:
    em.cancelar_reunion(repo, RID, "sí")  # type: ignore[arg-type]
    assert repo.escrito[-1] == ("cancelar", RID, "hermes", False)
    for rid in (None, 5, "", RID + "x"):
        with pytest.raises(em.NoEncontrada):
            em.cancelar_reunion(repo, rid, True)  # type: ignore[arg-type]
        with pytest.raises(em.NoEncontrada):
            em.modificar_reunion(repo, "v1", rid, {}, datetime.now(UTC))  # type: ignore[arg-type]


def test_la_version_es_la_vigente(repo: Escribible) -> None:
    em.grabar(repo, "v2", {"sala": "Despacho", "socios": ["Pablo"]})  # type: ignore[arg-type]
    assert repo.escrito[0][1].version == "v2"


# ── Revisión de seguridad de A2 ──────────────────────────────────────────────────────────────────────────────────────────


class Ambiguo(Escribible):
    def __init__(self, socios: list[dict[str, Any]], salas: list[str]) -> None:
        super().__init__()
        self._lista, self._salas = socios, salas

    def socios(self) -> list[dict[str, Any]]:
        return self._lista

    def salas(self) -> list[dict[str, Any]]:
        return [{"id": f"00000000-0000-4000-8000-00000000000{i}", "nombre": n, "room": "r"} for i, n in enumerate(self._salas)]


def _socio(push: str, nombre: str, activo: bool = True) -> dict[str, Any]:
    return {"push": push, "nombre": nombre, "correo": None, "activo": activo}


@pytest.mark.parametrize(
    "socios",
    [
        [_socio("ana", "Ana Ruiz"), _socio("x7", "ana")],  # la clave de una es el nombre de otra
        [_socio("ana", "Antigua", activo=False), _socio("x7", "Ana")],  # la clave de una de baja es el nombre de otra
    ],
)
def test_un_texto_que_puede_ser_dos_personas_no_graba(socios: list[dict[str, Any]]) -> None:
    repo = Ambiguo(socios, ["Despacho"])
    with pytest.raises(em.FormularioNoValido, match="socios conocidos"):
        em.grabar(repo, "v1", {"sala": "Despacho", "socios": ["ana"]})  # type: ignore[arg-type]
    assert repo.escrito == []


def test_un_socio_de_baja_no_se_graba_ni_por_su_nombre() -> None:
    repo = Ambiguo([_socio("ant", "Antiguo", activo=False), _socio("p", "Pablo")], ["Despacho"])
    for pedido in ("ant", "Antiguo"):
        with pytest.raises(em.FormularioNoValido, match="socios conocidos"):
            em.grabar(repo, "v1", {"sala": "Despacho", "socios": [pedido]})  # type: ignore[arg-type]


def test_la_sala_exacta_gana_y_sin_ella_solo_vale_una_coincidencia() -> None:
    repo = Ambiguo([_socio("p", "Pablo")], ["sala a", "Sala A", "Cocina"])
    assert em.grabar(repo, "v1", {"sala": "Sala A", "socios": ["p"]})["sala"] == "Sala A"  # type: ignore[arg-type]
    assert em.grabar(repo, "v1", {"sala": "sala a", "socios": ["p"]})["sala"] == "sala a"  # type: ignore[arg-type]
    assert em.grabar(repo, "v1", {"sala": "COCINA ", "socios": ["p"]})["sala"] == "Cocina"  # type: ignore[arg-type]
    with pytest.raises(em.FormularioNoValido, match="sala"):
        em.grabar(repo, "v1", {"sala": "SALA A", "socios": ["p"]})  # type: ignore[arg-type]


def test_si_la_escritura_ya_se_hizo_y_no_se_puede_auditar_devuelve_el_resultado_con_aviso(
    cliente: TestClient, repo: Escribible, caplog: pytest.LogCaptureFixture
) -> None:
    # Un error haría reintentar a la pasarela y crearía otra reunión: la escritura ya está confirmada.
    repo.fallar = True
    r = llamar(cliente, PASARELA, "grabar", sala="Despacho", socios=["Pablo"])
    assert not r.get("isError"), r
    datos = json.loads(texto(r))
    assert datos["reunion_id"] == RID and datos["aviso"] == "Hecho, pero no se pudo auditar en Actas"
    assert len(repo.escrito) == 1
    assert "secreto" not in caplog.text


def test_si_una_escritura_falla_y_no_se_puede_auditar_sigue_siendo_un_error(cliente: TestClient, repo: Escribible) -> None:
    repo.fallar = True
    r = llamar(cliente, PASARELA, "grabar", sala="Cocina", socios=["Pablo"])
    assert r["isError"] and texto(r).endswith("No se pudo auditar la llamada")
    r = llamar(cliente, COMPARTIDO, "grabar", sala="Despacho", socios=["Pablo"])
    assert r["isError"] and texto(r).endswith("No se pudo auditar la llamada") and repo.escrito == []
