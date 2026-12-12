# Atlas Trading — reconstrução 0.1.1

**Pacote reconstruído em 30/11/2026 a partir do código registrado na conversa.** A pasta original e o commit `fdbdb33` não foram recuperados. Este ZIP contém código-fonte novo, com a fundação funcional reconstituída e verificações próprias; não é uma cópia exata daquele commit nem a plataforma completa de sete fases.

FastAPI + PostgreSQL + Next.js/React/TypeScript/Tailwind, com TanStack Query e Radix. A jornada padrão continua em simulação: USD 100.000 fictícios e `SYNTH-ETF` a USD 100, sem taxa. Uma compra de quantidade 1 preenchida deixa o caixa em USD 99.900; quantidade 2 deixa USD 99.800. Instrumentos não sintéticos levam taxa taker e 5 bps de slippage. Não há promessa de rentabilidade.

## Instalação

Requisitos: Python 3.12+, [uv](https://docs.astral.sh/uv/getting-started/installation/), Node 24/npm e Docker Compose. Extraia o ZIP e abra um terminal na pasta `atlas-trading`.

```bash
uv sync --project backend --frozen
uv run --project backend python scripts/init-local.py
npm ci --prefix web
```

O script cria `backend/.env` com uma chave Fernet aleatória. O ZIP não contém `.env`, tokens, senhas de usuários, dados de teste nem dependências instaladas.

## Executar a aplicação no host (rota de verificação desta entrega)

Inicie o banco e aplique as migrations:

```bash
docker compose up postgres -d
cd backend
uv run alembic upgrade head
uv run uvicorn app.main:app --host 127.0.0.1 --port 8100 --no-proxy-headers
```

Em outro terminal, na pasta `backend`:

```bash
uv run python -m app.worker
```

Em um terceiro terminal, na raiz do projeto:

```bash
npm run dev --prefix web
```

Abra **http://localhost:3000**. Swagger: http://localhost:8100/api/docs. Use localhost como origem; se trocar para 127.0.0.1, ajuste `WEB_ORIGIN` em `backend/.env` e reinicie a API. O frontend usa `/api` e encaminha para http://127.0.0.1:8100. `API_INTERNAL_URL` pode alterar o destino, mas precisa ser informado antes de iniciar o dev/build.

Cadastro → verificação local de e-mail → login → perfil do investidor → criar agente → preparar → monitorar → simular ordem. `POST /api/agents` só aceita modo SIMULATION. A troca para PAPER ou LIVE é `POST /api/agents/{id}/mode`. Sinais autônomos, ingestão de mercado e o worker de pesquisa ficam desligados por padrão.

Para consultar o token do transporte de desenvolvimento, execute na raiz:

```bash
uv run --project backend python scripts/show-mail.py
```

SMTP não está conectado. Não há endpoint público para ler esses arquivos. Tokens expiram em 30 minutos e só funcionam uma vez. Ao confirmar MFA, as sessões são revogadas; aguarde o próximo código TOTP para entrar novamente. `POST /api/auth/mfa/recover` desliga o MFA com um código de recuperação ainda não usado.

## Docker completo

```bash
docker compose up --build -d
```

O Compose fornecido inicia migrations, API, worker e web após o banco ficar saudável. O **build completo dos containers não foi verificado nesta reconstrução**. A validação funcional usa banco em Docker e aplicação no host. Em redes corporativas, downloads de dependências dentro do Docker podem exigir a CA confiável do proxy. Não desative TLS. A senha PostgreSQL `atlas_local` é exclusivamente de desenvolvimento, e as portas são expostas apenas no loopback.

No Compose, consulte e-mails com:

```bash
docker compose exec api python -c 'from pathlib import Path; [print(p.read_text()) for p in Path("var/mail").glob("*.json")]'
```

## Testes

Crie um banco separado. O runner recusa nomes sem o sufixo `_test` e limpa somente esse banco:

```bash
docker compose exec postgres createdb -U atlas atlas_test
cd backend
uv run pytest -q
uv run ruff check app tests migrations
uv run ruff format --check app tests migrations
uv run mypy app
uv run alembic check
```

Na raiz:

```bash
npm run typecheck --prefix web
npm run build --prefix web
npm audit --prefix web --omit=dev --audit-level=high
```

E2E: mantenha API, web e worker ativos. Use `npx playwright install chromium` na pasta web ou defina `CHROMIUM_PATH` para seu Chromium. Execute `npm run test:e2e` em `web`. O teste cadastra uma conta exclusiva e lê somente o e-mail local dessa conta.

## Escopo

- SIMULAÇÃO: ledger local, `SYNTH-ETF` a 100 sem taxa, kill switch, risco e auditoria. O worker só preenche ordens SIMULATION.
- PESQUISA: ciclo com backtest (walk-forward, regime, Monte Carlo, perturbação e penalidade por tentativas). O LLM só entra se houver transporte ou `LLM_API_KEY`. Um experimento aprovado grava uma versão nova da estratégia; a versão anterior não é alterada.
- PAPER: despacho por `BrokerAdapter`, com caixa separado do caixa de simulação. Os testes usam um adapter falso. O código não chama a rede da Binance.
- LIVE: a flag `live_trading_enabled` continua falsa. Promoção automática para no máximo `candidate`. LIVE exige aprovação humana, 30 dias e 30 fills paper daquela estratégia, e slippage dentro da tolerância. Alpaca e IBKR montam o pedido e não enviam sem cliente real. MetaTrader 5 só roda no Windows.
- SANDBOX: limite de CPU e de memória no processo filho, mais um stub de socket. Isso não isola a rede do host.
- PENDENTE: RLS/RBAC, consentimentos, conformidade, mobile, billing, produção e a divisão da interface. O Playwright desta jornada não foi executado nesta rodada.

`ENVIRONMENT` de produção continua rejeitado. Não existe um botão que converta a simulação em conta real.

## Repositório e clonagem

Repositório de destino: https://github.com/NexusAchitect/Atlas-Trading-Agents

Para baixar no seu PC, com acesso autorizado ao repositório:

```bash
git clone https://github.com/NexusAchitect/Atlas-Trading-Agents.git
cd Atlas-Trading-Agents
```

A licença inicial do repositório foi preservada. Esta entrega é a reconstrução 0.1.1, não o commit original fdbdb33. Credenciais, .env, banco, e-mails, caches e dependências instaladas ficam fora do Git. A visibilidade atual do repositório é privada e foi mantida.

[Arquitetura](docs/ARCHITECTURE.md) · [Progresso](docs/PROGRESS.md) · [Testes](docs/TESTING.md) · [Roadmap](docs/ROADMAP.md) · [Decisões](docs/DECISIONS.md) · [Integrações](docs/INTEGRATIONS.md) · [Riscos](docs/RISKS.md)
