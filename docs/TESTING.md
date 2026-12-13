# Verificação desta reconstrução

Executada em 30/11/2026. Python 3.12.14, Node 24.22.3, PostgreSQL 17 em container real e Chromium headless. Os resultados abaixo pertencem à reconstrução 0.1.1; não são resultados importados do commit original.

| Verificação | Resultado observado |
|---|---|
| pytest backend | 39 testes passaram em 13,79s |
| Ruff lint | Sem erros após correções/organização de imports |
| Ruff format | 22 arquivos formatados |
| Mypy | Nenhum problema em 15 arquivos de aplicação |
| TypeScript | tsc --noEmit aprovado |
| Build Next.js | Compilação, checagem de tipos e geração de páginas aprovadas |
| E2E Playwright | 1 jornada completa passou em 8,3s totais |
| npm audit produção | 0 vulnerabilidades conhecidas encontradas |
| pip-audit venv | Nenhuma vulnerabilidade conhecida encontrada |
| Alembic | Upgrade e drift check aprovados; ciclo de reversão no banco de teste verificado antes do pacote |
| Compose | Configuração sintaticamente válida; build/runtime completo dos containers não executado nesta reconstrução |
| ZIP | CRC e hashes por arquivo verificados pelo script de empacotamento |

Cobertura: Argon2id, verificação única, unverified bloqueado, senha errada, CSRF/origem, reset/revogação, MFA cifrado/replay, rate limit, isolamento entre tenants, regras de risco, dados antigos/futuros, capacidade financeira limitando tolerância, sinal determinístico, transições, ledger com saldo decimal, idempotência, quatro submissões concorrentes, exposição agregada, kill preservando posições, suspensão de estratégia, risco indisponível com rollback/restart, perfil inelegível, PAPER/LIVE bloqueados, quantidades inválidas, cadeia adulterada/truncada e triggers de imutabilidade.

E2E: conta única → token por transporte local → login → perfil elegível → agente CONFIGURED/READY/MONITORING → intenção BUY → fill pelo worker separado → saldo USD 99.900 → kill switch → auditoria íntegra. Também captura o dashboard em 390px. As capturas e e-mails não entram no ZIP.

Não testados/implementados: corretoras oficiais, paper, negociação real, timeout externo, fills parciais, reconciliação externa, desconexões de broker, margem, vendas, risco completo, backtest/OOS, carga sustentada, pentest, restauração/DR, acessibilidade WCAG completa e mobile nativo. Não interpretar o ledger atômico interno como garantia de exatamente uma execução em corretora externa.

Aviso não impeditivo: Starlette TestClient/httpx está depreciando o transporte atual; acompanhar migração para httpx2. O runner funcionou com as versões travadas no uv.lock.

## Rodada do plano 3/3: capital real em degraus (12/12/2026)

Só o backend. Python 3.12, PostgreSQL 17 em um container temporário, banco `atlas_test`. A tabela do topo é da reconstrução 0.1.1 e não foi refeita.

| Verificação | Resultado observado |
|---|---|
| `uv run pytest -q` | 186 testes passaram (124 anteriores, 8 deles ajustados, mais 62 novos) |
| `uv run ruff check .` | Sem erros |
| `uv run ruff format --check .` | Todos os arquivos formatados |
| `uv run mypy app` | Nenhum problema em 100 arquivos |
| `uv run alembic check` | Sem drift |
| `alembic downgrade -1` e `upgrade head` | Aprovado com o banco vazio e com os dados deixados por `test_live_lifecycle` |
| Contrato | `scripts/export-openapi.py` rodado duas vezes com saída idêntica; `scripts/generate-ts-client.py` regenerou `web/lib/generated.ts` |
| `npm run typecheck --prefix web` | Aprovado com o cliente regenerado |

Cobertura nova: ciclo completo `robust` → paper → `candidate` → aprovação → LIVE no degrau 0 → proposta → confirmação → teto 500 → pausa → flag desligada → recuo por drawdown; cada motivo de recusa do envio LIVE isolado, sempre conferindo que nenhum `POST /order` chegou à corretora emulada; ordem LIVE nunca reenviada; PAPER e LIVE sem cruzar credencial nem ambiente; chave com saque, com transferência interna, sem o campo ou com permissões ilegíveis recusada; chave que muda depois de salva; proposta não confirmada, recusada, vencida ou de outra conta; recuo por desvio, por rebaixamento e por `REJECT_LIVE`; uma estratégia por conta; pausa com a corretora e o Telegram fora do ar; zeragem com confirmação digitada, com a flag desligada, sem chave e com taxa cobrada no ativo; divergência do livro real.

Não exercitado nesta rodada: a Binance real (produção e testnet), o Telegram real, `scripts/backup-db.sh`, o build do Next.js, Playwright, o CI e os processos da API, do worker e do web. As telas do plano 3 não fazem parte desta rodada.

Os testes de backend recusam banco sem sufixo _test e aplicam TRUNCATE entre casos. Não usar banco de usuários. Para reproduzir, seguir README. Testes E2E requerem API/web/worker ativos e Chromium. CI foi criado como configuração, mas não executado no GitHub.
