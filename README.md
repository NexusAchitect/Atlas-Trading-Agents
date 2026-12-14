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

Se o comando falhar, a pesquisa com código gerado falha fechado (`isolation unavailable`) e a simulação continua igual. No Docker Compose o isolamento não fica disponível com as opções padrão; use a aplicação no host ou o Podman rootless (seção "Podman sem Compose"), onde o `bwrap` funciona dentro do contêiner com a rede bloqueada. Detalhes em [Riscos](docs/RISKS.md).

### Paper na testnet da Binance (opcional)

Um agente em PAPER envia ordens limite para a testnet spot da Binance pelo `CcxtBroker`. Salve a chave e o segredo **da testnet** em `POST /api/brokers/credentials` (modo `PAPER`, venue `binance`) e troque o agente para PAPER em `POST /api/agents/{id}/mode`. O worker envia, acompanha até um estado final, reconcilia, revisa os trades fechados e mede o desvio. Uma ordem PAPER só sai por uma credencial PAPER e só para a testnet.

| Variável | Padrão | Efeito |
|---|---|---|
| `ORDER_TTL_SECONDS` | `300` | Ordem PAPER ou LIVE sem estado final depois desse tempo é cancelada na corretora e, confirmado o cancelamento, vira `EXPIRED`. Ordem LIVE que ficou esse tempo na fila sem sair também expira (`QUEUE_TIMEOUT`). |
| `PAPER_POLL_SECONDS` | `5` | Intervalo entre consultas à corretora sobre ordens abertas (PAPER e LIVE) e entre novas tentativas de um envio PAPER sem resposta. Ordem nova sai na passada seguinte do worker. |
| `RECONCILE_INTERVAL_SECONDS` | `60` | Intervalo entre reconciliações de saldo, posições e ordens abertas, de cada livro. |

Para conferir o caminho real com as suas chaves de testnet, na pasta `backend`:

```bash
BINANCE_TESTNET_KEY=... BINANCE_TESTNET_SECRET=... PYTHONPATH=. uv run python ../scripts/verify-testnet.py
```

O script usa o mesmo `CcxtBroker` do worker, recusa-se a continuar se o modo sandbox não estiver ativo, envia uma ordem longe do mercado, confirma `SUBMITTED`, cancela e confirma; depois envia uma ordem pequena que executa, confirma `FILLED` e mostra taxa e saldo. Sai com código diferente de zero em qualquer falha. `VERIFY_SYMBOL` troca o par (padrão `BTC/USDT`). **Esse script não foi executado nesta entrega** (não havia chaves): o caminho PAPER foi verificado só contra uma Binance emulada dentro do cliente ccxt real, sem rede.

### Capital real em degraus (desligado por padrão)

`LIVE_TRADING_ENABLED` nasce `false` e nada no código liga essa flag. Com ela desligada, nenhuma ordem LIVE chega à corretora, a aprovação para LIVE é recusada e o livro real não é lido nem reconciliado. Só a Binance spot é suportada; Alpaca e IBKR não enviam.

O caminho de uma estratégia até o dinheiro real:

1. `robust` → `paper` (30 fills paper) → `candidate` (30 dias de paper e slippage dentro de 25 bps). Isso o worker faz sozinho.
2. Uma pessoa aprova em `POST /api/approvals` com `APPROVE_LIVE`. A estratégia vira `live_min` e o degrau 0 abre com USD 100. Só uma estratégia por conta opera capital real de cada vez, e ela precisa ter o próprio backtest gravado.
3. A chave LIVE é salva em `POST /api/brokers/credentials` (modo `LIVE`). O Atlas pergunta as permissões à Binance e recusa a chave se ela puder sacar ou transferir, ou se as permissões não puderem ser lidas.
4. O agente é trocado para LIVE em `POST /api/agents/{id}/mode`. O capital dos agentes LIVE precisa caber no degrau.
5. Depois de 20 trades reais fechados e 14 dias no degrau, com resultado positivo e drawdown de até 10%, o worker cria uma proposta de subida. O teto só sobe quando a pessoa confirma em `POST /api/approvals/{id}/decision` com `APPROVE_STEP`. A escada é USD 100, 500, 2.000 e 10.000.
6. O recuo é automático: drawdown do degrau acima de 10%, desvio dos trades reais em relação ao backtest, rebaixamento da estratégia ou `REJECT_LIVE` levam o degrau a zero, o agente a PAPER e a estratégia a `paper`. **O recuo não vende as posições reais.**

