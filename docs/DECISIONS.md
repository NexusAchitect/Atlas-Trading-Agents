# Decisões

1. Reconstrução identificada como 0.1.1, sem fingir recuperar os bytes ou o hash do commit original.
2. Monólito modular e worker desacoplado; sem processos por agente ou microsserviços desnecessários.
3. PostgreSQL real desde o início, incluindo testes de locks; sem substituir concorrência por SQLite.
4. Fila PostgreSQL e lock por conta para reservas; Redis/Kafka só após necessidade demonstrada.
5. Simulação explícita e restrita a BUY integral, SYNTH-ETF e preço constante. Não usar como evidência de rentabilidade.
6. Risco determinístico independente dos sinais, executado na submissão e dispatch; falha bloqueia.
7. Sessões opacas revogáveis, Argon2id, CSRF e origem; sem JWT persistido no navegador.
8. Hashes encadeados e triggers contra UPDATE/DELETE de auditoria. DBA privilegiado ainda pode adulterar banco/head; âncora externa pendente.
9. Identidade/código/descrição de versão de estratégia são imutáveis; status pode mudar. SIMULATION_ONLY não é homologação.
10. Transporte local de e-mail e Fernet local são exclusivos de desenvolvimento. Produção/PAPER/LIVE são bloqueados.
11. Polling explícito no web; SSE, OTel completo e serviços externos são pendentes.
12. Código no ZIP, sem Git remoto, credenciais, ambientes virtuais, node_modules, banco ou resultados antigos apresentados como atuais.
