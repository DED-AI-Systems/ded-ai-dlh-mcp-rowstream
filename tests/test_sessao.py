import os
import stat
import sys

import httpx
import pytest

from rowstream_mcp import sessao
from rowstream_mcp.config import ErroRowstream, descobrir


def test_descoberta_pelo_well_known(falso):
    inst = descobrir("rowstream.com.br", transport=httpx.MockTransport(falso))
    assert (inst.url, inst.supabase_url, inst.anon_key, inst.schema) == (
        "https://rowstream.com.br",
        "https://api.exemplo.com",
        "anon-123",
        "rowstream_cloud",
    )


def test_descoberta_pelo_config_js_da_instalacao_propria():
    def resp(req):
        if req.url.path == "/config.js":
            return httpx.Response(
                200, text='window.__HUB_CONFIG__ = { propria: true, anonKey: "chave-xyz", versao: "1.9.1" }'
            )
        return httpx.Response(404, text="nada")

    inst = descobrir("http://servidor:8080", transport=httpx.MockTransport(resp))
    assert (inst.supabase_url, inst.anon_key, inst.schema) == ("http://servidor:8080", "chave-xyz", "rowstream")


def test_endereco_que_nao_e_rowstream():
    with pytest.raises(ErroRowstream, match="não parece ser um Rowstream"):
        descobrir("https://exemplo.com", transport=httpx.MockTransport(lambda r: httpx.Response(404)))


def test_codigo_vale_uma_vez_e_o_token_gira(falso):
    t = httpx.MockTransport(falso)
    inst = descobrir("https://rowstream.com.br", transport=t)
    d = sessao.entrar_com_codigo(inst, "  codigo-do-painel \n", transport=t)
    assert d["refresh_token"] == "refresh-1" and d["email"] == "ana@empresa.com.br"
    assert "codigo-do-painel" not in falso.refresh_validos  # o código colado já não serve
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(sessao.arquivo(inst.url)).st_mode) == 0o600
    # Perto de vencer: renova, salva o refresh novo e nunca reaproveita o antigo.
    d["expires_at"] = 0
    sessao.salvar(d)
    novo = sessao.token_valido(inst.url, transport=t)
    assert novo["access_token"] == "access-2" and sessao.ler(inst.url)["refresh_token"] == "refresh-2"
    with pytest.raises(ErroRowstream, match="não vale mais"):
        sessao.entrar_com_codigo(inst, "codigo-do-painel", transport=t)


def test_sair_apaga_a_sessao(falso):
    t = httpx.MockTransport(falso)
    inst = descobrir("https://rowstream.com.br", transport=t)
    sessao.entrar_com_codigo(inst, "codigo-do-painel", transport=t)
    assert sessao.sair(inst.url, transport=t) and sessao.ler(inst.url) is None
    assert any(r.url.path == "/auth/v1/logout" for r in falso.pedidos)