A cada envio LIVE todas as travas são refeitas; qualquer uma fechada rejeita a ordem sem chamar a corretora. `GET /api/capital` mostra a escada, o degrau, a proposta pendente e, por estratégia, o que bloqueia a aprovação e o que bloqueia o envio. `GET /api/operation/live` mostra a reconciliação do livro real.

A pausa de emergência (`POST /api/risk/kill`) bloqueia novos envios e cancela na corretora as ordens abertas, PAPER e LIVE. Ela não vende posições reais. Zerar as posições reais é outra ação, `POST /api/risk/flatten` com `{"confirm": "CLOSE_LIVE_POSITIONS"}`: uma ordem a mercado por posição, que sai mesmo com a conta pausada ou a estratégia recuada, mas não com a flag desligada.

**Antes de ligar a flag, o dono do projeto precisa fazer, nesta ordem:**

1. Ensaiar a restauração do banco: `ATLAS_BACKUP_EXECUTE=1 DATABASE_URL=... scripts/backup-db.sh var/backups/atlas.dump` e depois, em um banco de ensaio, `ATLAS_BACKUP_EXECUTE=1 ATLAS_BACKUP_MODE=restore DATABASE_URL=<banco de ensaio> scripts/backup-db.sh var/backups/atlas.dump`. Aqui `DATABASE_URL` vai no formato do `pg_dump` (`postgresql://usuario:senha@host:porta/banco`, sem `+psycopg`). Sem `ATLAS_BACKUP_EXECUTE=1` o script só mostra o comando.
2. Definir `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID` em `backend/.env` e confirmar que um alerta de verdade chega ao celular: acionar a pausa de emergência em simulação envia "Kill switch activated". Sem os dois, o envio LIVE é recusado com `ALERTS_OFF`.
3. Criar na Binance uma chave só de leitura e negociação spot, **sem saque e sem transferência interna**, de preferência com restrição de IP. Na conta, deixar o pagamento de taxas em BNB ligado e manter um saldo pequeno de BNB: taxa cobrada no ativo comprado trava novas compras (`FEE_IN_BASE`).
4. Não operar à mão na mesma conta da Binance, nem depositar ou sacar com o Atlas ligado: a reconciliação trata isso como divergência e para o livro real.
5. Só então pôr `LIVE_TRADING_ENABLED=true` em `backend/.env` e reiniciar a API e o worker. Ninguém mais faz esse passo.

Em caso de problema: pausar primeiro (`/risk/kill`), conferir as posições em `GET /api/capital` e na corretora, e só então zerar (`/risk/flatten`). Limitações conhecidas estão em [Riscos](docs/RISKS.md).

## Docker completo

```bash
docker compose up --build -d
```

O Compose fornecido inicia migrations, API, worker e web após o banco ficar saudável. O **build completo dos containers não foi verificado nesta reconstrução**. A validação funcional usa banco em Docker e aplicação no host. Em redes corporativas, downloads de dependências dentro do Docker podem exigir a CA confiável do proxy. Não desative TLS. A senha PostgreSQL `atlas_local` é exclusivamente de desenvolvimento, e as portas são expostas apenas no loopback.

No Compose, consulte e-mails com:

```bash
docker compose exec api python -c 'from pathlib import Path; [print(p.read_text()) for p in Path("var/mail").glob("*.json")]'
```

## Podman sem Compose

Rota usada na verificação de 13/12/2026, com Podman rootless e o seccomp padrão. Nessa configuração o sandbox `bwrap` funciona dentro do contêiner, com a rede bloqueada (veja [Riscos](docs/RISKS.md)). Rode da raiz do repositório, com `backend/.env` preenchido:

