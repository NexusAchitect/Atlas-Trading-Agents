# Progresso

Estado do backend depois das etapas A–G. A interface em `web/` não foi alterada nesta rodada e a divisão visual da fase 0 continua em aberto.

## O que o fluxo faz hoje

- Cotação de candle usa o horário de fechamento. `SYNTH-ETF` permanece em 100, com idade máxima de 30 segundos. Quantidade 1 preenchida deixa o caixa em 99.900; quantidade 2 deixa 99.800.
- `GET /signals/preview` não grava memória. O kill com fechamento vende no `quote()` do símbolo.
- O backtest guarda equity, pnls e drawdown. O drift usa essa equity.
- `GET /memory/lessons` lista lições inativas. O contexto do laboratório continua só com as ativas.
- Rotas e serviços foram separados por recurso. O OpenAPI em `packages/contracts/openapi.json` descreve as respostas. `web/lib/generated.ts` não foi regenerado.
- Ingestão histórica pagina por um adapter e só roda com `market_ingest`. O padrão é falso.
- O sandbox aplica limite de CPU e de memória no filho e falha fechado se o limite não entrar. Não há isolamento de rede. O backtest usa um processo por amostra, não por barra.
- Taxa e slippage valem para instrumentos não sintéticos. `SYNTH-ETF` fica com taxa 0 e preço 100. `stop_pct`, `target_pct` e `max_hold_bars` entram na criação do agente e forçam saída no sinal e no backtest.
- O veredito tem walk-forward, regime, Monte Carlo, perturbação e penalidade depois de quatro tentativas da mesma hipótese.
- O ciclo chama proposição e auditoria quando há transporte ou chave. Auditoria negativa rejeita antes do backtest. Gasto usa os tokens devolvidos, ou USD 0,01 por chamada. Experimento aprovado cria `StrategyVersion` e `StrategySource` novos.
- O worker de pesquisa só roda com `research_worker`. Lições podem ser criadas e editadas, inclusive `kind=lock`. A aprovação grava o resumo do experimento.
- PAPER sai por `BrokerAdapter`. A credencial é decifrada no processo pai. O `clientOrderId` vem da chave de idempotência. Os testes usam um adapter falso e não chamam a Binance. O tick local só preenche SIMULATION. Caixa paper é separado. Havendo fill paper, o loop reconcilia, revisa o trade e pode rebaixar a estratégia pela equity do backtest.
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

76 testes aprovados. `alembic check` não apontou drift em `atlas` nem em `atlas_test`. Playwright e os processos da API, do worker e do Next.js não foram iniciados.
