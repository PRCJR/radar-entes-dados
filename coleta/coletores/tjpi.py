"""TJPI: um PDF de ordem cronológica por ente, em endereço previsível pelo código IBGE.

https://www.tjpi.jus.br/sapre/static/listas/ordem_cronologica_ente_{codigo}.pdf
Colunas: ordem, origem, natureza, data de apresentação, orçamento, nº do precatório,
valor histórico e observações. O PDF imprime o total, usado para conferência.
"""
from __future__ import annotations

import os
import re
import tempfile

import fila_por_ano as fpa
import rede

TRIBUNAL = "TJPI"
URL = "https://www.tjpi.jus.br/sapre/static/listas/ordem_cronologica_ente_{codigo}.pdf"
IBGE_MUNICIPIOS = "https://servicodados.ibge.gov.br/api/v1/localidades/estados/PI/municipios"
CODIGOS_ESTADO = ["22", "2200000"]  # o código usado para o Estado do Piauí ainda não foi confirmado


def _iso(data_br: str | None) -> str | None:
    if not data_br:
        return None
    d, m, a = data_br.split("/")
    return f"{a}-{m}-{d}"


def _ler_pdf(conteudo: bytes) -> tuple[list[dict], dict, str | None, str | None]:
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(conteudo)
        caminho = f.name
    try:
        opts: dict = {}
        linhas, rel = fpa.ler(fpa.Path(caminho), opts)
        import pdfplumber
        with pdfplumber.open(caminho) as pdf:
            texto = (pdf.pages[0].extract_text() or "") if pdf.pages else ""
    finally:
        os.unlink(caminho)
    m = re.search(r"ENTE DEVEDOR:\s*(.+)", texto)
    nome = m.group(1).strip() if m else None
    return linhas, rel, opts.get("valor_base"), nome


def coletar(log, limite: int = 0) -> list[dict]:
    municipios = rede.baixar_json(IBGE_MUNICIPIOS)
    alvos = [{"codigo": c, "esfera": "E", "ibge": "22", "nome": "Estado do Piauí"} for c in CODIGOS_ESTADO]
    alvos += [{"codigo": str(m["id"]), "esfera": "M", "ibge": str(m["id"]), "nome": f"Município de {m['nome']}"}
              for m in municipios]
    if limite:
        alvos = alvos[: limite + len(CODIGOS_ESTADO)]
    saida, estado_achado, falhas_seguidas = [], False, 0
    for a in alvos:
        if falhas_seguidas >= 5:
            log(f"{TRIBUNAL}: o site recusou {falhas_seguidas} consultas seguidas; coleta interrompida")
            break
        if a["esfera"] == "E" and estado_achado:
            continue
        url = URL.format(codigo=a["codigo"])
        try:
            pdf = rede.baixar(url)
        except rede.NaoEncontrado:
            falhas_seguidas = 0
            continue
        except Exception as exc:  # noqa: BLE001
            falhas_seguidas += 1
            log(f"{TRIBUNAL} {a['codigo']}: {type(exc).__name__}")
            continue
        falhas_seguidas = 0
        linhas, rel, valor_base, nome_pdf = _ler_pdf(pdf)
        if a["esfera"] == "E":
            estado_achado = True
        saida.append({
            "tribunal": TRIBUNAL, "uf": "PI", "esfera": a["esfera"], "ibge": a["ibge"],
            "nome": a["nome"], "nome_na_fonte": nome_pdf,
            "data_lista": _iso(rel.get("data_lista")), "url": url, "valor_base": valor_base,
            "total_impresso": rel.get("total_impresso"), "linhas": linhas,
            "linhas_nao_lidas": rel.get("qtd_linhas_nao_lidas", 0),
        })
    log(f"{TRIBUNAL}: {len(saida)} listas lidas de {len(alvos)} entes consultados")
    return saida
