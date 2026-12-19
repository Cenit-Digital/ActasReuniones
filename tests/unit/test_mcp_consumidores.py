"""Un token por consumidor en el MCP (#32, C7 de la centralita): la pasarela del Nodo tiene el suyo.

`ACTAS_MCP_TOKEN_SHA256` sigue siendo el consumidor «compartido» (Hermes directo, hoy) y `ACTAS_MCP_TOKEN_SHA256_<X>` es el
consumidor «x». La guarda sabe quién llama y lo deja en la petición: las escrituras que lleguen serán solo de «pasarela», y cada
llamada queda auditada con su consumidor (columna `consumidor` de `auditoria_mcp`, migración 0011).
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Iterator
from typing import Any

import pytest
from starlette.testclient import TestClient
from test_mcp_http import ACEPTA, HOST, Auditable

from actas import mcp_servidor
from actas.mcp_guarda import ConfiguracionNoValida, Consumidores, GuardaMcp, hash_token, nuevo_token, tokens_mcp
from actas.mcp_servidor import crear_app_mcp

COMPARTIDO = nuevo_token()
PASARELA = nuevo_token()
# El CHECK de `auditoria_mcp.consumidor` (migración 0011): todo nombre que salga de `tokens_mcp` tiene que caber.
NOMBRE_EN_LA_BASE = re.compile(r"[a-z][a-z0-9_]{0,31}")


# ── Configuración ────────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_el_hash_de_siempre_es_el_consumidor_compartido() -> None:
    assert tokens_mcp({"ACTAS_MCP_TOKEN_SHA256": hash_token(COMPARTIDO)}) == (("compartido", hash_token(COMPARTIDO)),)


def test_un_hash_por_consumidor_con_su_nombre() -> None:
    tokens = tokens_mcp(
        {
            "ACTAS_MCP_TOKEN_SHA256": hash_token(COMPARTIDO),
            "ACTAS_MCP_TOKEN_SHA256_PASARELA": hash_token(PASARELA).upper(),
            "ACTAS_MCP_TOKEN_SHA256_AGENTE_FACTORIA": " " + hash_token("otro") + " ",
            "ACTAS_MCP_HOSTS": HOST,
            "ACTAS_DSN": "postgresql:///actas",
        }
    )
    # En Actas el nombre conserva el `_` (no pasa a `-` como en Transcribir): el CHECK de la base no admite guiones.
    assert [n for n, _ in tokens] == ["agente_factoria", "compartido", "pasarela"]
    assert dict(tokens)["pasarela"] == hash_token(PASARELA)  # en minúsculas
    assert dict(tokens)["agente_factoria"] == hash_token("otro")  # sin espacios


def test_los_nombres_caben_en_el_check_de_la_base() -> None:
    sufijo = "A" + "_B9" * 10 + "C"  # 32 caracteres, el máximo
    tokens = tokens_mcp({"ACTAS_MCP_TOKEN_SHA256_" + sufijo: hash_token(PASARELA), "ACTAS_MCP_TOKEN_SHA256": hash_token("x")})
    assert len(sufijo) == 32 and all(NOMBRE_EN_LA_BASE.fullmatch(n) for n, _ in tokens)


def test_una_variable_vacia_no_crea_consumidor() -> None:
    assert tokens_mcp({"ACTAS_MCP_TOKEN_SHA256": "", "ACTAS_MCP_TOKEN_SHA256_PASARELA": "  "}) == ()
    assert tokens_mcp({}) == ()


@pytest.mark.parametrize(
    "variable",
    [
        "ACTAS_MCP_TOKEN_SHA256_pasarela",
        "ACTAS_MCP_TOKEN_SHA256_",
        "ACTAS_MCP_TOKEN_SHA256__PASARELA",
        "ACTAS_MCP_TOKEN_SHA256_PASARELA_",
        "ACTAS_MCP_TOKEN_SHA256_PASA__RELA",
        "ACTAS_MCP_TOKEN_SHA256_1PASARELA",
        "ACTAS_MCP_TOKEN_SHA256_PASA-RELA",
        "ACTAS_MCP_TOKEN_SHA256_PASARELA\n",
        "ACTAS_MCP_TOKEN_SHA256_" + "X" * 33,
        "ACTAS_MCP_TOKEN_SHA256_COMPARTIDO",
    ],
)
def test_un_nombre_de_variable_no_valido_impide_arrancar(variable: str) -> None:
    with pytest.raises(ConfiguracionNoValida) as error:
        tokens_mcp({variable: hash_token(PASARELA)})
    assert hash_token(PASARELA) not in str(error.value) and "ACTAS_MCP_TOKEN_SHA256" in str(error.value)


def test_las_variables_parecidas_no_son_de_consumidores() -> None:
    assert tokens_mcp({"ACTAS_MCP_TOKEN_SHA2560": "no", "ACTAS_MCP_TOKEN": "no", "X_ACTAS_MCP_TOKEN_SHA256": "no"}) == ()


@pytest.mark.parametrize("valor", ["abc", "g" * 64, hash_token(PASARELA) + "0", hash_token(PASARELA)[:-1], PASARELA])
def test_un_hash_mal_formado_impide_arrancar_sin_mostrarlo(valor: str) -> None:
    with pytest.raises(ConfiguracionNoValida, match="pasarela") as error:
        tokens_mcp({"ACTAS_MCP_TOKEN_SHA256_PASARELA": valor})
    assert valor not in str(error.value) and "ACTAS_MCP_TOKEN_SHA256_PASARELA" in str(error.value)


def test_dos_consumidores_con_el_mismo_hash_impiden_arrancar() -> None:
    with pytest.raises(ConfiguracionNoValida, match=r"compartido.*pasarela") as error:
        tokens_mcp(
            {"ACTAS_MCP_TOKEN_SHA256": hash_token(PASARELA), "ACTAS_MCP_TOKEN_SHA256_PASARELA": hash_token(PASARELA).upper()}
        )
    assert hash_token(PASARELA) not in str(error.value)


def test_el_error_de_configuracion_es_un_value_error() -> None:
    assert issubclass(ConfiguracionNoValida, ValueError)


# ── Consumidores ─────────────────────────────────────────────────────────────────────────────────────────────────────────────


def test_cada_token_es_de_su_consumidor_y_uno_ajeno_de_nadie() -> None:
    c = Consumidores((("compartido", hash_token(COMPARTIDO)), ("pasarela", hash_token(PASARELA))))
    assert c.consumidor(COMPARTIDO) == "compartido" and c.consumidor(PASARELA) == "pasarela"
    assert c.consumidor(nuevo_token()) is None and c.consumidor("") is None
    assert c.consumidor(PASARELA + "x") is None and c.consumidor(PASARELA[:-1]) is None


def test_compara_con_todos_en_tiempo_constante_sin_salir_al_primero() -> None:
    comparados: list[bytes] = []

    class Espia(Consumidores):
        @staticmethod
        def _igual(a: bytes, b: bytes) -> bool:
            comparados.append(b)
            return Consumidores._igual(a, b)

    c = Espia((("compartido", hash_token(COMPARTIDO)), ("pasarela", hash_token(PASARELA))))
    assert c.consumidor(COMPARTIDO) == "compartido" and len(comparados) == 2
    assert "compare_digest" in Consumidores._igual.__code__.co_names


def test_un_bearer_vacio_no_entra_ni_con_el_hash_de_la_cadena_vacia() -> None:
    assert Consumidores((("vacio", hash_token("")),)).consumidor("") is None


def test_sin_consumidores_nadie_entra() -> None:
    assert Consumidores(()).consumidor(PASARELA) is None and not Consumidores(())
    assert Consumidores((("pasarela", hash_token(PASARELA)),))


def test_el_repr_no_muestra_los_hashes() -> None:
    texto = repr(Consumidores((("compartido", hash_token(COMPARTIDO)), ("pasarela", hash_token(PASARELA)))))
    assert hash_token(PASARELA) not in texto and hash_token(COMPARTIDO) not in texto
    assert "compartido" in texto and "pasarela" in texto


# ── Guarda y punta a punta ───────────────────────────────────────────────────────────────────────────────────────────────────


def test_la_guarda_deja_el_consumidor_en_la_peticion() -> None:
    vistos: list[Any] = []

    async def interior(scope: Any, receive: Any, send: Any) -> None:
        vistos.append(scope["state"]["consumidor_mcp"])

    guarda = GuardaMcp(interior, (HOST,), Consumidores((("pasarela", hash_token(PASARELA)),)))
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/mcp",
        "headers": [(b"host", HOST.encode()), (b"authorization", f"Bearer {PASARELA}".encode())],
    }
    asyncio.run(guarda(scope, None, None))  # type: ignore[arg-type]
    assert vistos == ["pasarela"]


@pytest.fixture
def repo() -> Auditable:
    return Auditable()


@pytest.fixture
def cliente(repo: Auditable) -> Iterator[TestClient]:
    consumidores = Consumidores((("compartido", hash_token(COMPARTIDO)), ("pasarela", hash_token(PASARELA))))
    with TestClient(crear_app_mcp(repo, (HOST,), consumidores, "v1"), base_url=f"http://{HOST}") as c:  # type: ignore[arg-type]
        yield c


def _rpc(cliente: TestClient, token: str, metodo: str, params: dict[str, Any]) -> Any:
    cuerpo = {"jsonrpc": "2.0", "id": 1, "method": metodo, "params": params}
    cabeceras = {"Authorization": f"Bearer {token}", "Accept": ACEPTA, "Content-Type": "application/json"}
    return cliente.post("/mcp", content=json.dumps(cuerpo), headers=cabeceras)


def _listar(cliente: TestClient, token: str) -> int:
    return int(_rpc(cliente, token, "tools/call", {"name": "listar_reuniones", "arguments": {}}).status_code)


def test_cada_consumidor_entra_y_la_auditoria_dice_quien_llamo(cliente: TestClient, repo: Auditable) -> None:
    assert _listar(cliente, PASARELA) == 200 and _listar(cliente, COMPARTIDO) == 200
    assert [a[3] for a in repo.auditoria] == ["pasarela", "compartido"]
    assert all(a[:2] == ("listar_reuniones", "ok") for a in repo.auditoria)


def test_un_token_que_no_es_de_ningun_consumidor_401(cliente: TestClient, repo: Auditable) -> None:
    assert _listar(cliente, nuevo_token()) == 401 and repo.auditoria == []


def test_el_contexto_no_es_un_argumento_de_las_herramientas(cliente: TestClient) -> None:
    herramientas = _rpc(cliente, PASARELA, "tools/list", {}).json()["result"]["tools"]
    for h in herramientas:
        assert "ctx" not in h["inputSchema"].get("properties", {}) and "ctx" not in h["inputSchema"].get("required", [])


def test_sin_consumidor_en_la_peticion_no_se_ejecuta_ni_se_audita(repo: Auditable) -> None:
    class Peticion:
        class state:  # noqa: N801 — imita `request.state` sin el atributo de la guarda
            pass

    class Contexto:
        class request_context:  # noqa: N801
            request = Peticion()

    llamadas: list[str] = []

    def consulta(_: Any) -> dict[str, Any]:
        llamadas.append("consulta")
        return {}

    assert mcp_servidor.consumidor(Contexto()) is None  # type: ignore[arg-type]
    with pytest.raises(mcp_servidor.ToolError, match="No se pudo auditar la llamada"):
        asyncio.run(mcp_servidor._ejecutar(repo, Contexto(), "listar_reuniones", consulta))  # type: ignore[arg-type]
    assert llamadas == [] and repo.auditoria == []
