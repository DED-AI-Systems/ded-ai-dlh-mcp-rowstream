# Rowstream MCP

Servidor [MCP](https://modelcontextprotocol.io) do [Rowstream](https://rowstream.com.br). Com ele,
agentes de IA como Claude, ChatGPT e Cursor acompanham, rodam e investigam as suas integrações de
dados. O agente usa **o seu login e o seu papel**, as mesmas permissões do painel, e nunca vê as
senhas das fontes e dos destinos.

Funciona com o **Rowstream Cloud** e com a instalação própria (**Community** ou com licença).

## O que o agente consegue fazer

| Ferramenta | O que faz |
|---|---|
| `organizacoes` | Organizações que você enxerga, com plano, situação e o seu papel |
| `listar_conexoes` | Conexões com fonte, destino, agenda, se está ativa e a última execução |
| `ver_conexao` | Tabelas e modo de cada uma, política de dados pessoais, testes e estado incremental |
| `listar_execucoes` | Execuções recentes, de uma conexão ou de todas |
| `ver_execucao` | Erro, etapas, linhas por tabela, colunas com dados pessoais tratadas e o fim do log |
| `executar_conexao` | Roda uma conexão agora (consome créditos no Cloud) |
| `esperar_execucao` | Espera a execução terminar |
| `cancelar_execucao` | Cancela uma execução |
| `pausar_conexao` | Pausa ou retoma a agenda de uma conexão |
| `listar_fontes`, `listar_destinos` | Nome, conector e o último teste, sem credenciais |
| `testar_fonte`, `testar_destino` | O worker testa a conexão com as credenciais guardadas |
| `creditos` | Saldo e consumo de créditos do mês |

Exemplos de pedido: *"Por que a conexão do ERP falhou hoje?"*, *"Quais conexões estão sem rodar
há mais de um dia?"*, *"Roda a conexão de vendas e me avisa quando terminar."*

O que muda configuração (credenciais, tabelas, agenda, LGPD) continua no painel: o agente indica o
caminho em vez de inventar valores.

## Instalar

Precisa de Python 3.11 ou mais novo.

```bash
pipx install git+https://github.com/DED-AI-Systems/ded-ai-dlh-mcp-rowstream
# ou
uv tool install git+https://github.com/DED-AI-Systems/ded-ai-dlh-mcp-rowstream
```

## Conectar à sua conta

1. No painel do Rowstream, abra **Agentes de IA** e clique em **Gerar código de conexão**.
2. No terminal, rode e cole o código quando pedir (ele não aparece na tela):

```bash
rowstream-mcp entrar                                   # Rowstream Cloud
rowstream-mcp entrar --url http://seu-servidor:8080    # instalação própria
```

O código vale uma vez: o `rowstream-mcp` troca por uma sessão só dele, guardada no seu computador
(`~/.config/rowstream-mcp/`, ou `%APPDATA%\rowstream-mcp` no Windows) com permissão só do seu
usuário. Na instalação própria sem verificação anti-robô, também dá para entrar com
`rowstream-mcp entrar --url ... --email voce@empresa.com.br`.

`rowstream-mcp status` mostra a sessão; `rowstream-mcp sair` desconecta.

## Configurar o agente

**Claude Code**

```bash
claude mcp add rowstream -- rowstream-mcp
```

**Claude Desktop** (`claude_desktop_config.json`), **Cursor** (`.cursor/mcp.json`) e outros:

```json
{
  "mcpServers": {
    "rowstream": { "command": "rowstream-mcp" }
  }
}
```

Na instalação própria, informe o endereço:
`{ "command": "rowstream-mcp", "args": ["--url", "http://seu-servidor:8080"] }`.

## Segurança

- Cada chamada usa o seu token: o banco aplica as mesmas regras de acesso (RLS) e papéis do painel.
  Um QA continua sem poder executar; um desenvolvedor não vê outra organização.
- Nenhuma ferramenta devolve configuração de fonte ou destino.
- As ferramentas que mudam algo (`executar_conexao`, `cancelar_execucao`, `pausar_conexao`,
  `testar_*`) são marcadas como ação: o cliente MCP pede a sua confirmação.
- Para cortar o acesso de todos os agentes: no painel, **Agentes de IA → Desconectar agentes**.
  Isso encerra as outras sessões da sua conta, inclusive as dos agentes.

## Desenvolver

```bash
pip install -e ".[dev]"
ruff check . && ruff format --check . && pytest -q
```

## Licença

Elastic License 2.0 (ELv2), a mesma do Rowstream Community. Veja [LICENSE](LICENSE).
