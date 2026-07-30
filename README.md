# Dashboard Financeiro Sienge + PostgreSQL

Aplicação web completa para clientes, contratos, obras, contas a receber, parcelas vencidas, aging, alertas de cobrança e qualidade dos dados.

## Segurança

- O navegador **não acessa o PostgreSQL diretamente**.
- Usuário e senha ficam apenas no arquivo `.env` do servidor.
- Toda conexão é configurada como **somente leitura**.
- A API aplica timeout, limite de registros e cache.
- Para produção, crie um usuário PostgreSQL exclusivo com permissão `SELECT` apenas nos schemas necessários.
- Preencha `APP_USERNAME` e `APP_PASSWORD` para proteger o dashboard com autenticação HTTP Basic.
- Prefira publicação em rede interna, VPN ou atrás de proxy HTTPS.
- Não envie nem publique o arquivo `.env`.

## Status da conexão testada neste ambiente

A conexão TCP ao host e porta informados foi recusada antes da autenticação. Isso geralmente exige verificar:

1. Serviço PostgreSQL ativo e escutando na porta correta.
2. Firewall do servidor e do provedor.
3. Necessidade de VPN ou acesso pela rede da empresa.
4. Liberação do IP da máquina que executará o dashboard.
5. Regras do `pg_hba.conf` e `listen_addresses`.

O projeto está pronto para ser executado em uma máquina que tenha acesso autorizado ao banco.

## Execução rápida no Windows

1. Extraia o projeto.
2. Copie `.env.example` para `.env`.
3. Preencha as credenciais no `.env`.
4. Execute `start_windows.bat`.
5. Abra `http://localhost:8000`.

## Execução com Docker

```bash
cp .env.example .env
# edite o .env
docker compose up --build -d
```

Abra `http://localhost:8000`.

## Diagnóstico do banco

Com o ambiente Python ativado:

```bash
python scripts/probe_database.py
```

O diagnóstico:

- testa a conexão;
- lista tabelas e views de aplicação;
- procura campos financeiros por sinônimos;
- analisa chaves estrangeiras;
- seleciona a melhor fonte;
- identifica um cadastro geral de clientes;
- salva `runtime/schema_report.json`.

Também é possível acessar:

- `http://localhost:8000/api/health`
- `http://localhost:8000/api/schema/discovery`
- `http://localhost:8000/api/docs`

## Descoberta automática

A aplicação tenta localizar campos equivalentes a:

- cliente, código do cliente, CPF/CNPJ, telefone e e-mail;
- obra, empreendimento, bloco, unidade e contrato;
- número da parcela, emissão e vencimento;
- valor original, atualizado, recebido e saldo;
- juros, multa e correção;
- situação financeira, cobrança e responsável.

Views consolidadas recebem prioridade. Quando a fonte principal possui chaves estrangeiras, o sistema também tenta incluir dados de tabelas relacionadas.

## Consulta SQL customizada

Cada versão de backup pode possuir nomes diferentes. Caso a descoberta automática não encontre uma fonte confiável:

1. Copie `config/source.sql.example` para `config/source.sql`.
2. Substitua a consulta de exemplo por um `SELECT` somente leitura.
3. Mantenha os aliases normalizados apresentados no arquivo.
4. Reinicie a aplicação.

O arquivo aceita apenas uma consulta iniciada por `SELECT` ou `WITH`.

## Limites e desempenho

Variáveis principais do `.env`:

- `DB_MAX_ROWS`: máximo de parcelas carregadas por atualização.
- `DB_STATEMENT_TIMEOUT_MS`: timeout das consultas.
- `CACHE_TTL_SECONDS`: duração do cache em memória.
- `DB_SCHEMAS`: restringe a descoberta a schemas específicos.
- `DB_SSLMODE`: modo SSL do PostgreSQL.

Se `DB_MAX_ROWS` for atingido, o dashboard exibirá um aviso de truncamento.

## Estrutura

```text
backend/        API FastAPI, conexão e descoberta do banco
frontend/       HTML, CSS e JavaScript do dashboard
config/         exemplo de consulta SQL customizada
scripts/        diagnóstico do PostgreSQL
.env.example    configuração sem credenciais
Dockerfile      imagem da aplicação
docker-compose.yml
```

## Observação sobre “todos os clientes”

O dashboard financeiro consolida todos os clientes encontrados na fonte de títulos/parcelas. Além disso, tenta localizar separadamente o cadastro geral de clientes para exibir a quantidade total cadastrada, inclusive clientes sem parcelas na fonte financeira.
