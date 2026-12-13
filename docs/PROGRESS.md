# Progresso

Estado do backend depois das etapas A–G e dos planos "Atlas 1/3: pesquisa autônoma segura" e "Atlas 2/3: paper de verdade na testnet". A interface em `web/` foi alterada: os componentes foram separados e há telas Dusk em `/mercado`, `/laboratorio`, `/memoria`, `/aprovacao` e `/operacao`.

## O que o fluxo faz hoje

- Cotação de candle usa o horário de fechamento. `SYNTH-ETF` permanece em 100, com idade máxima de 30 segundos. Quantidade 1 preenchida deixa o caixa em 99.900; quantidade 2 deixa 99.800.
- `GET /signals/preview` não grava memória. O kill com fechamento vende no `quote()` do símbolo.
- O backtest guarda equity, pnls, drawdown e `returns`: o retorno de cada ida e volta (posição zerada a zerada) como fração do nocional de entrada. O experimento que publica uma estratégia grava `Experiment.strategy_id`; a média desses retornos é a linha de base do desvio daquela estratégia. Experimento antigo, sem `returns`, não dá linha de base.
- `GET /memory/lessons` lista lições inativas. O contexto do laboratório continua só com as ativas.
- Rotas e serviços foram separados por recurso. O OpenAPI em `packages/contracts/openapi.json` descreve as respostas e já inclui `POST /research/propose` e o campo `origin`. A regeneração de `web/lib/generated.ts` fica com o trabalho da interface.
- Ingestão histórica pagina por um adapter e só roda com `market_ingest`. O padrão é falso.
- O código de estratégia que não é o embutido roda dentro do `bwrap` (bubblewrap): sem rede, sem variáveis de ambiente do host, raiz somente leitura com `/usr` e o diretório do interpretador, `/tmp` próprio de 16 MB. O home do usuário e o repositório não são montados. Os limites de CPU (3 s) e memória (1 GB) do filho continuam. Sem `bwrap` utilizável, o resultado é `isolation unavailable` e nada roda fora do isolamento. A estratégia embutida continua em processo e não depende do `bwrap`. O backtest usa um processo por amostra, não por barra.
- Taxa e slippage valem para instrumentos não sintéticos. `SYNTH-ETF` fica com taxa 0 e preço 100. `stop_pct`, `target_pct` e `max_hold_bars` entram na criação do agente e forçam saída no sinal e no backtest.
- O veredito tem walk-forward, regime, Monte Carlo, perturbação e penalidade depois de quatro tentativas da mesma hipótese.
- O gerador (`services/generator.py`) monta o prompt com as travas, as lições (as de origem `live` primeiro) e as hipóteses já testadas, pede JSON `{hypothesis, code, stop_pct, target_pct, max_hold_bars}` e só devolve o que valida no schema. Resposta inválida ganha uma segunda tentativa; depois disso a proposta é descartada. O `cycle()` não chama mais o gerador: recebe hipótese e código, de pessoa ou do gerador.
- O auditor (`services/auditor.py`) responde `{"verdict": "approve" | "reject", "defects": [...]}`. `reject` reprova com `AUDIT` e vira lição. Resposta fora do formato reprova com `AUDIT_INVALID`. O veredito válido fica em `result["auditor"]`. O auditor só roda com transporte ou `LLM_API_KEY`.
- Gasto usa os tokens devolvidos, ou USD 0,01 por chamada. Com o teto do dia atingido a chamada nem sai; toda chamada feita é contabilizada. Experimento aprovado cria `StrategyVersion` e `StrategySource` novos, sempre `simulation_only`.
- `Experiment` tem `origin` (`human` ou `generator`). Com `research_worker` e chave de LLM, cada passada do worker faz no máximo uma etapa: consome um experimento `queued` (trava da memória, auditor, backtest no sandbox, publicação) ou, se a fila estiver vazia, pede uma proposta para um tenant e um instrumento. O produtor respeita `research_interval_minutes` por tenant (padrão 60), o teto diário, o mínimo de candles completos que a política de aprovação exige (647 com `min_trades=100`) e a disponibilidade do sandbox. Hipótese repetida, proposta inválida e falha do provedor ficam gravadas como experimentos reprovados (`REPEATED_HYPOTHESIS`, `GENERATOR_INVALID`, `GENERATOR_ERROR`). As barras são lidas do banco por símbolo e timeframe; `params` não guarda barras.
- `POST /research/propose` gera uma hipótese e roda o ciclo na hora. `GET /research/experiments` devolve `origin` e pode devolver `status=queued`.
- Lições podem ser criadas e editadas, inclusive `kind=lock`. A aprovação grava o resumo do experimento.
- PAPER sai pelo `CcxtBroker` para a testnet spot da Binance (`workers/paper.py`, chamado a cada `maintain()`). O tick local só preenche SIMULATION e o caixa paper é separado.
  - Envio: só ordem `QUEUED`. O id enviado é `orders.client_order_id` (`atlas-` + 30 hex do SHA-256 de tenant e chave de idempotência; 36 caracteres). Quantidade e preço vão como texto, na precisão do mercado; valor fora do lote, do tick ou do nocional mínimo vira `REJECTED` com `EXCHANGE_FILTER` sem sair, e o mesmo vale quando a corretora recusa por filtro. O adapter só envia se o cliente estiver em modo sandbox apontando para a testnet.
  - A tentativa de envio fica marcada em `submitted_at` antes da chamada. Erro transitório (rede, timeout, limite de taxa) não rejeita nem reenvia: na passada seguinte do intervalo, a ordem é consultada pelo id antes de qualquer reenvio. Erro de ordem duplicada vira consulta.
  - Acompanhamento (`services/order_sync.py`): `fetch_order` a cada `PAPER_POLL_SECONDS`, fill aplicado só pela diferença, taxa real, `slippage_bps` do preço médio contra o preço da ordem. Passado `ORDER_TTL_SECONDS`, a ordem é cancelada na corretora e só vira `EXPIRED` depois da confirmação; se executou nesse meio-tempo, o fill entra antes. Ordem aberta de agente que parou de monitorar (kill, pausa, suspensão) é cancelada na corretora.
  - Taxa: na moeda de cotação entra como veio; no ativo base é convertida pelo preço médio; em outra moeda (BNB) fica 0 no livro e é registrada na auditoria (`unpriced_fees`). O valor cobrado por ativo fica em `orders.broker_fees`.
  - Reconciliação (`services/reconcile.py`) a cada `RECONCILE_INTERVAL_SECONDS`: saldo na moeda de cotação do instrumento, quantidade de cada ativo base e ordens abertas, com tolerância de 0,01 na cotação, 0,000001 no ativo ou 0,01% do esperado (o maior). `paper_cash` é ancorado no saldo real da testnet no primeiro contato do worker (auditado como `broker.balance_synced`) e de novo quando a credencial PAPER é regravada. Divergência suspende só os agentes PAPER; corretora inacessível fica como `pending` com `BROKER_UNREACHABLE` e não suspende. O último resultado fica na conta.
  - Desvio (`services/drift.py`): retorno médio por trade fechado dos agentes da estratégia contra a média do experimento que publicou aquela estratégia, faixa de ±50% (mínimo 0,001), só a partir de 10 trades fechados. Fora da faixa, só aquela estratégia vira `demoted`, com lição `live` e alerta; os agentes PAPER dela são suspensos, as ordens ainda não enviadas são canceladas e as abertas na corretora são canceladas na consulta seguinte.
  - Aprendizado (`services/review.py`): cada trade fechado gera no máximo uma lição `live`, com símbolo e `strategy_id`, quando a perda passa do pior trade do backtest com folga de 50% (mínimo 0,5%) ou o slippage passa de 25 bps. Sem linha de base, vale só o limite de slippage.
  - Rotas: `GET /orders?mode=`, `POST /orders/{id}/cancel`, `GET /operation/paper`. `GET /signals/preview` usa a estratégia do agente. `POST /reviews/drift` usa o mesmo serviço de desvio e não recebe mais `live_pnl`.
