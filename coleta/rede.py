"""Acesso HTTP dos coletores: identificação, novas tentativas e pausa entre pedidos."""
from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request

AGENTE = "radar-entes-dados/1.0 (+https://github.com/PRCJR/radar-entes-dados)"


class NaoEncontrado(Exception):
    pass


# primeiros problemas de rede de cada execução, para o status.json
DIAGNOSTICO: list[str] = []


def _anotar(url: str, motivo: str) -> None:
    if len(DIAGNOSTICO) < 8:
        DIAGNOSTICO.append(f"{url.split('/')[2]}: {motivo}")


def baixar(url: str, tentativas: int = 3, pausa: float = 2.0, timeout: int = 90) -> bytes:
    espera = 10.0
    for i in range(tentativas):
        req = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept": "*/*"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                dados = r.read()
            time.sleep(pausa)  # educação com o servidor do tribunal
            return dados
        except urllib.error.HTTPError as e:
            if e.code == 404:
                time.sleep(pausa)
                raise NaoEncontrado(url) from e
            _anotar(url, f"HTTP {e.code}")
            if e.code in (429, 500, 502, 503, 504) and i < tentativas - 1:
                time.sleep(espera)
                espera *= 2
                continue
            raise
        except (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError) as e:
            _anotar(url, type(e).__name__)
            if i < tentativas - 1:
                time.sleep(espera)
                espera *= 2
                continue
            raise
    raise RuntimeError(f"falhou: {url}")


def baixar_json(url: str, **kw):
    return json.loads(baixar(url, **kw).decode("utf-8"))
