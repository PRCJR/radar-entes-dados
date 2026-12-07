"""Registro dos coletores por tribunal.

Cada coletor é um módulo com:
    TRIBUNAL = "TJPI"
    def coletar(log, limite=0) -> list[dict]
Cada item devolvido descreve a lista de UM ente naquele tribunal:
    {"tribunal", "uf", "esfera" ("E"|"M"|"D"), "nome", "ibge" (ou None),
     "data_lista" ("AAAA-MM-DD" ou None), "url", "valor_base" ("historico"|"atualizado"|None),
     "total_impresso" (ou None), "linhas": [{"ano", "valor", "natureza", "situacao"}]}
Para incluir um tribunal, crie o módulo e acrescente-o a COLETORES.
"""
from . import tjpi

COLETORES = {m.TRIBUNAL: m for m in (tjpi,)}
