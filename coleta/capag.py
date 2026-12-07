"""CAPAG dos municípios (Tesouro Nacional), lida da planilha pública mais recente.

Fonte: conjunto "capag-municipios" do Tesouro Transparente (CKAN). Usa a aba
"Prévia da CAPAG", que traz uma linha por município com a nota final, os três
indicadores e as notas parciais.
"""
from __future__ import annotations

import io
import re
import unicodedata
from datetime import date

import rede

CKAN = "https://www.tesourotransparente.gov.br/ckan/api/3/action/package_show?id=capag-municipios"
RE_DATA = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
NOTAS = {"A+", "A", "B+", "B", "C", "D"}


def _norm(s) -> str:
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def recurso_mais_recente() -> dict:
    pacote = rede.baixar_json(CKAN)["result"]
    candidatos = []
    for r in pacote.get("resources", []):
        if (r.get("format") or "").upper() not in ("XLSX", "XLS") and not str(r.get("url", "")).lower().endswith(".xlsx"):
            continue
        m = RE_DATA.search(r.get("name") or "")
        posicao = date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None
        candidatos.append((posicao or date.min, r.get("created") or "", r))
    if not candidatos:
        raise RuntimeError("nenhuma planilha XLSX no conjunto capag-municipios")
    candidatos.sort(key=lambda x: (x[0], x[1]))
    posicao, _, r = candidatos[-1]
    return {"url": r["url"], "nome": r.get("name"), "posicao": posicao.isoformat() if posicao != date.min else None}


def _num(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def ler_planilha(conteudo: bytes) -> dict:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
    aba = next((wb[n] for n in wb.sheetnames if _norm(n).startswith("previa")), None)
    if aba is None:
        raise RuntimeError(f"aba 'Prévia da CAPAG' não encontrada ({wb.sheetnames})")
    col, saida = None, {}
    for linha in aba.iter_rows(values_only=True):
        if col is None:
            nomes = [_norm(c) for c in linha]
            if any(n.startswith("codigo municipio") for n in nomes) and "capag" in nomes:
                col = {}
                for i, n in enumerate(nomes):
                    if n and n not in col:  # a primeira ocorrência de cada título
                        col[n] = i
            continue
        g = lambda nome: linha[col[nome]] if nome in col and col[nome] < len(linha) else None  # noqa: E731
        cod = g(next(n for n in col if n.startswith("codigo municipio")))
        try:
            cod = str(int(float(cod)))
        except (TypeError, ValueError):
            continue
        if len(cod) != 7:
            continue
        nota = str(g("capag") or "").strip().upper()
        origem = str(g("origem da nota final") or "")
        m = re.search(r"(20\d{2})", origem)
        saida[cod] = {
            "nome": g("nome_municipio"), "uf": g("uf"),
            "nota": nota if nota in NOTAS else (nota or None),
            "ind1": _num(g("indicador 1")), "nota1": g("nota 1"),
            "ind2": _num(g("indicador 2")), "nota2": g("nota 2"),
            "ind3": _num(g("indicador 3")), "nota3": g("nota 3"),
            "icf": g("icf"), "observacao": g("observacao"),
            "base": m.group(1) if m else None,
        }
    if col is None:
        raise RuntimeError("cabeçalho da aba 'Prévia da CAPAG' não reconhecido")
    return saida


def coletar(log) -> dict:
    rec = recurso_mais_recente()
    log(f"CAPAG: lendo {rec['nome']}")
    municipios = ler_planilha(rede.baixar(rec["url"], timeout=300))
    if len(municipios) < 5000:
        raise RuntimeError(f"CAPAG: só {len(municipios)} municípios lidos")
    return {"posicao": rec["posicao"], "planilha": rec["nome"], "url": rec["url"], "municipios": municipios}
