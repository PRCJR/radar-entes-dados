#!/usr/bin/env python3
"""Coleta as listas cronológicas dos tribunais e grava a base criptografada.

Saídas:
    dados/base.json.gz.enc   base completa (criptografada com RADAR_CHAVE)
    status.json              resumo técnico público: data, quantos entes por tribunal, erros
                             (sem nomes nem valores)

Uso:
    RADAR_CHAVE=... python3 coleta/coletar.py [--tribunais TJPI,...] [--limite N]

Fontes:
    1. os coletores automáticos (coleta/coletores/);
    2. os arquivos baixados à mão em manuais/{TRIBUNAL}/{UF}/{Nome do ente}.{pdf|zip|xlsx|xls|csv};
    3. a CAPAG dos municípios (planilha pública do Tesouro Nacional), por código IBGE.
Se um tribunal falhar por inteiro nesta rodada, os dados dele da rodada anterior são mantidos.
"""
from __future__ import annotations

import argparse
import re
import sys
import traceback
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import capag  # noqa: E402
import cripto  # noqa: E402
import rede  # noqa: E402
import fila_por_ano as fpa  # noqa: E402
from coletores import COLETORES  # noqa: E402

RAIZ = AQUI.parent
BASE = RAIZ / "dados" / "base.json.gz.enc"
SCHEMA = "radar-entes/base-v1"


