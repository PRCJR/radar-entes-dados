# Radar de Entes · base de filas de precatórios

A fila de precatórios de cada ente devedor (estados, DF, municípios e suas autarquias), agregada por ano de orçamento. A skill `radar-de-entes` do Claude lê esta base para mostrar quanto está pendente em cada orçamento e em que ano cada orçamento deve ser pago.

A fonte é o Precaboy, que consolida as listas cronológicas publicadas pelos tribunais (TJs, TRFs e TRTs). As listas são públicas. Esta base guarda **só o agregado por orçamento**: nenhum nome de credor, CPF ou número de precatório.

## Arquivos

- `index.json`: um registro por ente.
  - Campos: `id`, `nome`, `uf`, `tipo`, `arquivo`, `data_lista_mais_antiga`, `tribunais`, `pendente_total`, `orcamento_mais_antigo`.
  - No topo, `gerado_em` e `falhas`.
- `entes/{UF}/{id}.json`: a fila do ente.
  - `fontes`: por tribunal, o nome do ente na fonte, a data da lista, o total de precatórios, o valor total e a cobertura.
  - `fila_por_ano`: soma de todos os tribunais, por orçamento. Campos: `pendente`, `qtd`, `alimentar`, `comum`, `suspenso`, `qtd_suspensa`, `pago`, `qtd_paga`.
  - `fila_por_fonte`: os mesmos números, separados por tribunal.
  - `lista_grande_pendente`: `true` quando o Precaboy ainda não calculou o resumo de uma fila muito grande.

Valores em reais, como informados pela fonte de cada tribunal. Algumas fontes usam valor histórico e outras, valor atualizado. Orçamentos até 2010 sem marcação de ativo ou suspenso entram como suspensos, a mesma regra do Precaboy.

Endereço para leitura:
`https://raw.githubusercontent.com/PRCJR/radar-entes-dados/main/index.json`

## Atualização

O GitHub Actions roda `exportador/exportar_filas.py` toda segunda-feira, e também pelo botão "Run workflow". O exportador:
1. lê a API do Precaboy, UF por UF;
2. pede só o resumo por orçamento de cada ente;
3. grava os arquivos e faz o commit quando algo mudou.

Para configurar, uma vez só:
1. No Precaboy, crie um usuário só para a exportação, com acesso de leitura.
2. No seu computador, rode `PRECABOY_FIREBASE_API_KEY=... python3 exportador/obter_refresh_token.py` e entre com esse usuário.
3. No repositório, em Settings → Secrets and variables → Actions, crie dois segredos:
   - `PRECABOY_FIREBASE_API_KEY`: a chave web do Firebase do app;
   - `PRECABOY_REFRESH_TOKEN`: o token gerado no passo 2.
4. Opcional: crie a variável `PRECABOY_API_URL`, se a API não estiver em `https://precaboy.web.app/api`.
5. Em Actions → "Atualizar base de filas", clique em "Run workflow" para a primeira carga.

Para um teste local rápido:
`PRECABOY_ID_TOKEN=... python3 exportador/exportar_filas.py --saida . --ufs PI --limite 5`

## Avisos

- O retrato é de cada lista na data da última sincronização. Confira `data_lista_mais_antiga` antes de usar.
- Cada tribunal mantém lista e rateio próprios. A soma por orçamento é uma visão consolidada do ente.
- A base é informativa e não substitui a consulta à lista oficial do tribunal para um precatório específico.
