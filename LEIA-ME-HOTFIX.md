# Dashboard Financeiro Sienge — somente dados reais

Esta versão foi ajustada para exibir **exclusivamente** informações lidas do PostgreSQL configurado no arquivo `.env`.

## Regra principal

- Não existe base demonstrativa.
- Não existe fallback para `localStorage`.
- Não existe importação CSV pela interface.
- Se a API falhar ou o mapeamento do banco não for confiável, o dashboard permanece vazio e mostra o erro.
- O PostgreSQL é acessado em sessão somente leitura.

## Atualização de uma instalação já configurada

1. Encerre o servidor com `Ctrl + C`.
2. Extraia o hotfix sobre a pasta atual, aceitando substituir os arquivos.
3. O hotfix não contém `.env` e não altera suas credenciais.
4. Execute `diagnose_windows.bat`.
5. Verifique a pasta `runtime`.
6. Execute `start_windows.bat`.
7. Abra `http://localhost:8000`.

## Diagnóstico obrigatório do backup

Execute:

```text
diagnose_windows.bat
```

O processo cria:

- `runtime/health.json`: conexão, banco e usuário utilizado;
- `runtime/schema_report.json`: tabelas, views, campos, relacionamentos e candidatos;
- `runtime/schema_summary.txt`: resumo legível da fonte sugerida;
- `runtime/real_data_preview.json`: amostra dos dados reais quando o mapeamento é aprovado;
- `runtime/dashboard_error.txt`: motivo do bloqueio quando a fonte não é confiável.

Nenhum desses arquivos contém a senha do banco. O arquivo `real_data_preview.json` pode conter nomes e informações financeiras reais e deve ser tratado como confidencial.

## Quando o mapeamento automático for bloqueado

Cada backup do Sienge pode ter estrutura, schemas, views e nomes de colunas diferentes. Quando a descoberta não atingir a confiança mínima, configure uma consulta somente leitura em:

```text
config/source.sql
```

Use os aliases abaixo:

```text
source_id
client_id
client
cpf_cnpj
phone
email
work
enterprise
block
unit
contract
sale_date
installment
installment_type
issue_date
due_date
original_value
interest
fine
correction
updated_value
received_value
balance
financial_status
collection_status
owner
last_action
next_action
notes
```

A consulta deve começar com `SELECT` ou `WITH` e não pode conter comandos de alteração.

## Endereços

- Dashboard: `http://localhost:8000`
- Saúde do banco: `http://localhost:8000/api/health`
- Diagnóstico: `http://localhost:8000/api/schema/discovery`
- Documentação da API: `http://localhost:8000/api/docs`

## Segurança

- Não envie o arquivo `.env`.
- Não publique a senha no HTML ou JavaScript.
- Use preferencialmente um usuário PostgreSQL exclusivo com permissão `SELECT`.
- Como uma credencial administrativa foi compartilhada anteriormente, troque a senha e revogue o acesso antigo após os testes.