def slug(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def registro_para_fila(reg: dict) -> dict:
    fila, cont = fpa.agregar(reg["linhas"])
    return {
        "tribunal": reg["tribunal"], "uf": reg["uf"], "esfera": reg.get("esfera"), "ibge": reg.get("ibge"),
        "nome": reg["nome"], "nome_na_fonte": reg.get("nome_na_fonte"), "data_lista": reg.get("data_lista"),
        "url": reg.get("url"), "valor_base": reg.get("valor_base"),
        "total_impresso": reg.get("total_impresso"),
        "total_lido": round(sum(b["pendente"] for b in fila.values()), 2),
        "contagens": cont, "linhas_nao_lidas": reg.get("linhas_nao_lidas", 0),
        "fila_por_ano": fila,
    }


def manuais(log) -> list[dict]:
    """manuais/{TRIBUNAL}/{UF}/{Nome do ente}.ext"""
    saida = []
    for arq in sorted((RAIZ / "manuais").glob("*/*/*")):
        if arq.suffix.lower() not in (".pdf", ".zip", ".xlsx", ".xls", ".csv", ".json", ".txt"):
            continue
        tribunal, uf = arq.parent.parent.name.upper(), arq.parent.name.upper()
        try:
            opts: dict = {}
            linhas, rel = fpa.ler(arq, opts)
            data = rel.get("data_lista")
            if data and "/" in data:
                d, m, a = data.split("/")
                data = f"{a}-{m}-{d}"
            nome = arq.stem.replace("_", " ").strip()
            saida.append({
                "tribunal": tribunal, "uf": uf, "esfera": "E" if nome.lower().startswith("estado") else "M",
                "ibge": None, "nome": nome, "nome_na_fonte": nome, "url": f"manuais/{tribunal}/{uf}/{arq.name}",
                "data_lista": data or datetime.fromtimestamp(arq.stat().st_mtime, timezone.utc).strftime("%Y-%m-%d"),
                "valor_base": opts.get("valor_base"), "total_impresso": rel.get("total_impresso"),
                "linhas": linhas, "linhas_nao_lidas": rel.get("qtd_linhas_nao_lidas", 0), "manual": True,
            })
        except Exception as exc:  # noqa: BLE001
            log(f"manual {tribunal}/{uf}: {type(exc).__name__}")
    return saida


def montar_entes(registros: list[dict]) -> list[dict]:
    """Junta os registros do mesmo ente vindos de tribunais diferentes."""
    entes: dict[str, dict] = {}
    for r in registros:
        chave = f"{r['uf']}-{r['ibge']}" if r.get("ibge") else f"{r['uf']}-{slug(r['nome'])}"
        e = entes.setdefault(chave, {"id": chave, "nome": r["nome"], "uf": r["uf"], "esfera": r.get("esfera"),
                                     "ibge": r.get("ibge"), "fontes": [], "fila_por_ano": {}, "fila_por_fonte": {}})
        e["fontes"].append({k: r.get(k) for k in ("tribunal", "data_lista", "url", "valor_base", "total_impresso",
                                                   "total_lido", "linhas_nao_lidas")}
                           | {"confere_total": (abs(r["total_impresso"] - r["total_lido"]) < 1.0)
                              if r.get("total_impresso") else None})
        e["fila_por_fonte"][r["tribunal"]] = r["fila_por_ano"]
        for ano, b in r["fila_por_ano"].items():
            alvo = e["fila_por_ano"].setdefault(ano, {})
            for k, v in b.items():
                alvo[k] = round(alvo.get(k, 0) + v, 2) if isinstance(v, float) else alvo.get(k, 0) + v
    for e in entes.values():
        e["fila_por_ano"] = dict(sorted(e["fila_por_ano"].items()))
    return sorted(entes.values(), key=lambda x: (x["uf"], x["nome"]))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tribunais", default=",".join(COLETORES))
    ap.add_argument("--limite", type=int, default=0, help="máximo de entes por tribunal (teste)")
    ap.add_argument("--sem-capag", action="store_true", help="não baixa a CAPAG nesta execução")
    a = ap.parse_args()

    agora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    erros: list[str] = []
    log = lambda msg: (erros.append(msg), print(msg, flush=True))  # noqa: E731

    anterior, capag_anterior = [], None
    if BASE.exists():
        try:
            velha = cripto.ler(str(BASE))
            anterior, capag_anterior = velha.get("registros", []), velha.get("capag")
        except Exception as exc:  # noqa: BLE001
            log(f"base anterior ilegível: {exc}")

    registros, por_tribunal = [], {}
    for nome in [t.strip().upper() for t in a.tribunais.split(",") if t.strip()]:
        mod = COLETORES.get(nome)
        if not mod:
            log(f"coletor inexistente: {nome}")
            continue
        try:
            brutos = mod.coletar(log, limite=a.limite)
            regs = [registro_para_fila(r) for r in brutos]
            status = "ok"
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            log(f"{nome}: falhou ({type(exc).__name__}: {str(exc)[:150]})")
            regs = [r for r in anterior if r["tribunal"] == nome and not r.get("manual")]
            status = "falhou; mantidos os dados da rodada anterior" if regs else "falhou"
        registros += regs
        datas = sorted(r["data_lista"] for r in regs if r.get("data_lista"))
        por_tribunal[nome] = {"status": status, "entes_com_lista": len(regs),
                              "data_lista_mais_antiga": datas[0] if datas else None,
                              "data_lista_mais_recente": datas[-1] if datas else None,
                              "totais_conferidos": sum(1 for r in regs if r.get("total_impresso")
                                                       and abs(r["total_impresso"] - r["total_lido"]) < 1.0)}

    regs_manuais = [registro_para_fila(r) for r in manuais(log)]
    registros += regs_manuais
    for r in regs_manuais:
        t = por_tribunal.setdefault(f"{r['tribunal']} (manual)", {"status": "ok", "entes_com_lista": 0})
        t["entes_com_lista"] += 1

    if a.sem_capag:
        dados_capag, status_capag = capag_anterior, {"status": "não rodou nesta execução"}
    else:
        try:
            dados_capag = capag.coletar(log)
            status_capag = {"status": "ok"}
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            log(f"CAPAG: falhou ({type(exc).__name__}: {str(exc)[:150]})")
            dados_capag = capag_anterior
            status_capag = {"status": "falhou; mantida a da rodada anterior" if capag_anterior else "falhou"}
    if dados_capag:
        status_capag.update({"posicao": dados_capag.get("posicao"), "municipios": len(dados_capag["municipios"])})

    base = {"schema": SCHEMA, "gerado_em": agora, "registros": registros, "entes": montar_entes(registros),
            "capag": dados_capag}
    BASE.parent.mkdir(parents=True, exist_ok=True)
    cripto.gravar(base, str(BASE))

    import json
    (RAIZ / "status.json").write_text(json.dumps({
        "gerado_em": agora, "entes_na_base": len(base["entes"]), "tribunais": por_tribunal, "capag": status_capag,
        "erros": [re.sub(r"https?://\S+", "<url>", e)[:200] for e in erros[:50]],
        "rede": rede.DIAGNOSTICO,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(base['entes'])} entes na base; {len(erros)} avisos.")


if __name__ == "__main__":
    main()
