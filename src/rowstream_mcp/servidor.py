"""As ferramentas que o agente enxerga. Leitura por padrão; as que mudam algo dizem o que mudam.

Nenhuma ferramenta devolve configuração de fonte ou destino (endereços, usuários, senhas): só nome,
conector e o resultado do último teste.
"""

from __future__ import annotations

import time
from typing import Any

import anyio
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from rowstream_mcp import __version__
from rowstream_mcp.api import Rowstream
from rowstream_mcp.config import ErroRowstream

INSTRUCOES = """Rowstream é uma plataforma de integração de dados (rowstream.com.br): conexões levam dados de
uma fonte (banco, API, arquivo, dados públicos) para um destino (lakehouse, banco, NoSQL), com
proteção de dados pessoais (LGPD) no caminho. Estas ferramentas usam o login e o papel do usuário.

Fluxo comum: organizacoes -> listar_conexoes -> ver_conexao / listar_execucoes -> ver_execucao.
Para investigar uma falha, leia o erro, as etapas e o fim do log em ver_execucao antes de sugerir
mudanças. Para rodar: executar_conexao e depois esperar_execucao. Peça confirmação ao usuário
antes de executar, cancelar ou pausar algo. Mudanças de configuração (credenciais, tabelas, agenda,
LGPD) são feitas no painel: indique o caminho em vez de inventar valores."""

LIDO = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
ACAO = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
FIM = {"ok", "falhou", "cancelada"}
MAX_LOG = 8000


