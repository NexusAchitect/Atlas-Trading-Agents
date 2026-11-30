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

Os testes de backend recusam banco sem sufixo _test e aplicam TRUNCATE entre casos. Não usar banco de usuários. Para reproduzir, seguir README. Testes E2E requerem API/web/worker ativos e Chromium. CI foi criado como configuração, mas não executado no GitHub.
