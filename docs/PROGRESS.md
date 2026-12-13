# Progresso

Estado do backend depois das etapas A–G e do plano "Atlas 1/3: pesquisa autônoma segura". A interface em `web/` foi alterada: os componentes foram separados e há telas Dusk em `/mercado`, `/laboratorio`, `/memoria`, `/aprovacao` e `/operacao`.

## O que o fluxo faz hoje

- Cotação de candle usa o horário de fechamento. `SYNTH-ETF` permanece em 100, com idade máxima de 30 segundos. Quantidade 1 preenchida deixa o caixa em 99.900; quantidade 2 deixa 99.800.
- `GET /signals/preview` não grava memória. O kill com fechamento vende no `quote()` do símbolo.
- O backtest guarda equity, pnls e drawdown. O drift usa essa equity.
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

97 testes aprovados em um host com `bubblewrap` e namespaces de usuário liberados; sem isso, 19 deles falham (os do sandbox e os que executam código de estratégia fora do embutido) e os de simulação continuam passando. `alembic check` não apontou drift em `atlas_test`, e a migração de `origin` foi revertida e reaplicada nesse banco; o banco `atlas` não foi verificado nesta rodada. Não foram exercitados: chamada a um provedor de LLM real (os testes usam um transporte falso), o fluxo de CI, o sandbox sob o Docker (em Podman sem root a imagem isola; com o perfil seccomp padrão do Docker falha fechado), Playwright e os processos da API, do worker e do Next.js.
