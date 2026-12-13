# Atlas Trading — reconstrução 0.1.1

**Pacote reconstruído em 30/11/2026 a partir do código registrado na conversa.** A pasta original e o commit `fdbdb33` não foram recuperados. Este ZIP contém código-fonte novo, com a fundação funcional reconstituída e verificações próprias; não é uma cópia exata daquele commit nem a plataforma completa de sete fases.

FastAPI + PostgreSQL + Next.js/React/TypeScript/Tailwind, com TanStack Query e Radix. A jornada padrão continua em simulação: USD 100.000 fictícios e `SYNTH-ETF` a USD 100, sem taxa. Uma compra de quantidade 1 preenchida deixa o caixa em USD 99.900; quantidade 2 deixa USD 99.800. Instrumentos não sintéticos levam taxa taker e 5 bps de slippage. Não há promessa de rentabilidade.

## Instalação

Requisitos: Python 3.12+, [uv](https://docs.astral.sh/uv/getting-started/installation/), Node 24/npm e Docker Compose. Os testes do backend e a pesquisa com código gerado também precisam do pacote `bubblewrap` (veja "Pesquisa autônoma"). Extraia o ZIP e abra um terminal na pasta `atlas-trading`.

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

### Pesquisa autônoma (opcional)

Variáveis em `backend/.env`, todas com a pesquisa desligada por padrão:

| Variável | Padrão | Efeito |
|---|---|---|
| `RESEARCH_WORKER` | `false` | Liga o produtor e o consumidor de experimentos no worker. |
| `LLM_API_KEY` | vazio | Sem chave não há gerador nem auditor; `POST /api/research/propose` devolve 409. |
| `LLM_BASE_URL`, `LLM_MODEL` | `https://api.openai.com/v1`, `gpt-4o-mini` | Provedor compatível com `/chat/completions`. |
| `LLM_DAILY_USD` | `2` | Teto diário de gasto por tenant. Atingido o teto, nenhuma chamada sai. |
| `RESEARCH_INTERVAL_MINUTES` | `60` | Intervalo mínimo entre propostas do gerador para o mesmo tenant. |

O worker só pede proposta para instrumento com pelo menos 647 candles completos em um timeframe, que é o mínimo para a política de aprovação (100 operações na última janela) poder passar.

Código de estratégia que não é o embutido só roda dentro do [bubblewrap](https://github.com/containers/bubblewrap). Instale o pacote `bubblewrap` no host (`sudo apt install bubblewrap`) e confira:

```bash
bwrap --unshare-all --ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib64 /lib64 /usr/bin/true && echo ok
```

Se o comando falhar, a pesquisa com código gerado falha fechado (`isolation unavailable`) e a simulação continua igual. No Docker Compose o isolamento não fica disponível com as opções padrão; use a aplicação no host para a pesquisa autônoma. Detalhes em [Riscos](docs/RISKS.md).

### Paper na testnet da Binance (opcional)

Um agente em PAPER envia ordens limite para a testnet spot da Binance pelo `CcxtBroker`. Salve a chave e o segredo **da testnet** em `POST /api/brokers/credentials` (modo `PAPER`, venue `binance`) e troque o agente para PAPER em `POST /api/agents/{id}/mode`. O worker envia, acompanha até um estado final, reconcilia, revisa os trades fechados e mede o desvio. LIVE continua sem enviar nada.

| Variável | Padrão | Efeito |
|---|---|---|
| `ORDER_TTL_SECONDS` | `300` | Ordem PAPER sem estado final depois desse tempo é cancelada na corretora e, confirmado o cancelamento, vira `EXPIRED`. |
| `PAPER_POLL_SECONDS` | `5` | Intervalo entre consultas à corretora sobre ordens abertas e entre novas tentativas de um envio sem resposta. Ordem nova sai na passada seguinte do worker. |
| `RECONCILE_INTERVAL_SECONDS` | `60` | Intervalo entre reconciliações de saldo, posições e ordens abertas. |

Para conferir o caminho real com as suas chaves de testnet, na pasta `backend`:

```bash
BINANCE_TESTNET_KEY=... BINANCE_TESTNET_SECRET=... PYTHONPATH=. uv run python ../scripts/verify-testnet.py
```

O script usa o mesmo `CcxtBroker` do worker, recusa-se a continuar se o modo sandbox não estiver ativo, envia uma ordem longe do mercado, confirma `SUBMITTED`, cancela e confirma; depois envia uma ordem pequena que executa, confirma `FILLED` e mostra taxa e saldo. Sai com código diferente de zero em qualquer falha. `VERIFY_SYMBOL` troca o par (padrão `BTC/USDT`). **Esse script não foi executado nesta entrega** (não havia chaves): o caminho PAPER foi verificado só contra uma Binance emulada dentro do cliente ccxt real, sem rede.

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
- PESQUISA: ciclo com backtest (walk-forward, regime, Monte Carlo, perturbação e penalidade por tentativas). O LLM só entra se houver transporte ou `LLM_API_KEY`: o gerador propõe hipótese e código em JSON validado e o auditor devolve um veredito estruturado. Com `RESEARCH_WORKER=true` o worker propõe, audita, testa e publica sozinho. Um experimento aprovado grava uma versão nova da estratégia, sempre `simulation_only`; a versão anterior não é alterada.
- PAPER: ordens limite na testnet spot da Binance pelo `CcxtBroker`, com caixa separado do caixa de simulação. Cada ordem é acompanhada até `FILLED`, `CANCELLED`, `EXPIRED` ou `REJECTED`; o fill entra pela diferença, com a taxa real. O livro local é reconciliado com saldo, posições e ordens da corretora, e o desvio só rebaixa a estratégia do próprio agente depois de 10 trades fechados. Os testes põem uma Binance emulada dentro do cliente ccxt real; nenhuma chamada foi feita à rede da Binance nesta entrega.
- LIVE: a flag `live_trading_enabled` continua falsa. Promoção automática para no máximo `candidate`. LIVE exige aprovação humana, 30 dias e 30 fills paper daquela estratégia, e slippage dentro da tolerância. Alpaca e IBKR montam o pedido e não enviam sem cliente real. MetaTrader 5 só roda no Windows.
- SANDBOX: código de estratégia não embutido roda dentro do `bwrap`, sem rede e sem acesso ao home ou ao repositório, com limite de CPU e de memória. Sem `bwrap` utilizável ele falha fechado. Não é barreira contra exploit de kernel; veja [Riscos](docs/RISKS.md).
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