- LIVE continua com a flag falsa. A promoção automática para em `candidate`. LIVE ainda exige pessoa, 30 dias e 30 fills paper da estratégia, e slippage na tolerância. O degrau de capital só avança com pnl positivo e drawdown de até 10%.
- Alertas de rejeição, divergência, rebaixamento e kill vão para arquivo. Telegram só se os dois tokens existirem.
- O ensaio de backup descreve `pg_dump`/`pg_restore` e não executa, salvo `ATLAS_BACKUP_EXECUTE=1`.
- Futuros usam margem e liquidação. Venda a descoberto só em futuro. Correlação de alocação usa retornos quando a série é de preços. Alpaca e IBKR montam o pedido e não enviam. MetaTrader 5 só no Windows.

## Verificação desta rodada

No diretório `backend/`:

```bash
uv run ruff check app tests migrations
uv run ruff format --check app tests migrations
uv run mypy app
uv run pytest -q
```

124 testes aprovados em um host com `bubblewrap` e namespaces de usuário liberados; sem isso, os do sandbox e os que executam código de estratégia fora do embutido falham e os de simulação continuam passando. `alembic check` não apontou drift em `atlas_test`, e a migração `7b8c9d0e1f23` (paper na testnet) foi revertida e reaplicada nesse banco; o banco `atlas` não foi verificado nesta rodada.

Os testes de PAPER (`tests/test_paper_flow.py`) usam o `CcxtBroker` real com o cliente `ccxt.binance` real e só o transporte HTTP trocado por uma Binance emulada (`tests/fake_binance.py`), injetado por `BROKER_FACTORY`. Isso exercita a montagem do pedido, a leitura das respostas e o mapeamento de erros do ccxt, mas a emulação foi escrita a partir do código do ccxt e da documentação lembrada, não de respostas gravadas da testnet.

Não foram exercitados: a testnet real da Binance (`scripts/verify-testnet.py` existe e não foi executado, por falta de chaves), chamada a um provedor de LLM real, o fluxo de CI, o sandbox sob o Docker, Playwright e os processos da API, do worker e do Next.js.
