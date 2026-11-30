# Riscos e limitações

Desenvolvimento apenas. Não expor à internet nem conectar capital real. A ausência de vulnerabilidades conhecidas nas dependências não equivale a auditoria de segurança do produto.

- Dinheiro, preços e fills são fictícios; sem vendas, slippage, taxas, margem, liquidez, perdas diárias, drawdown ou correlação implementados.
- Isolamento por consulta e constraints; RLS, papéis de banco de privilégio mínimo e RBAC administrativo estão pendentes.
- Banco/segredo local e cookie sem Secure são exclusivos de desenvolvimento. TLS, KMS, rotação, CSP de produção e hardening estão pendentes.
- Cadeia e triggers detectam/impedem alterações rotineiras, mas não resistem a administrador de banco privilegiado sem uma âncora externa.
- Arquivo de e-mail não é outbox transacional; tokens sem linha de banco são inválidos. Entrega SMTP e limpeza de arquivos expiram fora desta entrega.
- Contadores de rate limit precisam de expiração/manutenção antes de qualquer uso público.
- MFA sem códigos de recuperação; reset de senha não remove MFA. Fluxo de recuperação forte está pendente.
- Sem consentimentos completos, exportação/exclusão LGPD/GDPR ou homologação jurisdicional.
- Hash do código não é verificado no dispatch; não existe upload/execução arbitrária de estratégia ou IA nesta versão.
- Restart do worker consulta QUEUED e transaciona o ledger; isso não demonstra exatamente uma execução numa corretora externa.
- LIVE e PAPER são rejeitados na entrada e em constraints. Modo de produção é rejeitado pela configuração.

Backup local planejado: pg_dump em formato custom, chave Fernet protegida separadamente, restauração em banco novo com serviços parados e conferência da auditoria/ledger. Ensaio de backup/restore e DR pendente. Objetivos futuros de células reais: RPO zero para intenções aceitas, RTO de 15 minutos e disponibilidade administrativa de 99,9%; não são garantias implementadas ou medidas.

Incidente: suspender novas ordens com kill switch, preservar logs/correlação, não encerrar posições implicitamente e parar worker se houver dúvida de integridade. Nenhuma notificação/paging externo foi implementado.
