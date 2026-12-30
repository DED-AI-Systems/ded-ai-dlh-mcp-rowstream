import json
import time

import httpx
import pytest


@pytest.fixture(autouse=True)
def _pasta(tmp_path, monkeypatch):
    monkeypatch.setenv("ROWSTREAM_MCP_HOME", str(tmp_path / "home"))
    for v in ("ROWSTREAM_URL", "ROWSTREAM_SUPABASE_URL", "ROWSTREAM_ANON_KEY", "ROWSTREAM_SCHEMA"):
        monkeypatch.delenv(v, raising=False)


class Falso:
    """Servidor de mentira: GoTrue + PostgREST, com o que cada pedido mandou."""

    def __init__(self):
        self.pedidos: list[httpx.Request] = []
        self.refresh_validos = {"codigo-do-painel"}
        self.n = 0
        self.tabelas: dict[str, list[dict]] = {}
        self.rpcs: dict[str, object] = {}

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.pedidos.append(req)
        p = req.url.path
        if p == "/.well-known/rowstream.json":
            return httpx.Response(
                200, json={"supabaseUrl": "https://api.exemplo.com", "anonKey": "anon-123", "schema": "rowstream_cloud"}
            )
        if p == "/auth/v1/token":
            corpo = json.loads(req.content)
            if req.url.params["grant_type"] == "refresh_token":
                if corpo["refresh_token"] not in self.refresh_validos:
                    return httpx.Response(400, json={"error_description": "Invalid Refresh Token: Already Used"})
                self.refresh_validos.discard(corpo["refresh_token"])
            self.n += 1
            novo = f"refresh-{self.n}"
            self.refresh_validos.add(novo)
            return httpx.Response(
                200,
                json={
                    "access_token": f"access-{self.n}",
                    "refresh_token": novo,
                    "expires_in": 3600,
                    "expires_at": int(time.time()) + 3600,
                    "user": {"id": "u1", "email": "ana@empresa.com.br"},
                },
            )
        if p == "/auth/v1/logout":
            return httpx.Response(204)
        if p.startswith("/rest/v1/rpc/"):
            return httpx.Response(200, json=self.rpcs.get(p.rsplit("/", 1)[1]))
        if p.startswith("/rest/v1/"):
            tabela = p.rsplit("/", 1)[1]
            linhas = self.tabelas.get(tabela, [])
            for k, v in req.url.params.items():
                if v.startswith("eq."):
                    linhas = [r for r in linhas if str(r.get(k)) == v[3:]]
            if req.method == "PATCH":
                linhas = [{**r, **json.loads(req.content)} for r in linhas]
            return httpx.Response(200, json=linhas)
        return httpx.Response(404)


@pytest.fixture
def falso():
    return Falso()
