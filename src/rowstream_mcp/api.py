"""Cliente da API do Rowstream (PostgREST do Supabase) com o login do usuário.

Cada chamada usa o access token do próprio usuário: o banco aplica as mesmas regras de acesso (RLS)
e os mesmos papéis do painel. O agente nunca vê senha de fonte ou destino: elas ficam no cofre.
"""

from __future__ import annotations

from typing import Any

import httpx

from rowstream_mcp import sessao
from rowstream_mcp.config import ErroRowstream


class Rowstream:
    def __init__(self, url: str, *, transport: httpx.BaseTransport | None = None):
        self.url = url
        self.transport = transport
        self._dados: dict | None = None

    @property
    def dados(self) -> dict:
        self._dados = sessao.token_valido(self.url, transport=self.transport)
        return self._dados

    @property
    def user_id(self) -> str:
        return self.dados.get("user_id", "")

    def _pedido(self, metodo: str, caminho: str, *, params=None, json=None, prefer: str | None = None) -> Any:
        for tentativa in (1, 2):
            d = self.dados
            headers = {
                "apikey": d["anon_key"],
                "Authorization": f"Bearer {d['access_token']}",
                "Accept-Profile": d["schema"],
                "Content-Profile": d["schema"],
            }
            if prefer:
                headers["Prefer"] = prefer
            with httpx.Client(timeout=60, transport=self.transport) as c:
                r = c.request(
                    metodo, f"{d['supabase_url']}/rest/v1/{caminho}", params=params, json=json, headers=headers
                )
            if r.status_code == 401 and tentativa == 1:
                d["expires_at"] = 0  # força a renovação e tenta de novo uma vez
                sessao.salvar(d)
                continue
            if r.status_code >= 400:
                raise ErroRowstream(_mensagem(r))
            return r.json() if r.content else None
        raise ErroRowstream("Sessão recusada pelo servidor. Gere outro código no painel e rode: rowstream-mcp entrar")

    def select(self, tabela: str, **params) -> list[dict]:
        return self._pedido("GET", tabela, params=params) or []

    def update(self, tabela: str, filtro: dict, valores: dict) -> list[dict]:
        return self._pedido("PATCH", tabela, params=filtro, json=valores, prefer="return=representation") or []

    def rpc(self, funcao: str, **args) -> Any:
        return self._pedido("POST", f"rpc/{funcao}", json=args)


def _mensagem(r: httpx.Response) -> str:
    try:
        corpo = r.json()
    except ValueError:
        return f"Erro {r.status_code} da API do Rowstream."
    msg = corpo.get("message") or corpo.get("msg") or str(corpo)
    if "row-level security" in msg or "permission denied" in msg:
        return "Sem permissão para esta ação com o seu papel nesta organização."
    if "JWT expired" in msg:
        return "Sessão expirada. Rode: rowstream-mcp entrar"
    return msg
