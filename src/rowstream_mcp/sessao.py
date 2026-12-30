"""Sessão do agente: um login do Supabase Auth só dele, guardado no computador do usuário.

O código de conexão gerado no painel (Agentes de IA) é o refresh token de uma sessão nova, separada
da do navegador. Ele é trocado na hora por outro (o Supabase gira o refresh token a cada uso), então
o código colado deixa de valer assim que o agente se conecta. O arquivo fica com permissão só do
usuário. Para desconectar: `rowstream-mcp sair` ou, no painel, "Desconectar agentes".
"""

from __future__ import annotations

import json
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from rowstream_mcp.config import ErroRowstream, Instalacao


def pasta() -> Path:
    if os.environ.get("ROWSTREAM_MCP_HOME"):
        return Path(os.environ["ROWSTREAM_MCP_HOME"])
    if sys.platform == "win32" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "rowstream-mcp"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "rowstream-mcp"


def arquivo(url: str) -> Path:
    u = urlsplit(url)
    nome = (u.hostname or "rowstream") + (f"_{u.port}" if u.port else "")
    return pasta() / f"{nome}.json"


def sessoes_salvas() -> list[dict]:
    p = pasta()
    if not p.exists():
        return []
    out = []
    for f in sorted(p.glob("*.json")):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return out


@contextmanager
def _trava(url: str, espera: float = 20):
    """Dois processos do agente renovando ao mesmo tempo gastariam o mesmo refresh token duas vezes
    (o Supabase entende como roubo e derruba a sessão): um de cada vez."""
    alvo = arquivo(url).with_suffix(".lock")
    alvo.parent.mkdir(parents=True, exist_ok=True)
    fim = time.monotonic() + espera
    while True:
        try:
            fd = os.open(alvo, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - alvo.stat().st_mtime > 60:  # sobra de um processo que caiu
                    alvo.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() > fim:
                raise ErroRowstream(
                    "Outra instância do rowstream-mcp está renovando a sessão. Tente de novo."
                ) from None
            time.sleep(0.2)
    try:
        yield
    finally:
        alvo.unlink(missing_ok=True)


def salvar(dados: dict) -> Path:
    destino = arquivo(dados["url"])
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".tmp")
    fd = os.open(tmp, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(dados, fh, indent=2)
    os.replace(tmp, destino)
    if sys.platform != "win32":
        os.chmod(destino, 0o600)
    return destino


def ler(url: str) -> dict | None:
    try:
        return json.loads(arquivo(url).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def apagar(url: str) -> None:
    arquivo(url).unlink(missing_ok=True)


def _auth(inst: Instalacao, grant: str, corpo: dict, transport=None) -> dict:
    with httpx.Client(timeout=30, transport=transport) as c:
        r = c.post(
            f"{inst.supabase_url}/auth/v1/token",
            params={"grant_type": grant},
            json=corpo,
            headers={"apikey": inst.anon_key},
        )
    if r.status_code >= 400:
        try:
            msg = r.json().get("error_description") or r.json().get("msg") or r.text
        except ValueError:
            msg = r.text
        if "captcha" in msg.lower():
            raise ErroRowstream(
                "Este Rowstream pede verificação anti-robô no login. Gere um código de conexão no painel "
                "(menu Agentes de IA) e rode: rowstream-mcp entrar"
            )
        if "refresh" in msg.lower() or "token" in msg.lower():
            raise ErroRowstream(
                "O código de conexão não vale mais (já foi usado, expirou ou os agentes foram desconectados). "
                "Gere outro no painel, em Agentes de IA, e rode: rowstream-mcp entrar"
            )
        raise ErroRowstream(f"O login falhou: {msg}")
    return r.json()


def _montar(inst: Instalacao, resp: dict) -> dict:
    user = resp.get("user") or {}
    return {
        "url": inst.url,
        "supabase_url": inst.supabase_url,
        "anon_key": inst.anon_key,
        "schema": inst.schema,
        "access_token": resp["access_token"],
        "refresh_token": resp["refresh_token"],
        "expires_at": resp.get("expires_at") or int(time.time()) + int(resp.get("expires_in", 3600)),
        "email": user.get("email", ""),
        "user_id": user.get("id", ""),
    }


def entrar_com_codigo(inst: Instalacao, codigo: str, transport=None) -> dict:
    with _trava(inst.url):
        dados = _montar(inst, _auth(inst, "refresh_token", {"refresh_token": codigo.strip()}, transport))
        salvar(dados)
    return dados


def entrar_com_senha(inst: Instalacao, email: str, senha: str, transport=None) -> dict:
    with _trava(inst.url):
        dados = _montar(inst, _auth(inst, "password", {"email": email, "password": senha}, transport))
        salvar(dados)
    return dados


def token_valido(url: str, transport=None) -> dict:
    """A sessão salva, com o access token renovado se faltar menos de 1 minuto para vencer."""
    dados = ler(url)
    if not dados:
        raise ErroRowstream(
            f"Nenhuma sessão para {url}. Gere um código no painel (Agentes de IA) e rode: rowstream-mcp entrar"
        )
    if dados["expires_at"] - time.time() > 60:
        return dados
    with _trava(url):
        dados = ler(url) or dados  # outro processo pode ter acabado de renovar
        if dados["expires_at"] - time.time() > 60:
            return dados
        inst = Instalacao(dados["url"], dados["supabase_url"], dados["anon_key"], dados["schema"])
        novo = _montar(inst, _auth(inst, "refresh_token", {"refresh_token": dados["refresh_token"]}, transport))
        salvar(novo)
        return novo


def sair(url: str, transport=None) -> bool:
    dados = ler(url)
    if not dados:
        return False
    try:
        with httpx.Client(timeout=15, transport=transport) as c:
            c.post(
                f"{dados['supabase_url']}/auth/v1/logout",
                params={"scope": "local"},
                headers={"apikey": dados["anon_key"], "Authorization": f"Bearer {dados['access_token']}"},
            )
    except httpx.HTTPError:
        pass  # o arquivo sai mesmo sem rede; a sessão expira sozinha no servidor
    apagar(url)
    return True
