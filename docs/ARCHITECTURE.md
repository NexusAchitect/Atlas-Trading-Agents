# Arquitetura da reconstrução

Monólito modular FastAPI para administração e processo separado para execução. Next.js serve a interface PT/EN, temas claro/escuro, TanStack Query com polling de 3s (conta) e 5s (agentes), Radix para abas acessíveis.

```mermaid
flowchart LR
  Web[Next.js] -->|Cookie HttpOnly e CSRF| API[FastAPI]
  API --> Identity[Identidade e sessões]
  API --> Suitability[Perfil determinístico]
  API --> Risk[Risco independente dos sinais]
  API --> PG[(PostgreSQL)]
  Identity --> Mail[Transporte local de e-mail]
  PG --> Worker[Worker separado]
  Worker --> Risk
  Worker --> Simulator[Ledger sintético atômico]
  Simulator --> PG
  API --> Metrics[Logs e Prometheus]
```

## Organização

`backend/app/auth.py`: identidade. `api.py`: endpoints administrativos e intenções. `models.py`/`schemas.py`: persistência e contratos. `domain/risk.py`: função pura de risco. `domain/suitability.py`: capacidade/tolerância. `services/trading.py`: coordenação e simulador. `services/audit.py`: evidência encadeada. `worker.py`: fila persistente. `web/app`: layout e telas. `web/lib`: tipos, tradução e acesso HTTP. `packages/contracts`: OpenAPI.

## Modelo inicial — 14 tabelas

organizations, users, sessions, auth_tokens, rate_limits, investor_profiles, broker_accounts, strategy_versions, trading_agents, orders, executions, positions, risk_decisions, audit_events.

Cada organização é um tenant, com um proprietário, perfil e conta nesta versão. Sessões determinam o tenant; clientes não enviam tenant_id. Consultas filtram os dados pelo tenant, e FKs compostas impedem associações cruzadas de conta/agente/ordem/posição. RLS no PostgreSQL e RBAC multiusuário estão pendentes. Valores financeiros usam Decimal/NUMERIC(24,8); a API os serializa como strings. O Number da interface é usado apenas para exibição.

## Fluxo de autenticação

Cadastro → senha Argon2id → token com hash no banco → arquivo de e-mail local → verificação de uso único. Login → senha/TOTP → sessão opaca, hash no banco, cookie HttpOnly SameSite Strict. Mutações exigem token CSRF; origem inesperada é rejeitada. Reset revoga sessões. MFA cifra o segredo Fernet, exige senha para setup e impede repetição do código no intervalo. Cookies sem Secure são restritos ao ambiente de desenvolvimento HTTP; produção é bloqueada.

## Trading e risco

Perfil elegível + e-mail verificado → agente CONFIGURED → READY → MONITORING. Intenção BUY manual → lock por conta → idempotência → reavaliação de perfil/estado/estratégia/pausa/capital/exposição → decisão e ordem QUEUED. Reservas consideram todos os agentes e ordens pendentes da conta. Worker abre outra transação, bloqueia a conta e revalida risco antes de debitar caixa e gravar posição/fill. Falha causa rollback. FILLED não é reaplicada.

Kill switch por conta bloqueia novas ordens, suspende agentes e opcionalmente cancela pendentes; não fecha posições nem tem reativação nesta entrega. Perfil inelegível suspende agentes. Rejeição de risco é resposta HTTP 200 com accepted:false, preservando a evidência.

## Pesquisa e regiões — direção futura

O sinal de média móvel é uma fixture determinística testada, ainda sem geração automática de ordens. Laboratório: hipótese falsificável → código isolado → backtest reproduzível → auditor independente → quant/OOS → paper → aprovação humana e versão imutável. Nenhuma LLM tem acesso à execução nesta versão.

BR, US, DE/FR/PT e GB mapeiam para BR/US/EU/UK apenas na política do produto sintético. Não há afirmação de conformidade financeira global. Células regionais, controles por serviço/ativo/corretora e datasets licenciados estão pendentes.