def criar(cliente: Rowstream) -> MCPServer:
    s = MCPServer(
        "rowstream",
        title="Rowstream",
        version=__version__,
        instructions=INSTRUCOES,
        website_url="https://rowstream.com.br",
    )

    async def rodar(fn, *a, **k):
        try:
            return await anyio.to_thread.run_sync(lambda: fn(*a, **k))
        except ErroRowstream as exc:  # mensagem para o agente (as demais exceções ficam só no servidor)
            raise ToolError(str(exc)) from exc

    def org(organizacao_id: str | None) -> str:
        if organizacao_id:
            return organizacao_id
        orgs = cliente.select("organizacoes", select="id,nome")
        if len(orgs) == 1:
            return orgs[0]["id"]
        if not orgs:
            raise ErroRowstream("O seu usuário não faz parte de nenhuma organização.")
        nomes = ", ".join(f"{o['nome']} ({o['id']})" for o in orgs)
        raise ErroRowstream(f"Você está em mais de uma organização: informe organizacao_id. Organizações: {nomes}")

    def _organizacoes() -> list[dict]:
        orgs = cliente.select("organizacoes", select="id,nome,plano_id,status,teste_ate", order="nome")
        papeis = {
            m["organizacao_id"]: m["papel"]
            for m in cliente.select("membros", select="organizacao_id,papel", user_id=f"eq.{cliente.user_id}")
        }
        return [{**o, "papel": papeis.get(o["id"], "super_admin")} for o in orgs]

    @s.tool(annotations=LIDO)
    async def organizacoes() -> list[dict]:
        """Organizações que o usuário enxerga, com plano, situação e o papel dele em cada uma."""
        return await rodar(_organizacoes)

    def _conexoes(organizacao_id):
        o = org(organizacao_id)
        cx = cliente.select(
            "conexoes",
            organizacao_id=f"eq.{o}",
            order="nome",
            select="id,nome,ativa,agenda,proxima_execucao,fonte:fontes(nome,conector),destino:destinos(nome,conector)",
        )
        ex = cliente.select(
            "execucoes",
            organizacao_id=f"eq.{o}",
            order="criada_em.desc",
            limit="500",
            select="conexao_id,status,criada_em,finalizada_em,linhas,erro",
        )
        ultima: dict[str, dict] = {}
        for e in ex:
            ultima.setdefault(e["conexao_id"], {**e, "erro": (e.get("erro") or "")[:300]})
        return [{**c, "ultima_execucao": ultima.get(c["id"])} for c in cx]

    @s.tool(annotations=LIDO)
    async def listar_conexoes(organizacao_id: str | None = None) -> list[dict]:
        """Conexões da organização: fonte, destino, agenda (cron), se está ativa e a última execução."""
        return await rodar(_conexoes, organizacao_id)

    def _conexao(conexao_id):
        cx = cliente.select(
            "conexoes",
            id=f"eq.{conexao_id}",
            select="id,organizacao_id,nome,ativa,agenda,proxima_execucao,streams,politica_pii,excecoes_pii,"
            "fonte:fontes(id,nome,conector,ultimo_teste_ok,ultimo_teste_msg),"
            "destino:destinos(id,nome,conector,ultimo_teste_ok,ultimo_teste_msg)",
        )
        if not cx:
            raise ErroRowstream("Conexão não encontrada (ou sem acesso).")
        c = cx[0]
        c["streams"] = [
            {k: st.get(k) for k in ("name", "selected", "sync_mode", "cursor", "primary_key")}
            for st in (c.get("streams") or [])
        ]
        c["estados"] = cliente.select(
            "estados_stream", conexao_id=f"eq.{conexao_id}", select="stream,estado,atualizado_em"
        )
        c["execucoes_recentes"] = _execucoes(conexao_id, None, 5)
        return c

    @s.tool(annotations=LIDO)
    async def ver_conexao(conexao_id: str) -> dict:
        """Detalhes de uma conexão: tabelas (streams) e modo de cada uma, política de dados pessoais,
        teste da fonte e do destino, estado incremental e as 5 últimas execuções."""
        return await rodar(_conexao, conexao_id)

    def _execucoes(conexao_id, status, limite):
        p: dict[str, Any] = {
            "order": "criada_em.desc",
            "limit": str(max(1, min(int(limite), 50))),
            "select": "id,conexao_id,status,gatilho,tentativa,criada_em,iniciada_em,finalizada_em,linhas,erro",
        }
        if conexao_id:
            p["conexao_id"] = f"eq.{conexao_id}"
        if status:
            p["status"] = f"eq.{status}"
        return [{**e, "erro": (e.get("erro") or "")[:500]} for e in cliente.select("execucoes", **p)]

    @s.tool(annotations=LIDO)
    async def listar_execucoes(
        conexao_id: str | None = None, status: str | None = None, limite: int = 10
    ) -> list[dict]:
        """Execuções mais recentes (de uma conexão, ou de todas). status: pendente, executando, ok,
        falhou ou cancelada. limite: até 50."""
        return await rodar(_execucoes, conexao_id, status, limite)

    def _execucao(execucao_id, linhas_log):
        ex = cliente.select(
            "execucoes",
            id=f"eq.{execucao_id}",
            select="id,conexao_id,status,gatilho,tentativa,orquestrador,criada_em,iniciada_em,finalizada_em,"
            "linhas,erro,log,estatisticas,execucao_etapas(etapa,ordem,status,tentativa,linhas,erro,log)",
        )
        if not ex:
            raise ErroRowstream("Execução não encontrada (ou sem acesso).")
        e = ex[0]
        n = max(20, min(int(linhas_log), 1000))
        e["log"] = _cauda(e.get("log") or "", n)
        for et in e.get("execucao_etapas") or []:
            et["log"] = _cauda(et.get("log") or "", n // 2)
        e["estatisticas"] = {
            st: {k: v for k, v in (d or {}).items() if k in ("linhas", "bytes", "pii", "modo", "frescor")}
            for st, d in (e.get("estatisticas") or {}).items()
            if isinstance(d, dict)
        }
        return e

    @s.tool(annotations=LIDO)
    async def ver_execucao(execucao_id: str, linhas_log: int = 200) -> dict:
        """Uma execução por inteiro: situação, erro, etapas (ingest, refine, entrega), linhas por
        tabela, colunas com dados pessoais tratadas e o fim do log. Use para investigar falhas."""
        return await rodar(_execucao, execucao_id, linhas_log)

    @s.tool(annotations=ACAO)
    async def executar_conexao(conexao_id: str) -> dict:
        """Coloca a conexão na fila para rodar agora (consome créditos no Rowstream Cloud). Devolve o id
        da execução; acompanhe com esperar_execucao. Confirme com o usuário antes."""
        eid = await rodar(cliente.rpc, "executar_conexao", p_conexao=conexao_id)
        return {"execucao_id": eid, "proximo_passo": "esperar_execucao"}

    def _esperar(execucao_id, timeout):
        fim = time.monotonic() + max(10, min(int(timeout), 900))
        while True:
            ex = cliente.select("execucoes", id=f"eq.{execucao_id}", select="id,status,linhas,erro,finalizada_em")
            if not ex:
                raise ErroRowstream("Execução não encontrada (ou sem acesso).")
            if ex[0]["status"] in FIM or time.monotonic() > fim:
                return {**ex[0], "terminou": ex[0]["status"] in FIM}
            time.sleep(5)

    @s.tool(annotations=LIDO)
    async def esperar_execucao(execucao_id: str, timeout_segundos: int = 300) -> dict:
        """Espera a execução terminar (ok, falhou ou cancelada) por até timeout_segundos (máx. 900).
        Se o tempo acabar antes, devolve a situação atual com terminou=false."""
        return await rodar(_esperar, execucao_id, timeout_segundos)

    @s.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False))
    async def cancelar_execucao(execucao_id: str) -> dict:
        """Cancela uma execução pendente ou em andamento. Confirme com o usuário antes."""
        await rodar(cliente.rpc, "cancelar_execucao", p_execucao=execucao_id)
        return {"execucao_id": execucao_id, "cancelada": True}

    def _pausar(conexao_id, pausar):
        r = cliente.update("conexoes", {"id": f"eq.{conexao_id}"}, {"ativa": not pausar})
        if not r:
            raise ErroRowstream("Conexão não encontrada ou sem permissão para alterá-la.")
        return {"conexao_id": conexao_id, "ativa": r[0]["ativa"]}

    @s.tool(annotations=ACAO)
    async def pausar_conexao(conexao_id: str, pausar: bool = True) -> dict:
        """Pausa (pausar=true) ou retoma (pausar=false) a agenda de uma conexão. Confirme com o usuário."""
        return await rodar(_pausar, conexao_id, pausar)

    def _recursos(tabela, organizacao_id):
        return cliente.select(
            tabela,
            organizacao_id=f"eq.{org(organizacao_id)}",
            order="nome",
            select="id,nome,conector,ultimo_teste_ok,ultimo_teste_msg,ultimo_teste_em",
        )

    @s.tool(annotations=LIDO)
    async def listar_fontes(organizacao_id: str | None = None) -> list[dict]:
        """Fontes cadastradas (nome, conector e o último teste). Nunca mostra credenciais."""
        return await rodar(_recursos, "fontes", organizacao_id)

    @s.tool(annotations=LIDO)
    async def listar_destinos(organizacao_id: str | None = None) -> list[dict]:
        """Destinos cadastrados (nome, conector e o último teste). Nunca mostra credenciais."""
        return await rodar(_recursos, "destinos", organizacao_id)

    def _tarefa(tipo, alvo, timeout=180):
        tid = cliente.rpc("pedir_tarefa", p_tipo=tipo, p_alvo=alvo, p_entrada={})
        fim = time.monotonic() + timeout
        while time.monotonic() < fim:
            t = cliente.select("tarefas", id=f"eq.{tid}", select="status,resultado,erro")
            if t and t[0]["status"] in ("ok", "falhou"):
                return {
                    "ok": t[0]["status"] == "ok",
                    "resultado": t[0].get("resultado"),
                    "erro": t[0].get("erro") or "",
                }
            time.sleep(2)
        return {
            "ok": False,
            "erro": "O teste não terminou em 3 minutos (o worker pode estar parado ou a fonte não respondeu).",
        }

    @s.tool(annotations=ACAO)
    async def testar_fonte(fonte_id: str) -> dict:
        """Testa a conexão com a fonte (o worker tenta conectar com as credenciais guardadas)."""
        return await rodar(_tarefa, "testar_fonte", fonte_id)

    @s.tool(annotations=ACAO)
    async def testar_destino(destino_id: str) -> dict:
        """Testa a conexão com o destino (o worker tenta conectar com as credenciais guardadas)."""
        return await rodar(_tarefa, "testar_destino", destino_id)

    @s.tool(annotations=LIDO)
    async def creditos(organizacao_id: str | None = None) -> Any:
        """Saldo e consumo de créditos do mês (Rowstream Cloud). Na instalação própria não há cobrança."""
        return await rodar(lambda: cliente.rpc("creditos_resumo", p_org=org(organizacao_id)))

    return s


def _cauda(texto: str, linhas: int) -> str:
    partes = texto.splitlines()[-linhas:]
    out = "\n".join(partes)
    return out[-MAX_LOG:]
