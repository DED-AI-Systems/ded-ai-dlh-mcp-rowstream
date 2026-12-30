"""rowstream-mcp: o servidor MCP (padrão) e os comandos para conectar e desconectar.

  rowstream-mcp                      servidor MCP via stdio (o que Claude, Cursor etc. chamam)
  rowstream-mcp entrar [--url URL]   cola o código de conexão gerado no painel (Agentes de IA)
  rowstream-mcp entrar --email EMAIL instalação própria sem anti-robô: entra com e-mail e senha
  rowstream-mcp status | sair
O endereço vem de --url, da variável ROWSTREAM_URL ou da única sessão salva; o padrão é o
Rowstream Cloud (https://rowstream.com.br).
"""

from __future__ import annotations

import argparse
import getpass
import logging
import sys
import time

from rowstream_mcp import __version__, sessao
from rowstream_mcp.config import ErroRowstream, descobrir, normalizar


def _url(arg: str | None) -> str:
    import os

    if arg or os.environ.get("ROWSTREAM_URL"):
        return normalizar(arg)
    salvas = sessao.sessoes_salvas()
    return salvas[0]["url"] if len(salvas) == 1 else normalizar(None)


def entrar(a) -> int:
    url = normalizar(a.url)
    inst = descobrir(url)
    if a.email:
        senha = getpass.getpass(f"Senha de {a.email} em {url}: ")
        d = sessao.entrar_com_senha(inst, a.email, senha)
    else:
        print(f"No painel de {url}, abra Agentes de IA e gere um código de conexão.", file=sys.stderr)
        codigo = a.codigo or getpass.getpass("Cole o código (não aparece na tela): ")
        d = sessao.entrar_com_codigo(inst, codigo)
    print(f"Conectado como {d['email'] or d['user_id']} em {url}. Sessão em {sessao.arquivo(url)}")
    return 0


def status(a) -> int:
    url = _url(a.url)
    d = sessao.ler(url)
    if not d:
        print(f"Sem sessão para {url}. Rode: rowstream-mcp entrar --url {url}")
        return 1
    try:
        d = sessao.token_valido(url)
    except ErroRowstream as exc:
        print(str(exc))
        return 1
    print(
        f"{url}: conectado como {d['email'] or d['user_id']} (token válido por {int(d['expires_at'] - time.time())} s)"
    )
    return 0


def sair(a) -> int:
    url = _url(a.url)
    print("Sessão encerrada." if sessao.sair(url) else f"Não havia sessão para {url}.")
    return 0


def servir(a) -> int:
    # stdout é do protocolo MCP: log só no stderr.
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    from rowstream_mcp.api import Rowstream
    from rowstream_mcp.servidor import criar

    url = _url(getattr(a, "url", None))
    if not sessao.ler(url):
        print(
            f"rowstream-mcp: sem sessão para {url}. Rode no terminal: rowstream-mcp entrar --url {url}", file=sys.stderr
        )
        return 1
    criar(Rowstream(url)).run("stdio")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="rowstream-mcp", description="Servidor MCP do Rowstream")
    p.add_argument("--version", action="version", version=f"rowstream-mcp {__version__}")
    p.add_argument(
        "--url", dest="url_global", help="endereço do painel (padrão: ROWSTREAM_URL ou https://rowstream.com.br)"
    )
    sub = p.add_subparsers(dest="comando")
    e = sub.add_parser("entrar", help="conectar com o código do painel (ou e-mail e senha)")
    e.add_argument("--url")
    e.add_argument("--email", help="entrar com e-mail e senha (instalação própria sem anti-robô)")
    e.add_argument("--codigo", help=argparse.SUPPRESS)  # para scripts; o normal é colar quando pedir
    for nome, ajuda in (
        ("status", "mostra a sessão salva"),
        ("sair", "desconecta e apaga a sessão"),
        ("servir", "servidor MCP via stdio (o padrão)"),
    ):
        sub.add_parser(nome, help=ajuda).add_argument("--url")
    a = p.parse_args(argv)
    a.url = getattr(a, "url", None) or a.url_global
    try:
        return {"entrar": entrar, "status": status, "sair": sair}.get(a.comando, servir)(a)
    except ErroRowstream as exc:
        print(f"rowstream-mcp: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
