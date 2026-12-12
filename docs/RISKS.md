# Riscos e limitações

Desenvolvimento apenas. Não expor à internet nem conectar capital real. A ausência de vulnerabilidades conhecidas nas dependências não equivale a auditoria de segurança do produto.

- `SYNTH-ETF` é preço constante. Instrumentos de mercado têm taxa e slippage de modelo, não de livro de ofertas. Não há liquidez nem garantia de execução.
- O sandbox limita CPU e memória do processo filho e substitui módulos de rede dentro dele. Isso não impede acesso à rede do host. Não tratar o sandbox como isolamento.
- PAPER monta e envia a ordem pelo adapter injetado. Sem um adapter de teste, o caminho Binance existe no código e só deve ser usado com chave de testnet consciente. Esta rodada não chamou a rede da Binance.
- `live_trading_enabled` nasce falsa. A promoção automática não coloca ninguém em LIVE. Alpaca e IBKR recusam o envio sem um cliente real. MetaTrader 5 não opera fora do Windows.
- O ciclo de pesquisa só chama o LLM se houver transporte ou `LLM_API_KEY`. Sem isso, o backtest roda a estratégia local. O teto diário é um contador no banco, não uma fatura do provedor.
- Alertas padrão são um arquivo em `var/alerts`. Telegram só dispara se os dois tokens estiverem definidos.
- O ensaio de backup não despeja banco nenhum enquanto `ATLAS_BACKUP_EXECUTE` for diferente de 1. Não apontar esse script para produção.
- Isolamento por consulta e constraints. RLS, papéis de banco e RBAC administrativo continuam pendentes. Um administrador de banco privilegiado contorna a cadeia de auditoria.
- Banco local, cookie sem Secure e `atlas_local` são de desenvolvimento. TLS, KMS, rotação e CSP de produção estão pendentes.
- O arquivo de e-mail não é outbox transacional. SMTP não está ligado.
- Contadores de rate limit precisam de expiração antes de qualquer uso público.
- MFA tem códigos de recuperação de uso único. Isso não substitui um fluxo de recuperação com suporte humano.
- Sem consentimentos completos, exportação ou exclusão LGPD/GDPR.
- `ENVIRONMENT` de produção continua rejeitado pela configuração.

Incidente: o kill switch suspende novas ordens e só fecha posições se `close_positions` for verdadeiro. Sem essa opção, as posições permanecem. A notificação local não é paging.
