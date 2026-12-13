# Roadmap e critérios de aceitação

| Fase | Entrega | Estado e critério |
|---|---|---|
| 1 Fundação | FastAPI, SQLAlchemy, Alembic, identidade, contratos, Compose, CI | Primeira fatia reconstruída; testes atuais em TESTING; CI remoto e Docker completo ainda não verificados |
| 2 Aplicativo | Perfil, agentes, catálogo, risco, dashboard, sessões/auditoria PT/EN | Jornada de simulação conectada; autorização/capacidade determinísticas |
| 3 Núcleo | Ordens manuais, fila/worker, reservas, caixa/posições, kill e evidências | Simulado; sem duplicação, risco fail-closed e isolamento testados |
| 3 Continuação | OHLCV, sinais automáticos, saídas, fills parciais e risco completo | PENDENTE; requer fixture de mercado versionada e recuperação reproduzível |
| 4 Laboratório | Provedores IA, sandboxes, experimentos, auditor independente | PENDENTE; nenhum acesso a credenciais de execução |
| 4 Quant e aprovação | Backtest/custos/OOS/walk-forward/Monte Carlo e evidências humanas | PENDENTE; critérios congelados antes de testes finais |
| 5 Corretoras | Adaptadores, OAuth, paper, timeout e reconciliação | BLOQUEADO por documentação/acesso comercial; testes sandbox obrigatórios |
| 6 Produção | RLS/RBAC, KMS/TLS, DR, pentest, carga, observabilidade e jurisdições | PENDENTE; LIVE existe só para uso pessoal, em degraus, atrás de `LIVE_TRADING_ENABLED` desligada por padrão (veja PROGRESS e RISKS) |
| 7 Expansão | Expo, contratos TS/mobile, regiões, novas corretoras e billing | PENDENTE; depende do núcleo validado |

Próxima fatia: gerar cliente TypeScript do OpenAPI; modularizar as telas; versão imutável de configuração de agente; OHLCV sintético com motor automático e deduplicação; execução de saídas; só depois ampliar backtesting e conexões oficiais.

Cada recurso só é concluído quando código, autorização, validação, erros, testes comportamentais, logs/documentação e demonstração forem verificados. Não representar os sete estágios como concluídos neste ZIP.
