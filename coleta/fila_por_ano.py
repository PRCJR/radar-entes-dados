#!/usr/bin/env python3
"""Agrega a lista cronológica de precatórios de um ente por ano de orçamento.

Lê um ou mais arquivos da lista cronológica (CSV, XLSX/XLS, PDF com texto,
JSON, TXT com CSV transcrito ou o .ZIP do TJSP) e devolve, por orçamento, o valor pendente, a
quantidade e a divisão entre alimentar e comum. A saída em JSON vai direto
para o campo "fila_por_ano" do radar.py.

Uso:
    python3 fila_por_ano.py lista_tj.pdf [lista_trt.csv ...] [opções]

Opções:
    --json                 imprime só o JSON (para colar no dados.json)
    --col-orcamento NOME   força a coluna do ano de orçamento
    --col-valor NOME       força a coluna do valor
    --col-natureza NOME    força a coluna da natureza
    --col-situacao NOME    força a coluna de situação/observações
    --valor-pos first|last em PDF, qual valor da linha usar (padrão: last)
    --valor-base historico|atualizado   informa o tipo de valor da lista

Linhas com situação "pago", "quitado", "cancelado", "excluído" ou "baixado"
são descartadas. Exceção: "preferencial: pago", "parcial" ou "saldo remanescente"
indicam que só a superpreferência foi paga, então a linha fica (contada em
"parcialmente_pagas"; o valor pode estar acima do saldo real). Linhas "suspenso"
entram à parte, sem somar no pendente.
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

ANO_MIN, ANO_MAX = 1988, 2040
RE_VALOR = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})*,\d{2})(?![\d,])")
RE_DATA = re.compile(r"\b\d{2}/\d{2}/\d{4}\b")
RE_CNJ = re.compile(r"\b\d{7}-?\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}\b")
RE_ANO = re.compile(r"(?<![\d/.-])((?:19|20)\d{2})(?![\d/.-])")
EXCLUIR = ("PAGO", "QUITAD", "CANCELAD", "EXCLUID", "BAIXAD", "LIQUIDAD")
SUSPENSO = ("SUSPENS",)
PARCIAL = ("PREFERENC", "PARCIAL", "SALDO REMANESC")  # só uma parte foi paga: o precatório segue na fila

SINONIMOS = {
    "orcamento": ["orcamento", "ano orcamento", "ano do orcamento", "exercicio", "ano orc", "orc", "ano"],
    "valor": ["valor atualizado", "saldo atualizado", "saldo", "valor atual", "valor de face", "valor total",
              "valor historico", "valor original", "valor"],
    "natureza": ["natureza", "tipo de credito", "tipo"],
    "situacao": ["situacao", "status", "observacoes", "observacao", "obs"],
}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


def num_br(s) -> float | None:
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return float(s)
    t = str(s).replace("R$", "").replace("\xa0", " ").strip()
    if not t:
        return None
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})*(,\d+)?", t) or re.fullmatch(r"-?\d+,\d+", t):
        t = t.replace(".", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def natureza_de(s) -> str | None:
    n = norm(s or "").upper()
    if "ALIM" in n:
        return "alimentar"
    if "COMUM" in n or "NAO ALIM" in n:
        return "comum"
    return None


def achar_coluna(headers: list[str], campo: str, forcada: str | None) -> str | None:
    hs = {norm(h): h for h in headers}
    if forcada:
        return hs.get(norm(forcada), forcada if forcada in headers else None)
    for sin in SINONIMOS[campo]:
        for hn, h in hs.items():
            if hn == sin:
                return h
    for sin in SINONIMOS[campo]:
        for hn, h in hs.items():
            if sin in hn and not (campo == "orcamento" and "apres" in hn):
                return h
    return None


def ano_de(v) -> int | None:
    if v is None:
        return None
    if isinstance(v, (int, float)) and ANO_MIN <= int(v) <= ANO_MAX:
        return int(v)
    m = RE_ANO.search(str(v))
    return int(m.group(1)) if m and ANO_MIN <= int(m.group(1)) <= ANO_MAX else None


def linhas_tabela(rows: list[dict], opts: dict, rel: dict) -> list[dict]:
    if not rows:
        return []
    headers = list(rows[0].keys())
    c_orc = achar_coluna(headers, "orcamento", opts.get("col_orcamento"))
    c_val = achar_coluna(headers, "valor", opts.get("col_valor"))
    c_nat = achar_coluna(headers, "natureza", opts.get("col_natureza"))
    c_sit = achar_coluna(headers, "situacao", opts.get("col_situacao"))
    rel["colunas"] = {"orcamento": c_orc, "valor": c_val, "natureza": c_nat, "situacao": c_sit}
    if c_val and not opts.get("valor_base"):
        if "histor" in norm(c_val) or "original" in norm(c_val):
            opts["valor_base"] = "historico"
        elif "atualiz" in norm(c_val) or "saldo" in norm(c_val):
            opts["valor_base"] = "atualizado"
    if not c_orc or not c_val:
        rel["erro"] = f"colunas não identificadas (cabeçalho: {headers}). Use --col-orcamento/--col-valor."
        return []
    out = []
    for r in rows:
        out.append({
            "ano": ano_de(r.get(c_orc)),
            "valor": num_br(r.get(c_val)),
            "natureza": natureza_de(r.get(c_nat)) if c_nat else None,
            "situacao": str(r.get(c_sit) or "") if c_sit else "",
        })
    return out


def ler_csv_texto(texto: str) -> list[dict]:
    texto = texto.strip().strip("`")
    if texto.lower().startswith("csv"):
        texto = texto[3:]
    amostra = texto[:2000]
    delim = ";" if amostra.count(";") >= amostra.count(",") / 2 else ","
    return list(csv.DictReader(io.StringIO(texto.strip()), delimiter=delim))


RE_BLOCO = re.compile(r"(?=Ordem de Pagamento:\s*\d+)")


def ler_blocos_tjsp(texto: str, opts: dict, rel: dict) -> list[dict]:
    """Lista do TJSP/DEPRE ("Lista de precatórios pendentes de pagamento"): um bloco por precatório,
    com "Ordem Orçamentária: N/AAAA", "Valor atualizado: X" e "Suspenso? S/N"."""
    opts.setdefault("valor_base", "atualizado")
    m = re.search(r"pendentes de pagamento\s+em\s+(\d{2}/\d{2}/\d{4})", texto, re.I)
    if m:
        rel["data_lista"] = m.group(1)
    rel["formato"] = "TJSP (blocos por precatório)"
    out, sem = [], 0
    for b in RE_BLOCO.split(texto):
        if not re.match(r"Ordem de Pagamento:", b):
            continue
        orc = re.search(r"Ordem\s+Or[çc]ament[áa]ria:\s*\d+\s*/\s*(\d{4})", b)
        val = re.search(r"Valor\s+atualizado:\s*(\d{1,3}(?:\.\d{3})*,\d{2})", b, re.I)
        if not orc or not val:
            sem += 1
            continue
        nat = re.search(r"Natureza:\s*([^\n]+)", b)
        sus = re.search(r"Suspenso\?\s*([SN])", b, re.I)
        out.append({"ano": int(orc.group(1)), "valor": num_br(val.group(1)),
                    "natureza": natureza_de(nat.group(1) if nat else ""),
                    "situacao": "SUSPENSO" if sus and sus.group(1).upper() == "S" else ""})
    rel["qtd_linhas_nao_lidas"] = sem
    rel["linhas_nao_lidas"] = []
    return out


def ler_pdf(caminho: Path, opts: dict, rel: dict) -> list[dict]:
    import pdfplumber

    out, descartadas, total_impresso = [], [], None
    with pdfplumber.open(caminho) as pdf:
        texto = "\n".join((p.extract_text() or "") for p in pdf.pages)
    if re.search(r"Ordem\s+Or[çc]ament[áa]ria:", texto):
        return ler_blocos_tjsp(texto, opts, rel)
    if re.search(r"valor\s+hist", norm(texto)) and not opts.get("valor_base"):
        opts["valor_base"] = "historico"
    m = re.search(r"atualizada em:?\s*(\d{2}/\d{2}/\d{4})", texto, re.I)
    if m:
        rel["data_lista"] = m.group(1)
    for linha in texto.splitlines():
        valores = RE_VALOR.findall(linha)
        if not valores:
            continue
        limpa = RE_CNJ.sub(" ", RE_DATA.sub(" ", linha))
        anos = [int(a) for a in RE_ANO.findall(limpa) if ANO_MIN <= int(a) <= ANO_MAX]
        if len(anos) != 1:
            so_valor = re.fullmatch(r"\s*(R\$\s*)?\d{1,3}(\.\d{3})*,\d{2}\s*", linha) or "TOTAL" in linha.upper()
            if so_valor and len(valores) == 1:
                total_impresso = num_br(valores[0])
            else:
                descartadas.append(linha.strip())
            continue
        v = valores[-1] if opts.get("valor_pos", "last") == "last" else valores[0]
        out.append({"ano": anos[0], "valor": num_br(v), "natureza": natureza_de(linha), "situacao": linha})
    rel["linhas_nao_lidas"] = descartadas[:15]
    rel["qtd_linhas_nao_lidas"] = len(descartadas)
    if total_impresso is not None:
        rel["total_impresso"] = total_impresso
    return out


def ler(caminho: Path, opts: dict) -> tuple[list[dict], dict]:
    rel: dict = {"arquivo": caminho.name}
    suf = caminho.suffix.lower()
    if suf == ".zip":  # o TJSP entrega a lista num .ZIP com um PDF dentro
        import tempfile
        import zipfile
        linhas: list[dict] = []
        with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(caminho) as z:
            for nome in z.namelist():
                alvo = Path(nome).name
                if Path(alvo).suffix.lower() not in (".pdf", ".xlsx", ".xls", ".csv", ".json", ".txt"):
                    continue
                destino = Path(tmp) / alvo
                destino.write_bytes(z.read(nome))
                sub, r = ler(destino, opts)
                linhas += sub
                for k in ("data_lista", "formato", "total_impresso"):
                    if r.get(k) and not rel.get(k):
                        rel[k] = r[k]
                rel["qtd_linhas_nao_lidas"] = rel.get("qtd_linhas_nao_lidas", 0) + r.get("qtd_linhas_nao_lidas", 0)
        return linhas, rel
    if suf == ".pdf":
        return ler_pdf(caminho, opts, rel), rel
    if suf in (".xlsx", ".xlsm", ".xls"):
        import pandas as pd
        df = pd.read_excel(caminho, dtype=object)
        # cabeçalho pode não estar na primeira linha
        if achar_coluna([str(c) for c in df.columns], "valor", opts.get("col_valor")) is None:
            bruto = pd.read_excel(caminho, header=None, dtype=object)
            for i in range(min(30, len(bruto))):
                cab = [str(x) for x in bruto.iloc[i].tolist()]
                if achar_coluna(cab, "valor", None) and achar_coluna(cab, "orcamento", None):
                    df = pd.read_excel(caminho, header=i, dtype=object)
                    break
        rows = [{str(k): v for k, v in r.items()} for r in df.to_dict("records")]
        return linhas_tabela(rows, opts, rel), rel
    if suf == ".json":
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        if isinstance(dados, dict):
            dados = next((v for v in dados.values() if isinstance(v, list)), [])
        return linhas_tabela(dados, opts, rel), rel
    texto = caminho.read_text(encoding="utf-8", errors="replace")
    if re.search(r"Ordem\s+Or[çc]ament[áa]ria:", texto):
        return ler_blocos_tjsp(texto, opts, rel), rel
    return linhas_tabela(ler_csv_texto(texto), opts, rel), rel


def agregar(linhas: list[dict]) -> tuple[dict, dict]:
    por_ano: dict[int, dict] = defaultdict(lambda: {"pendente": 0.0, "qtd": 0, "alimentar": 0.0, "comum": 0.0,
                                                    "sem_natureza": 0.0})
    cont = {"lidas": 0, "excluidas": 0, "suspensas": 0, "suspenso_valor": 0.0, "sem_ano_ou_valor": 0,
            "parcialmente_pagas": 0}
    for l in linhas:
        sit = norm(l.get("situacao") or "").upper()
        if l["ano"] is None or l["valor"] is None:
            cont["sem_ano_ou_valor"] += 1
            continue
        parcial = any(x in sit for x in PARCIAL)
        if parcial:
            cont["parcialmente_pagas"] += 1
        elif any(x in sit for x in EXCLUIR):
            cont["excluidas"] += 1
            continue
        if any(x in sit for x in SUSPENSO):
            cont["suspensas"] += 1
            cont["suspenso_valor"] += l["valor"]
            continue
        b = por_ano[l["ano"]]
        b["pendente"] += l["valor"]
        b["qtd"] += 1
        b[l["natureza"] or "sem_natureza"] += l["valor"]
        cont["lidas"] += 1
    saida = {}
    for a in sorted(por_ano):
        b = por_ano[a]
        saida[str(a)] = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in b.items()
                         if not (k == "sem_natureza" and v == 0)}
    return saida, cont


def brl(v: float) -> str:
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def main() -> None:
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        sys.exit(1)
    opts: dict = {}
    arquivos = []
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("--col-") or a in ("--valor-pos", "--valor-base"):
            opts[a[2:].replace("-", "_")] = args[i + 1]
            i += 2
            continue
        if a != "--json":
            arquivos.append(Path(a))
        i += 1

    todas, relatorios = [], []
    for arq in arquivos:
        linhas, rel = ler(arq, opts)
        sub, cont = agregar(linhas)
        rel.update(cont)
        rel["total_lido"] = round(sum(b["pendente"] for b in sub.values()), 2)
        if rel.get("total_impresso"):
            rel["confere_com_total_impresso"] = abs(rel["total_lido"] - rel["total_impresso"]) < 1.0
        relatorios.append(rel)
        todas.extend(linhas)

    fila, cont = agregar(todas)
    datas = [r["data_lista"] for r in relatorios if r.get("data_lista")]
    def chave(dt):
        d_, m_, a_ = dt.split("/")
        return (int(a_), int(m_), int(d_))
    resultado = {
        "fila_por_ano": fila,
        "fila_data": min(datas, key=chave) if datas else None,  # a mais antiga entre as listas
        "fila_valor_base": opts.get("valor_base", "não informado"),
        "fila_total": round(sum(b["pendente"] for b in fila.values()), 2),
        "fila_fontes": relatorios,
    }
    if "--json" in sys.argv:
        print(json.dumps(resultado, ensure_ascii=False, indent=2))
        return
    print(f"Valor da lista: {resultado['fila_valor_base']}")
    print(f"{'Orçamento':>9} | {'Qtd':>5} | {'Pendente':>22} | Alimentar")
    for a, b in fila.items():
        pa = b["alimentar"] / b["pendente"] if b["pendente"] else 0
        print(f"{a:>9} | {b['qtd']:>5} | {brl(b['pendente']):>22} | {pa:.0%}")
    print(f"{'Total':>9} | {sum(b['qtd'] for b in fila.values()):>5} | {brl(resultado['fila_total']):>22}")
    for r in relatorios:
        print("\n" + json.dumps(r, ensure_ascii=False))


if __name__ == "__main__":
    main()