```bash
podman build -t localhost/atlas-trading-backend:local ./backend
podman build -t localhost/atlas-trading-web:local ./web
podman network create atlas-trading

podman run -d --name atlas-postgres --network atlas-trading --network-alias postgres \
  -e POSTGRES_USER=atlas -e POSTGRES_PASSWORD=atlas_local -e POSTGRES_DB=atlas \
  -v atlas-pgdata:/var/lib/postgresql/data -p 127.0.0.1:5432:5432 \
  --health-cmd 'pg_isready -U atlas -d atlas' --health-interval 3s --health-timeout 3s --health-retries 20 \
  --restart unless-stopped docker.io/library/postgres:17-alpine

podman run --rm --network atlas-trading --env-file backend/.env \
  -e DATABASE_URL=postgresql+psycopg://atlas:atlas_local@postgres:5432/atlas \
  localhost/atlas-trading-backend:local alembic upgrade head

podman run -d --name atlas-api --network atlas-trading --network-alias api --env-file backend/.env \
  -e DATABASE_URL=postgresql+psycopg://atlas:atlas_local@postgres:5432/atlas \
  -v atlas-mail:/app/var/mail -p 127.0.0.1:8100:8100 \
  --health-cmd '["python","-c","import urllib.request; urllib.request.urlopen(\"http://127.0.0.1:8100/api/health\")"]' \
  --health-interval 10s --health-timeout 3s --health-retries 10 \
  --restart unless-stopped localhost/atlas-trading-backend:local

podman run -d --name atlas-worker --network atlas-trading --network-alias worker --env-file backend/.env \
  -e DATABASE_URL=postgresql+psycopg://atlas:atlas_local@postgres:5432/atlas \
  --restart unless-stopped localhost/atlas-trading-backend:local python -m app.worker

podman run -d --name atlas-web --network atlas-trading --network-alias web -e HOSTNAME=0.0.0.0 \
  -p 127.0.0.1:3000:3000 --restart unless-stopped localhost/atlas-trading-web:local
```

O `--env-file` é lido só na criação do contêiner. Depois de mudar `backend/.env`, recrie API e worker (`podman rm -f atlas-api atlas-worker` e os dois `podman run` acima). O volume `atlas-pgdata` guarda o banco; não o remova.

E-mail local de verificação e recuperação (fica no volume `atlas-mail`):

```bash
podman exec atlas-api python -c 'import json; from pathlib import Path; [print((m := json.loads(p.read_text()))["to"], m["purpose"], m["token"]) for p in sorted(Path("var/mail").glob("*.json"))]'
```

Ingestão e uma passada da pesquisa podem ser chamadas direto, sem ligar `MARKET_INGEST` nem `RESEARCH_WORKER`:

```bash
podman exec atlas-api python -c 'from app.db import SessionLocal; from app.adapters.market import CcxtMarket; from app.services.ingest import ingest; db = SessionLocal(); print(ingest(db, CcxtMarket(), "BTC/USDT", "1h", limit=13140)); db.commit()'
podman exec atlas-api python -c 'from app.db import SessionLocal; from app.workers.research import produce, run_queued; db = SessionLocal(); print(produce(db)); db.commit(); print(run_queued(db)); db.commit()'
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
- LIVE: a flag `live_trading_enabled` continua falsa por padrão e só o dono a liga. Com ela ligada, ordens limite spot saem para a Binance de produção por uma credencial LIVE sem permissão de saque, dentro do teto do degrau (USD 100, 500, 2.000, 10.000). Promoção automática para no máximo `candidate`; LIVE exige aprovação humana, 30 dias e 30 fills paper daquela estratégia e slippage dentro da tolerância; cada subida de degrau exige confirmação; o recuo é automático. O caminho foi verificado só contra uma Binance emulada: nenhuma ordem real foi enviada nesta entrega. Alpaca e IBKR montam o pedido e não enviam. MetaTrader 5 só roda no Windows.
- SANDBOX: código de estratégia não embutido roda dentro do `bwrap`, sem rede e sem acesso ao home ou ao repositório, com limite de CPU e de memória. Sem `bwrap` utilizável ele falha fechado. Não é barreira contra exploit de kernel; veja [Riscos](docs/RISKS.md).
- PENDENTE: RLS/RBAC, consentimentos, conformidade, mobile, billing, produção e a divisão da interface. O Playwright desta jornada não foi executado nesta rodada.

`ENVIRONMENT` de produção continua rejeitado: o capital real em degraus é para uso pessoal, em uma máquina que não fica exposta à internet. Não existe um botão que converta a simulação em conta real.

## Repositório e clonagem

Repositório de destino: https://github.com/NexusAchitect/Atlas-Trading-Agents

Para baixar no seu PC, com acesso autorizado ao repositório:

```bash
git clone https://github.com/NexusAchitect/Atlas-Trading-Agents.git
cd Atlas-Trading-Agents
```

A licença inicial do repositório foi preservada. Esta entrega é a reconstrução 0.1.1, não o commit original fdbdb33. Credenciais, .env, banco, e-mails, caches e dependências instaladas ficam fora do Git. A visibilidade atual do repositório é privada e foi mantida.

[Arquitetura](docs/ARCHITECTURE.md) · [Progresso](docs/PROGRESS.md) · [Testes](docs/TESTING.md) · [Roadmap](docs/ROADMAP.md) · [Decisões](docs/DECISIONS.md) · [Integrações](docs/INTEGRATIONS.md) · [Riscos](docs/RISKS.md)
