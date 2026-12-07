"""Criptografia da base com o openssl (AES-256-CBC, chave derivada por PBKDF2).

A mesma chamada abre o arquivo na skill. A chave vem da variável RADAR_CHAVE.
"""
from __future__ import annotations

import gzip
import json
import os
import subprocess

PARAMS = ["-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-md", "sha256"]


def _chave() -> str:
    chave = os.environ.get("RADAR_CHAVE", "").strip()
    if not chave:
        raise SystemExit("RADAR_CHAVE não definida: a base não é gravada sem criptografia.")
    return chave


def gravar(obj, caminho: str) -> None:
    bruto = gzip.compress(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)
    env = dict(os.environ, RADAR_CHAVE=_chave())
    r = subprocess.run(["openssl", "enc", "-e", *PARAMS, "-salt", "-pass", "env:RADAR_CHAVE", "-out", caminho],
                       input=bruto, env=env, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode()[:300])


def ler(caminho: str):
    env = dict(os.environ, RADAR_CHAVE=_chave())
    r = subprocess.run(["openssl", "enc", "-d", *PARAMS, "-pass", "env:RADAR_CHAVE", "-in", caminho],
                       env=env, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError("não foi possível abrir a base (chave errada?)")
    return json.loads(gzip.decompress(r.stdout).decode("utf-8"))
