# Contratos

Snapshot OpenAPI reconstruído a partir da aplicação atual. Gerar novamente:

```bash
cd backend
PYTHONPATH=. uv run python ../scripts/export-openapi.py
```

Entradas extras são rejeitadas pelos contratos. Os tipos do web ainda são locais e verificados pelo TypeScript; SDK compartilhado com mobile é pendente.
