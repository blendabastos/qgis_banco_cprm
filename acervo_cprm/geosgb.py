# -*- coding: utf-8 -*-
"""
geosgb.py — As novidades do acervo, lidas do proprio site do GEOSGB.

O catalogo do repositorio e uma fotografia: so muda quando alguem o gera de
novo. O SGB publica entre uma foto e outra — os projetos aerogeofisicos 1136 e
1137 estavam no site e "Atualizar catalogo" respondia que estava tudo em dia.

A pagina de downloads traz a arvore INTEIRA do acervo no HTML, com o ID de cada
arquivo. Comparar esses IDs com os do catalogo diz o que e novo; para cada
novidade, perguntamos ao site onde esta o arquivo. Medido em 29/12/2026: 5.308
itens no site contra 5.258 no catalogo, e a hierarquia lida daqui bate com a do
catalogo em todos os 5.258 que existem dos dois lados.

Nao importa nada de Qt nem do QGIS: a rede entra como funcao (ver
`tarefa_catalogo.py`), e por isso a leitura roda em teste puro.
"""

import json
import re
from html.parser import HTMLParser
from urllib.parse import quote, urlencode

PAGINA = "https://geosgb.sgb.gov.br/downloads.php"
CONSULTA = ("https://geosgb.sgb.gov.br/downloads/controller/"
            "ajx_arvoreDiretoriosController.php")
SERVIDOR = "https://gd.sgb.gov.br/"
RIGEO = "https://rigeo.sgb.gov.br/server/api/"      # nome e tamanho
ARQUIVO_RIGEO = "https://rigeo.sgb.gov.br/bitstreams/%s/download"

#: Abaixo disto a pagina mudou de formato, ou veio pela metade. Comparar com
#: uma arvore incompleta nao apaga nada, mas daria um "tudo em dia" falso.
MINIMO_DE_ITENS = 1000

_BITSTREAM = re.compile(r"/bitstreams/([0-9a-f-]{36})", re.I)
_HANDLE = re.compile(r"/handle/(\w+/\d+)", re.I)


class ItemDoSite:
    """Uma folha da arvore do site: o ID, o titulo e as pastas acima dela."""

    __slots__ = ("id", "titulo", "pastas")

    def __init__(self, id_, titulo, pastas):
        self.id = id_
        self.titulo = titulo
        self.pastas = tuple(pastas)

    def __repr__(self):
        return f"<ItemDoSite {self.id} {self.titulo[:40]!r}>"


# ─── A arvore ────────────────────────────────────────────────────────────────

