# Integrações

| Integração | Estado | Dependência |
|---|---|---|
| PostgreSQL 17 | IMPLEMENTADO/TESTADO | Container local, migrations, locks |
| Simulador interno | SIMULADO/TESTADO | Conta fictícia, SYNTH-ETF BUY integral |
| E-mail | SIMULADO/TESTADO | Arquivos locais; SMTP não configurado |
| Brasil: corretora parceira | BLOQUEADO | Parceiro, contrato, documentação e acesso não fornecidos |
| Interactive Brokers, Alpaca, cTrader, MetaTrader 5 | BLOQUEADO | Credenciais oficiais e autorização comercial multiusuário não verificadas |
| Dados de mercado | BLOQUEADO | Dataset/fonte licenciada não fornecidos |
| IA externa | BLOQUEADO/PENDENTE | Nenhuma chamada ou credencial; laboratório não implementado |
| KMS/Secrets Manager | BLOQUEADO | Sem conta cloud; cifra Fernet local para TOTP |
| Prometheus | IMPLEMENTADO | Endpoint /metrics; servidor externo não provisionado |
| OTel/Grafana | PENDENTE | Sem tracing ou dashboards provisionados |
| Billing | PENDENTE | Sem cobrança/provedor |
| GitHub | Destino existente vinculado | NexusAchitect/Atlas-Trading-Agents; a tentativa anterior de criar outro repositório retornou HTTP 403 |

Binance spot (plano 3/3): PAPER na testnet e LIVE em produção pelo `CcxtBroker`, com chave de API salva em `POST /api/brokers/credentials`. A chave LIVE só é aceita sem permissão de saque e de transferência. Verificado apenas contra uma Binance emulada dentro do cliente ccxt; nenhuma chamada real foi feita. Telegram: alerta por `sendMessage`, obrigatório para LIVE, também não exercitado de verdade. O restante desta página descreve a reconstrução 0.1.1.

/brokers lista capacidades reais do simulador e arrays vazios para integrações externas. Não há adaptadores oficiais nem formulário que colete senhas de corretoras. PAPER/LIVE exigirão OAuth/autorização oficial, permissões, testes de timeout/fill parcial, reconciliação, políticas e consentimento explícito.
