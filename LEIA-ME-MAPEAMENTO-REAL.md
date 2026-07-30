# Dashboard Sienge — mapeamento real do backup `sie_12125`

Esta atualização foi construída a partir do inventário de 2.169 tabelas/views e 6.305 relacionamentos do backup enviado.

## Fontes reais utilizadas

- `public.ecrctitulo`: títulos do contas a receber e cliente principal;
- `public.ecrcparcela`: parcelas, vencimentos, valores e saldo devedor;
- `public.ecrcbaixa`: baixas/recebimentos;
- `public.ecadcliente`, `ecadclifis`, `ecadclijur`, `ecadfonecliente`: cadastro e contatos;
- `public.ecrcclititulo`: cliente principal/participação no título;
- `public.ecrcunidade`: vínculo do título à unidade;
- `public.evndcontrato`, `evndclicontrato`, `evndunidadecontr`: contrato, cliente e unidade da venda;
- `public.evndunidade`, `ecadempreend`: unidade e empreendimento/obra;
- `public.evndtipocondicao`: tipo da parcela;
- `public.ecrchistnotcobranca`: última notificação registrada.

## Correções realizadas

1. O backend passa a respeitar `config/source.sql` antes da descoberta genérica.
2. A consulta usa os relacionamentos reais do backup.
3. O catálogo apresenta todos os clientes de `ecadcliente`, mesmo sem título financeiro.
4. O frontend não inventa datas de contato, próximas ações ou status de negociação.
5. O `.env` é lido com suporte a UTF-8 com/sem BOM.
6. A configuração do Windows grava o `.env` em UTF-8 sem BOM.

## Atualizar uma instalação existente

1. Pare o servidor com `Ctrl + C`.
2. Faça uma cópia de segurança da pasta atual.
3. Extraia o hotfix sobre a pasta do projeto e confirme a substituição.
4. **Não apague nem substitua seu `.env`.** O ZIP não contém credenciais.
5. Execute:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force
.\testar_consulta_real_windows.ps1
```

O teste deve informar a fonte `config/source.sql`, quantidade de parcelas, clientes, contratos e obras localizadas.

6. Depois execute:

```powershell
.\start_windows.bat
```

7. Abra `http://localhost:8000` e pressione `Ctrl + F5`.

## Arquivos de diagnóstico

- `runtime/consulta_real_resumo.json`: contagens e obras, sem nomes/CPF de clientes;
- `runtime/consulta_real_erro.txt`: erro SQL completo, quando houver;
- `runtime/real_data_preview.json`: pode conter dados pessoais e deve ser mantido privado.

## Critério financeiro usado

- Saldo em aberto: `ecrcparcela.vlsaldodevorig`;
- Valor original: `vlparcelaoriginal` ou `vloriginal`;
- Valor recebido principal: diferença entre valor original e saldo principal;
- Correção: `vlcorrecaoacumulada`;
- Juros embutidos: `vljuroemb`;
- Última notificação: `ecrchistnotcobranca`.

A consulta não inventa multa ou juros de mora atuais. O cálculo oficial atualizado até uma data específica pode depender das rotinas financeiras internas do Sienge e dos indexadores.

## Segurança

Troque a senha administrativa que foi compartilhada e crie um usuário PostgreSQL exclusivo com permissão somente de leitura (`SELECT`).
