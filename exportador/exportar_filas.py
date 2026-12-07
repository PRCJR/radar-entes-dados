#!/usr/bin/env python3
"""Exporta do Precaboy a fila de precatórios por ano de orçamento de cada ente.

Gera a base pública lida pela skill radar-de-entes:
    index.json                       lista de entes, com arquivo, data da lista e total pendente
    entes/{UF}/{id}.json             fila por orçamento do ente, somada e por tribunal

Só sai o agregado por orçamento (valor, quantidade, alimentar/comum, suspenso,
pago). Nenhum dado de credor ou de precatório individual é gravado.

Autenticação (variáveis de ambiente):
    PRECABOY_API_URL             padrão https://precaboy.web.app/api
    PRECABOY_ID_TOKEN            token de sessão (uso pontual, vale 1 hora)
  ou
    PRECABOY_FIREBASE_API_KEY    chave web do Firebase do app (pública por natureza)
    PRECABOY_REFRESH_TOKEN       refresh token de um usuário só de leitura (segredo)

Uso:
    python3 exportar_filas.py --saida <pasta-do-repositorio> [--ufs SP,RJ] [--limite 20]

Só usa a biblioteca padrão do Python.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "radar-entes/fila-v1"
UFS = ["BR", "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB",
       "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"]
LIMITE_LISTA = 1000  # limite do endpoint de busca de entes


class Sessao:
    def __init__(self) -> None:
        self.api = os.environ.get("PRECABOY_API_URL", "https://precaboy.web.app/api").rstrip("/")
        self.token = os.environ.get("PRECABOY_ID_TOKEN")
        self.token_em = time.time() if self.token else 0.0
        self.fixo = bool(self.token)

    def _renovar(self) -> None:
        chave = os.environ.get("PRECABOY_FIREBASE_API_KEY")
        refresh = os.environ.get("PRECABOY_REFRESH_TOKEN")
        if not (chave and refresh):
            sys.exit("Defina PRECABOY_ID_TOKEN ou PRECABOY_FIREBASE_API_KEY + PRECABOY_REFRESH_TOKEN.")
        dados = urllib.parse.urlencode({"grant_type": "refresh_token", "refresh_token": refresh}).encode()
        req = urllib.request.Request(f"https://securetoken.googleapis.com/v1/token?key={chave}", data=dados)
        with urllib.request.urlopen(req, timeout=30) as r:
            self.token = json.load(r)["id_token"]
        self.token_em = time.time()

    def get(self, caminho: str, params: dict | None = None):
        if not self.fixo and (not self.token or time.time() - self.token_em > 45 * 60):
            self._renovar()
        url = f"{self.api}{caminho}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        espera = float(os.environ.get("PRECABOY_ESPERA_INICIAL", "15"))
        for tentativa in range(6):
            req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self.token}",
                                                       "Accept": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) and tentativa < 5:
                    time.sleep(espera)  # Cloud Run frio ou sobrecarga
                    espera = min(espera * 2, 120)
                    continue
                if e.code == 401 and not self.fixo and tentativa < 5:
                    self._renovar()
                    continue
                raise
            except urllib.error.URLError:
                if tentativa < 5:
                    time.sleep(espera)
                    continue
                raise
        raise RuntimeError(f"falhou: {url}")


def lista(resp) -> list[dict]:
    if isinstance(resp, list):
        return resp
    if isinstance(resp, dict):
        for k in ("items", "entities", "results", "data"):
            if isinstance(resp.get(k), list):
                return resp[k]
    return []


def num(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def slug(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:90] or "ente"


def entes_da_uf(sess: Sessao, uf: str) -> list[dict]:
    achados = {str(e.get("id")): e for e in lista(sess.get("/calculator/entities",
                                                            {"query": "", "limit": LIMITE_LISTA, "uf": uf}))}
    if len(achados) >= LIMITE_LISTA:
        # a busca corta em 1000: completa consultando por letra
        for letra in "abcdefghijklmnopqrstuvwxyz":
            for e in lista(sess.get("/calculator/entities", {"query": letra, "limit": LIMITE_LISTA, "uf": uf})):
                achados.setdefault(str(e.get("id")), e)
    return [e for e in achados.values() if e.get("id") is not None]


def agregar(fontes: list[dict]) -> tuple[dict, dict, list[dict]]:
    """Soma o budget_summary de cada fonte por orçamento, como o Precaboy faz no dossiê."""
    total: dict[int, dict] = {}
    por_fonte: dict[str, dict] = {}
    meta = []
    for f in fontes:
        resumo = f.get("budget_summary") or []
        if not resumo:
            continue
        nome = str(f.get("source") or "FONTE")
        meta.append({
            "tribunal": nome,
            "nome_na_fonte": f.get("entity_name"),
            "data_lista": str(f.get("synced_at") or f.get("data_base") or f.get("updated_at") or "")[:10] or None,
            "total_precatorios": f.get("total_precatorios"),
            "valor_total": num(f.get("valor_total")) or num(f.get("valor_total_declarado")),
            "cobertura": f.get("coverage_scope"),
            "url": f.get("source_url"),
        })
        pf = por_fonte.setdefault(nome, {})
        for b in resumo:
            try:
                ano = int(b.get("orcamento"))
            except (TypeError, ValueError):
                continue
            qtd = num(b.get("quantidade")) or 0
            vt = num(b.get("valor_total"))
            ativo_qtd = num(b.get("active_quantidade"))
            ativo_val = num(b.get("active_valor_total"))
            susp_qtd = num(b.get("suspended_quantidade"))
            susp_val = num(b.get("suspended_valor_total"))
            # Regra do Precaboy: sem os campos ativo/suspenso, até 2010 conta como suspenso.
            # Se só um dos dois lados vier, o outro é o que sobra do total (evita contar duas vezes).
            if ativo_qtd is None and susp_qtd is None:
                ativo_qtd, susp_qtd = (qtd, 0) if ano >= 2011 else (0, qtd)
            elif ativo_qtd is None:
                ativo_qtd = max(0, qtd - susp_qtd)
            elif susp_qtd is None:
                susp_qtd = max(0, qtd - ativo_qtd)
            if ativo_val is None and susp_val is None:
                ativo_val, susp_val = ((vt or 0), 0) if ano >= 2011 else (0, (vt or 0))
            elif ativo_val is None:
                ativo_val = max(0.0, (vt or 0) - susp_val) if vt is not None else 0
            elif susp_val is None:
                susp_val = max(0.0, (vt or 0) - ativo_val) if vt is not None else 0
            linha = {
                "pendente": ativo_val or 0.0, "qtd": int(ativo_qtd or 0),
                "alimentar": num(b.get("alimentar_valor_total")) or 0.0,
                "comum": num(b.get("comum_valor_total")) or 0.0,
                "suspenso": susp_val or 0.0, "qtd_suspensa": int(susp_qtd or 0),
                "pago": num(b.get("paid_valor_total")) or 0.0, "qtd_paga": int(num(b.get("paid_quantidade")) or 0),
            }
            for destino in (pf.setdefault(ano, {}), total.setdefault(ano, {})):
                for k, v in linha.items():
                    destino[k] = round(destino.get(k, 0) + v, 2) if isinstance(v, float) else destino.get(k, 0) + v
    ordenar = lambda d: {str(a): d[a] for a in sorted(d)}
    return ordenar(total), {k: ordenar(v) for k, v in por_fonte.items()}, meta


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--saida", default=".")
    ap.add_argument("--ufs", default=",".join(UFS))
    ap.add_argument("--limite", type=int, default=0, help="máximo de entes por UF (teste)")
    ap.add_argument("--pausa", type=float, default=0.2)
    a = ap.parse_args()

    saida = Path(a.saida)
    sess = Sessao()
    agora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    indice, falhas = [], []

    for uf in [u.strip().upper() for u in a.ufs.split(",") if u.strip()]:
        entes = entes_da_uf(sess, uf)
        if a.limite:
            entes = entes[: a.limite]
        print(f"{uf}: {len(entes)} entes", flush=True)
        for e in entes:
            eid = str(e["id"])
            try:
                resp = sess.get(f"/calculator/entities/{urllib.parse.quote(eid, safe='')}/filas",
                                {"page": 1, "page_size": 1})
            except Exception as exc:  # noqa: BLE001
                falhas.append({"id": eid, "uf": uf, "erro": str(exc)[:200]})
                continue
            fontes = (resp or {}).get("sources") or []
            fila, por_fonte, meta = agregar(fontes)
            time.sleep(a.pausa)
            if not fila:
                continue
            nome = e.get("entity_name") or e.get("name") or eid
            arquivo = f"entes/{uf}/{slug(eid)}.json"
            datas = sorted(m["data_lista"] for m in meta if m.get("data_lista"))
            registro = {
                "schema": SCHEMA, "gerado_em": agora,
                "ente": {"id": eid, "nome": nome, "uf": uf, "tipo": e.get("ente_tipo")},
                "fontes": meta, "fila_por_ano": fila, "fila_por_fonte": por_fonte,
                "lista_grande_pendente": bool((resp or {}).get("mega_fila_pending")),
            }
            destino = saida / arquivo
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(json.dumps(registro, ensure_ascii=False, indent=1), encoding="utf-8")
            indice.append({
                "id": eid, "nome": nome, "uf": uf, "tipo": e.get("ente_tipo"), "arquivo": arquivo,
                "data_lista_mais_antiga": datas[0] if datas else None,
                "tribunais": [m["tribunal"] for m in meta],
                "pendente_total": round(sum(v["pendente"] for v in fila.values()), 2),
                "orcamento_mais_antigo": next((int(k) for k, v in fila.items() if v["pendente"] > 0), None),
            })

    (saida / "index.json").write_text(json.dumps(
        {"schema": SCHEMA, "gerado_em": agora, "total_entes": len(indice), "falhas": falhas, "entes": indice},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(indice)} entes exportados; {len(falhas)} falhas.")


if __name__ == "__main__":
    main()
