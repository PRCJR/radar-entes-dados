# Radar de Entes · coleta de filas de precatórios

Robôs que coletam as listas cronológicas de precatórios publicadas pelos tribunais e somam, por ente devedor e ano de orçamento, quanto está pendente. A skill `radar-de-entes` do Claude lê essa base para mostrar a fila por orçamento de cada ente e quando cada orçamento deve ser pago.

## Como funciona

- **Coleta:** o GitHub Actions roda `coleta/coletar.py` toda segunda-feira, quando alguém clica em "Run workflow" e sempre que um arquivo novo chega em `manuais/`.
- **Coletores:** cada tribunal tem o seu, em `coleta/coletores/`. O primeiro é o **TJPI**, que publica um PDF por ente.
- **Listas manuais:** os tribunais com captcha ou login entram pela pasta `manuais/` (veja `manuais/LEIAME.md`).
- **Base:** o resultado vai para `dados/base.json.gz.enc`, **criptografado**. Só a skill tem a chave.
- **Status:** `status.json` é público e traz só informação técnica: data, quantos entes cada tribunal trouxe e erros. Não traz nomes nem valores.
- **Falhas:** se um tribunal falhar por inteiro numa rodada, os dados dele da rodada anterior são mantidos.

A base guarda só o agregado por ente e orçamento (pendente, quantidade, alimentar/comum, suspensos), a data e o endereço de cada lista. Nenhum dado de credor nem número de processo.

## Configuração (uma vez)

Em Settings → Secrets and variables → Actions → New repository secret, crie `RADAR_CHAVE` com a chave da base. É a mesma chave que está dentro da skill. Sem ela, a coleta para antes de gravar qualquer coisa.

## Incluir um tribunal

1. Crie `coleta/coletores/{tribunal}.py` com `TRIBUNAL = "XXXX"` e `coletar(log, limite=0)`. O formato do retorno está descrito em `coleta/coletores/__init__.py`.
2. Acrescente o módulo em `COLETORES`.
3. Rode o workflow e confira o `status.json`.

## CAPAG dos municípios

A cada coleta o robô também baixa a planilha pública mais recente da CAPAG dos municípios (Tesouro Transparente, conjunto `capag-municipios`) e guarda a nota e os três indicadores de cada município, por código IBGE, dentro da mesma base criptografada.
