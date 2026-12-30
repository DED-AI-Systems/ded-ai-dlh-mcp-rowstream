"""Onde está o Rowstream: o endereço do painel basta, o resto é descoberto.

- Rowstream Cloud e instalações novas publicam /.well-known/rowstream.json com o endereço da API,
  a chave pública (anon/publishable: quem protege os dados é o RLS do banco) e o schema.
- Instalações próprias mais antigas: a chave vem do /config.js do painel, e a API fica no mesmo
  endereço (o nginx do Community faz o proxy de /auth/v1 e /rest/v1).
Variáveis de ambiente sobrepõem a descoberta: ROWSTREAM_SUPABASE_URL, ROWSTREAM_ANON_KEY, ROWSTREAM_SCHEMA.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

import httpx

PADRAO = "https://rowstream.com.br"


class ErroRowstream(Exception):
    """Erro com mensagem pronta para mostrar ao usuário (ou ao agente)."""


@dataclass(frozen=True)
class Instalacao:
    url: str  # endereço do painel
    supabase_url: str  # endereço da API (auth e rest)
    anon_key: str
    schema: str


def normalizar(url: str | None) -> str:
    url = (url or os.environ.get("ROWSTREAM_URL") or PADRAO).strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url


def descobrir(url: str | None = None, *, transport: httpx.BaseTransport | None = None) -> Instalacao:
    url = normalizar(url)
    env_url, env_key = os.environ.get("ROWSTREAM_SUPABASE_URL"), os.environ.get("ROWSTREAM_ANON_KEY")
    env_schema = os.environ.get("ROWSTREAM_SCHEMA")
    if env_url and env_key:
        return Instalacao(url, env_url.rstrip("/"), env_key, env_schema or "rowstream_cloud")
    dados: dict = {}
    try:
        with httpx.Client(timeout=15, follow_redirects=True, transport=transport) as c:
            r = c.get(f"{url}/.well-known/rowstream.json")
            if r.status_code == 200 and "json" in r.headers.get("content-type", ""):
                dados = r.json()
            else:
                js = c.get(f"{url}/config.js")
                m = re.search(r'anonKey:\s*"([^"]+)"', js.text) if js.status_code == 200 else None
                if m:
                    dados = {"anonKey": m.group(1), "schema": "rowstream"}
    except httpx.HTTPError as exc:
        raise ErroRowstream(f"Não consegui falar com {url}: {exc}") from exc
    chave = env_key or dados.get("anonKey")
    if not chave:
        raise ErroRowstream(
            f"{url} não parece ser um Rowstream (não achei /.well-known/rowstream.json nem /config.js). "
            "Confira o endereço do painel."
        )
    api = (env_url or dados.get("supabaseUrl") or url).rstrip("/")
    return Instalacao(url, api, chave, env_schema or dados.get("schema") or "rowstream_cloud")
