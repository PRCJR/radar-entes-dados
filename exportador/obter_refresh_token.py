#!/usr/bin/env python3
"""Gera o refresh token do usuário de exportação do Precaboy (rodar uma vez, no seu computador).

Crie no Precaboy um usuário só para a exportação, com acesso de leitura. Rode:
    PRECABOY_FIREBASE_API_KEY=... python3 obter_refresh_token.py
Digite o e-mail e a senha desse usuário. O refresh token impresso vai para o
segredo PRECABOY_REFRESH_TOKEN do repositório no GitHub. Não grave a senha nem
o token em nenhum arquivo do repositório.
"""
import getpass
import json
import os
import sys
import urllib.error
import urllib.request

chave = os.environ.get("PRECABOY_FIREBASE_API_KEY") or input("Chave web do Firebase do Precaboy: ").strip()
email = input("E-mail do usuário de exportação: ").strip()
senha = getpass.getpass("Senha: ")
corpo = json.dumps({"email": email, "password": senha, "returnSecureToken": True}).encode()
req = urllib.request.Request(
    f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={chave}",
    data=corpo, headers={"Content-Type": "application/json"})
try:
    with urllib.request.urlopen(req, timeout=30) as r:
        print("\nRefresh token (guarde como segredo PRECABOY_REFRESH_TOKEN):\n")
        print(json.load(r)["refreshToken"])
except urllib.error.HTTPError as e:
    sys.exit(f"Falhou: {e.read().decode()[:300]}")