class _LeitorDaArvore(HTMLParser):
    """
    Percorre a <div id="arquivos">.

    So ela: a mesma pagina repete os itens recentes numa coluna de novidades,
    sem a hierarquia. Os <li> do site nao sao fechados, entao quem marca o
    nivel e o <ul>: o texto que vem logo antes dele e o nome da pasta.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.itens = []
        self._div = 0
        self._pastas = []
        self._texto = ""
        self._id = None

    def _colher(self) -> str:
        texto = " ".join(self._texto.split())
        self._texto = ""
        return texto

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "div":
            if self._div:
                self._div += 1
            elif attrs.get("id") == "arquivos":
                self._div = 1
        if not self._div:
            return
        if tag == "ul":
            self._pastas.append(self._colher())
        elif tag == "li":
            self._texto = ""
        elif tag == "a" and attrs.get("data-arquivo"):
            self._texto = ""
            self._id = attrs["data-arquivo"].strip()

    def handle_endtag(self, tag):
        if not self._div:
            return
        if tag == "div":
            self._div -= 1
        elif tag == "ul":
            if self._pastas:
                self._pastas.pop()
            self._texto = ""
        elif tag == "a" and self._id:
            pastas = [p for p in self._pastas if p]
            if pastas and pastas[0] == "Downloads":      # a raiz do site
                pastas = pastas[1:]
            self.itens.append(ItemDoSite(self._id, self._colher(), pastas))
            self._id = None

    def handle_data(self, dados):
        if self._div:
            self._texto += dados


def ler_arvore(html: str) -> list:
    leitor = _LeitorDaArvore()
    leitor.feed(html)
    if len(leitor.itens) < MINIMO_DE_ITENS:
        raise ValueError("a página do GEOSGB não trouxe a árvore do acervo "
                         f"({len(leitor.itens)} itens)")
    return leitor.itens


# ─── O tipo ──────────────────────────────────────────────────────────────────

def tipo_de(titulo: str, caminho: str = "") -> str:
    """
    O tipo do arquivo, deduzido do titulo e do nome no servidor.

    O site nao entrega o tipo junto com a arvore. A ORDEM das perguntas
    importa: "Base (Vetores, Kmz e Geotif)" fala em Geotif e o SGB a classifica
    como vetor. Devolve "" quando nao da para saber.
    """
    t = titulo.lower()
    n = caminho.rsplit("/", 1)[-1].lower()
    if (re.match(r"(nota explicativa|relat[óo]rio|informe|atlas)\b", t)
            or re.search(r"_(relatorio|nota_explicativa)\.\w+$", n)):
        return "Relatório"
    if n.endswith((".las", ".laz")):
        return "Nuvem de pontos (LiDAR)"
    if n.endswith(".jp2"):
        return "Ortofoto/raster"
    if "vetores" in t or "_vetores" in n:
        return "SIG (Vetores)"
    if re.search(r"^\d{4}\W*xyz\b", t) or re.search(r"[-_]xyz\.\w+$", n):
        return "Geofísica-XYZ"
    if "geotif" in t:
        return "Geofísica-Geotiff"
    if re.search(r"\bkm[lz]\b", t) or re.search(r"_km[lz]\.\w+$", n):
        return "KML"
    if "xls" in n:
        return "Geoquímica-XLSX"
    if re.search(r"[-_.]csv\b", n):
        return "Geoquímica-CSV"
    if re.match(r"(mapas?|carta)\b", t) or n.endswith("_mapa.zip"):
        return "Mapa"
    return ""


# ─── O arquivo por tras de cada item ─────────────────────────────────────────

def _extensao(nome: str) -> str:
    return "." + nome.rsplit(".", 1)[1].lower() if "." in nome else ""


def _linha(item, tipo, nome, tamanho, link, origem, titulo=None) -> dict:
    pastas = (item.pastas + ("",) * 4)[:4]
    return {
        "id": item.id, "titulo": titulo or item.titulo,
        "nivel_1": pastas[0], "nivel_2": pastas[1],
        "nivel_3": pastas[2], "nivel_4": pastas[3],
        "tipo": tipo, "nome_arquivo": nome, "formato": _extensao(nome),
        "tamanho_bytes": str(tamanho or 0), "link_download": link,
        "origem": origem,
    }


def _arquivos_do_handle(handle: str, buscar) -> list:
    """[(nome, tamanho, uuid)] dos arquivos publicados num item do RiGeo."""
    item = json.loads(buscar(f"{RIGEO}pid/find?id={handle}"))
    pacotes = json.loads(buscar(
        f"{RIGEO}core/items/{item['uuid']}/bundles?size=100"))
    for p in pacotes.get("_embedded", {}).get("bundles", []):
        if p.get("name") != "ORIGINAL":      # licenca, miniatura e texto
            continue
        lista = json.loads(buscar(
            f"{RIGEO}core/bundles/{p['uuid']}/bitstreams?size=100"))
        return [(b["name"], b["sizeBytes"], b["uuid"])
                for b in lista.get("_embedded", {}).get("bitstreams", [])]
    return []


def resolver(item: ItemDoSite, tipos, buscar, medir) -> list:
    """
    As linhas de catalogo de uma novidade; lista vazia se nao interessa.

    `buscar(url, dados=None)` devolve o corpo da resposta e `medir(url)`, o
    tamanho do arquivo sem baixa-lo. Os dois levantam excecao em erro de rede.

    Tres casos, todos encontrados nas novidades reais:
      - sem link original: o arquivo esta no servidor do SGB;
      - link para um arquivo do RiGeo: nome e tamanho vem da API dele, porque
        perguntar o tamanho ao proprio link (HEAD) devolve o de uma pagina;
      - link para um item do RiGeo com varios arquivos (os 18 mapas do projeto
        1137): uma linha para cada, com o nome do arquivo no titulo.
    """
    tipo = tipo_de(item.titulo)
    if tipo and tipo not in tipos:
        return []                            # nem vale a consulta
    resposta = json.loads(buscar(CONSULTA, urlencode(
        {"acao": "verificaDownload", "idArquivo": item.id}).encode("ascii")))
    caminho = resposta.get("URL") or ""
    original = resposta.get("LINK_ORIGINAL_ARQUIVO") or ""
    tipo = tipo_de(item.titulo, caminho)
    if tipo not in tipos:
        return []

    nome = caminho.rsplit("/", 1)[-1]
    if not original:
        if not nome:
            raise ValueError("o site não informou o arquivo")
        link = SERVIDOR + quote(caminho)
        return [_linha(item, tipo, nome, medir(link), link, "gd")]

    achado = _BITSTREAM.search(original)
    if achado:
        dados = json.loads(buscar(f"{RIGEO}core/bitstreams/{achado.group(1)}"))
        # O site anuncia "..._MAPA.zip" para o que e um PDF: a extensao vem de
        # quem guarda o arquivo.
        if nome:
            nome = nome.rsplit(".", 1)[0] + _extensao(dados["name"])
        return [_linha(item, tipo, nome or dados["name"], dados["sizeBytes"],
                       ARQUIVO_RIGEO % achado.group(1), "rigeo")]

    achado = _HANDLE.search(original)
    if achado:
        arquivos = _arquivos_do_handle(achado.group(1), buscar)
        if not arquivos:
            raise ValueError("o item do RiGeo não tem arquivo")
        varios = len(arquivos) > 1
        return [_linha(item, tipo, n, t, ARQUIVO_RIGEO % u, "rigeo",
                       f"{item.titulo} — {n}" if varios else None)
                for n, t, u in arquivos]

    raise ValueError(f"link que não sei baixar: {original[:60]}")
