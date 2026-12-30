import asyncio
import json

import httpx
import pytest

from rowstream_mcp import sessao
from rowstream_mcp.api import Rowstream
from rowstream_mcp.config import descobrir
from rowstream_mcp.servidor import criar


@pytest.fixture
def servidor(falso):
    t = httpx.MockTransport(falso)
    inst = descobrir("https://rowstream.com.br", transport=t)
    sessao.entrar_com_codigo(inst, "codigo-do-painel", transport=t)
    falso.tabelas = {
        "organizacoes": [{"id": "o1", "nome": "Padaria", "plano_id": "inicial", "status": "ativa", "teste_ate": None}],
        "membros": [{"organizacao_id": "o1", "papel": "admin", "user_id": "u1"}],
        "conexoes": [
            {
                "id": "c1",
                "organizacao_id": "o1",
                "nome": "ERP",
                "ativa": True,
                "agenda": "0 * * * *",
                "streams": [
                    {
                        "name": "pedidos",
                        "selected": True,
                        "sync_mode": "incremental",
                        "cursor": "atualizado",
                        "primary_key": ["id"],
                        "schema_interno": "x",
                    }
                ],
            }
        ],
        "execucoes": [
            {
                "id": "e1",
                "conexao_id": "c1",
                "organizacao_id": "o1",
                "status": "falhou",
                "erro": "senha errada",
                "log": "\n".join(f"linha {i}" for i in range(500)),
                "estatisticas": {"pedidos": {"linhas": 3, "estado": {"cursor": 1}}},
            }
        ],
        "fontes": [{"id": "f1", "organizacao_id": "o1", "nome": "ERP", "conector": "postgres"}],
    }
    falso.rpcs = {"executar_conexao": "e2"}
    return criar(Rowstream(inst.url, transport=t)), falso


def chamar(s, nome, **args):
    r = asyncio.run(s.call_tool(nome, args))
    assert not r.is_error, r.content
    return json.loads(r.content[0].text) if len(r.content) == 1 else [json.loads(c.text) for c in r.content]


def test_ferramentas_listadas(servidor):
    s, _ = servidor
    nomes = {t.name for t in asyncio.run(s.list_tools())}
    assert {
        "organizacoes",
        "listar_conexoes",
        "ver_execucao",
        "executar_conexao",
        "esperar_execucao",
        "testar_fonte",
        "pausar_conexao",
        "creditos",
    } <= nomes
    leitura = {t.name for t in asyncio.run(s.list_tools()) if t.annotations and t.annotations.read_only_hint}
    assert "executar_conexao" not in leitura and "ver_execucao" in leitura


def test_le_com_o_token_do_usuario_e_o_schema(servidor):
    s, falso = servidor
    orgs = chamar(s, "organizacoes")
    assert orgs[0]["papel"] == "admin" if isinstance(orgs, list) else orgs["papel"] == "admin"
    pedido = [r for r in falso.pedidos if r.url.path == "/rest/v1/organizacoes"][-1]
    assert (
        pedido.headers["authorization"] == "Bearer access-1" and pedido.headers["accept-profile"] == "rowstream_cloud"
    )


def test_conexao_sem_campos_internos_e_execucao_com_cauda_do_log(servidor):
    s, _ = servidor
    c = chamar(s, "ver_conexao", conexao_id="c1")
    assert c["streams"] == [
        {"name": "pedidos", "selected": True, "sync_mode": "incremental", "cursor": "atualizado", "primary_key": ["id"]}
    ]
    e = chamar(s, "ver_execucao", execucao_id="e1", linhas_log=50)
    assert e["log"].splitlines()[-1] == "linha 499" and len(e["log"].splitlines()) == 50
    assert e["estatisticas"] == {"pedidos": {"linhas": 3}}  # o estado interno não vai


def test_executar_e_pausar(servidor):
    s, falso = servidor
    assert chamar(s, "executar_conexao", conexao_id="c1")["execucao_id"] == "e2"
    assert chamar(s, "pausar_conexao", conexao_id="c1", pausar=True) == {"conexao_id": "c1", "ativa": False}
    patch = [r for r in falso.pedidos if r.method == "PATCH"][-1]
    assert json.loads(patch.content) == {"ativa": False} and patch.url.params["id"] == "eq.c1"


def test_erro_volta_como_mensagem(servidor):
    from mcp.server.mcpserver.exceptions import ToolError

    s, _ = servidor
    with pytest.raises(ToolError, match="não encontrada"):  # no protocolo, vira resultado com is_error
        asyncio.run(s.call_tool("ver_execucao", {"execucao_id": "nao-existe"}))
