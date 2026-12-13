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

## Capital real em degraus (plano 3/3)

As decisões 5 e 10 valem para a reconstrução 0.1.1; PAPER e LIVE passaram a existir nos planos 2 e 3, atrás de flags desligadas por padrão.

13. `live_trading_enabled` nunca é ligada pelo código, por migração nem por teste fora do próprio teste. Com ela desligada nenhuma chamada de envio chega ao adapter.
14. Em dúvida entre duas leituras, vale a que envia menos. Toda trava LIVE é refeita no envio lendo só o banco; qualquer motivo rejeita a ordem sem chamar a corretora.
15. Uma ordem LIVE nunca é reenviada. Envio sem resposta é consultado pelo id e, sem confirmação, expira. Perder uma ordem é preferível a enviá-la duas vezes.
16. Um degrau só sobe com confirmação humana de uma proposta, e a confirmação confere tudo de novo. O recuo é automático e não pede confirmação.
17. O recuo e a pausa não vendem posições reais. Vender dinheiro real a mercado é sempre uma ação separada do dono, com confirmação digitada.
18. Uma estratégia por conta opera capital real de cada vez: o degrau e o capital dele são da conta.
19. `live_cash` é o capital do degrau, nunca o saldo da corretora. O livro real é reconciliado pela diferença desde a linha de base.
20. Chave LIVE com permissão de saque ou de transferência, ou com permissões ilegíveis, é recusada. Só a Binance spot é aceita para LIVE.
21. Uma posição por agente, símbolo e livro (SIMULATION, PAPER, LIVE). PAPER só sai por credencial PAPER na testnet e LIVE só por credencial LIVE em produção.
22. Aprovações LIVE anteriores a esta rodada foram anuladas: foram dadas quando nada podia ser enviado.
