# Listas baixadas à mão

Use esta pasta para os tribunais que o robô não consegue buscar sozinho, por exigirem captcha ou login (TJPR, TRF2, TJRN) ou por não terem exportação automática (TRT1, TRT2, TRT22 no GPrec).

1. Baixe a lista cronológica do ente no site do tribunal, em PDF, XLSX ou CSV.
2. Suba o arquivo em `manuais/{TRIBUNAL}/{UF}/{Nome do ente}.{pdf|xlsx|csv}`. Exemplos:
   - `manuais/TJPR/PR/Estado do Paraná.xlsx`
   - `manuais/TRT1/RJ/Município de Niterói.pdf`
3. A coleta roda sozinha quando um arquivo chega aqui e incorpora a lista na base.

O leitor procura as colunas de orçamento, valor, natureza e situação pelo nome. Para a lista ficar atualizada na base, troque o arquivo por uma versão nova sempre que baixar de novo. As listas trazem dados de credores, mas a base guarda só o total por orçamento.
