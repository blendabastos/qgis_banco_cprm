#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
atualizar_catalogo.py — Acrescenta ao catalogo.csv.gz as novidades do GEOSGB.

    python atualizar_catalogo.py

Atualiza o arquivo que o botao "Atualizar catalogo" busca no GitHub; depois de
rodar, falta o commit e o push. Usa a mesma leitura do site que o plugin
(geosgb.py), entao os dois nao divergem. So ACRESCENTA: as linhas que ja
existem saem como entraram.

Cada link e aberto antes de entrar. O que nao entregar arquivo fica de fora e
e listado, para uma proxima rodada tentar de novo.

Nao mexe no catalogo embutido no plugin, que e de `gerar_catalogo.py`.
"""

import csv
import gzip
import io
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from acervo_cprm import geosgb
from acervo_cprm.config import TIPOS_INCLUIDOS

CATALOGO = Path(__file__).resolve().parent / "catalogo.csv.gz"
NIVEIS = ("nivel_1", "nivel_2", "nivel_3", "nivel_4")

#: O catalogo completo guarda tambem os relatorios, que o plugin nao oferece.
TIPOS = TIPOS_INCLUIDOS + ("Relatório",)


def _abrir(url, dados=None, metodo=None):
    pedido = urllib.request.Request(
        url, data=dados, method=metodo,
        headers={"User-Agent": "QGIS Acervo CPRM"})
    return urllib.request.urlopen(pedido, timeout=60)


def buscar(url, dados=None):
    with _abrir(url, dados) as r:
        return r.read()


def medir(url):
    with _abrir(url, metodo="HEAD") as r:
        return int(r.headers.get("Content-Length") or 0)


def conferir(linha):
    """Levanta excecao se o link nao entregar um arquivo."""
    with _abrir(linha["link_download"]) as r:
        inicio = r.read(64)
    if inicio.lstrip()[:5].lower() in (b"<!doc", b"<html", b""):
        raise ValueError("o link devolve uma página, não o arquivo")


def completar(linha):
    """As colunas do catalogo completo que se deduzem das que o plugin usa."""
    pastas = [linha[n] for n in NIVEIS if linha[n]]
    linha.update(
        lote=" / ".join(pastas[:2]), caminho=" > ".join(pastas),
        tamanho_mb="%.2f" % (int(linha["tamanho_bytes"]) / 2**20),
        status="ok", tipo_origem="inferido",
        eh_sig="sim" if linha["tipo"] in ("SIG (Vetores)", "KML") else "nao")
    return linha


def resolver(item):
    try:
        linhas = geosgb.resolver(item, TIPOS, buscar, medir)
        for linha in linhas:
            conferir(linha)
        return item, [completar(linha) for linha in linhas], ""
    except Exception as e:                               # noqa: BLE001
        return item, [], str(e)


def main():
    texto = gzip.decompress(CATALOGO.read_bytes()).decode("utf-8-sig")
    leitor = csv.DictReader(io.StringIO(texto, newline=""))
    linhas, colunas = list(leitor), leitor.fieldnames
    conhecidos = {r["id"] for r in linhas}

    itens = geosgb.ler_arvore(buscar(geosgb.PAGINA).decode("utf-8", "replace"))
    novos = [i for i in itens if i.id not in conhecidos]
    print(f"{len(itens)} itens no site, {len(novos)} fora do catálogo")

    novas = []
    with ThreadPoolExecutor(4) as fila:
        for item, achadas, erro in fila.map(resolver, novos):
            novas.extend(achadas)
            if not achadas:
                print(f"  de fora: [{item.id}] {item.titulo[:70]} "
                      f"({erro or 'tipo desconhecido'})")
    if not novas:
        print("nada a acrescentar")
        return

    linhas.extend(novas)
    linhas.sort(key=lambda r: tuple(r[c] for c in NIVEIS + ("titulo",)))
    saida = io.StringIO(newline="")
    escritor = csv.DictWriter(saida, fieldnames=colunas, restval="")
    escritor.writeheader()
    escritor.writerows(linhas)
    # mtime=0: o mesmo catalogo da sempre o mesmo .gz, e o git nao se suja.
    CATALOGO.write_bytes(gzip.compress(
        saida.getvalue().encode("utf-8-sig"), 9, mtime=0))
    print(f"{len(novas)} linhas novas; {len(linhas)} no total")


if __name__ == "__main__":
    main()
