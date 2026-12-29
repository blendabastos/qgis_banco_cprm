# -*- coding: utf-8 -*-
"""
catalogo.py — Leitura do catalogo de camadas SIG e montagem da arvore.

Nao importa nada de Qt nem do QGIS de proposito: assim roda em teste puro,
sem subir interface. O painel consome `Camada` e `No`; a origem dos dados
(arquivo embutido ou copia atualizada) fica escondida aqui.
"""

import csv
import gzip
import io
import re
import unicodedata
import zlib
from pathlib import Path

DADOS = Path(__file__).resolve().parent / "dados"
EMBUTIDO = DADOS / "catalogo_sig.csv.gz"

# A URL do catalogo atualizado mora em `config.PADROES`, e so la: havia uma
# copia aqui que ninguem lia, e duas fontes para o mesmo endereco e o tipo de
# coisa que so aparece no dia em que uma das duas e trocada.


def sem_acento(s: str) -> str:
    """Para a busca casar 'geologica' com 'Geológica'."""
    return "".join(c for c in unicodedata.normalize("NFD", s or "")
                   if unicodedata.category(c) != "Mn").casefold()


def bytes_legivel(n) -> str:
    """
    Tamanho em bytes como o usuario le: "365,6 MB".

    Fonte unica. Havia tres copias desta funcao — na ficha do catalogo, na
    tela de conversao e na barra de download — e elas ja formatavam o
    separador decimal de jeitos diferentes.
    """
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "?"
    if n <= 0:
        return "?"
    for unidade, limite in (("GB", 2**30), ("MB", 2**20), ("KB", 2**10)):
        if n >= limite:
            # O Python escreve 1,023.3; em portugues e 1.023,3.
            numero = f"{n/limite:,.1f}".translate(str.maketrans(",.", ".,"))
            return f"{numero} {unidade}"
    return f"{n} B"


#: O que o titulo anuncia, e o tipo do acervo que corresponde.
_ANUNCIADOS = (
    (re.compile(r"\bvetores\b", re.I), "SIG (Vetores)"),
    (re.compile(r"\bkm[lz]\b", re.I), "KML"),
    (re.compile(r"\bgeotif", re.I), "Geofísica-Geotiff"),
    (re.compile(r"\bxyz\b", re.I), "Geofísica-XYZ"),
)


def tipos_de(tipo: str, titulo: str) -> frozenset:
    """
    Todos os tipos por que se pode procurar este pacote.

    O SGB da UM tipo a cada pacote, mas 575 deles sao mistos: "Base (Vetores,
    Kmz e Geotif)" vem como vetor, e o filtro de Geotiff escondia as Cartas de
    Anomalias de todas as regioes menos o Norte do Mato Grosso.
    """
    return frozenset([tipo] + [t for regra, t in _ANUNCIADOS
                               if regra.search(titulo)])


class Camada:
    """Uma linha do catalogo: um pacote SIG baixavel."""

    # `_caixa` guarda a caixa de coordenadas deduzida do codigo da folha, pela
    # mesma razao de `_busca`: e cara de calcular e nao muda. False e "ainda
    # nao perguntei"; None e "perguntei e esta camada nao diz onde fica" — os
    # dois precisam ser distinguiveis, senao a camada sem codigo seria
    # reprocessada a cada filtragem, que e justamente o caso mais caro.
    __slots__ = ("id", "titulo", "pastas", "tipo", "nome_arquivo",
                 "formato", "tamanho_bytes", "link", "origem", "_busca",
                 "_caixa", "pasta_ambigua", "tipos")

    def __init__(self, linha: dict):
        self.id = (linha.get("id") or "").strip()
        self.titulo = (linha.get("titulo") or "").strip()
        self.pastas = tuple(
            p for p in (linha.get(f"nivel_{i}") for i in range(1, 5))
            if p and p.strip())
        self.tipo = (linha.get("tipo") or "").strip()
        self.tipos = tipos_de(self.tipo, self.titulo)
        self.nome_arquivo = (linha.get("nome_arquivo") or "").strip()
        self.formato = (linha.get("formato") or "").strip()
        try:
            self.tamanho_bytes = int(linha.get("tamanho_bytes") or 0)
        except ValueError:
            self.tamanho_bytes = 0
        self.link = (linha.get("link_download") or "").strip()
        self.origem = (linha.get("origem") or "").strip()
        # Indice de busca pre-calculado: filtrar 4.719 camadas a cada tecla
        # digitada nao pode custar normalizacao de acento toda vez.
        self._busca = sem_acento(" ".join(
            (self.titulo, self.nome_arquivo) + self.pastas))
        self._caixa = False        # nao calculada ainda; ver folhas.py
        self.pasta_ambigua = False  # ver marcar_pastas_ambiguas

    @property
    def tamanho_legivel(self) -> str:
        return bytes_legivel(self.tamanho_bytes)

    def casa(self, termo_normalizado: str) -> bool:
        return termo_normalizado in self._busca

    def __repr__(self):
        return f"<Camada {self.id} {self.titulo[:40]!r}>"


# ─── Nomes de pasta seguros no Windows ───────────────────────────────────────
# Primeiro truncar, so depois limpar as pontas. Na ordem inversa sobra espaco
# no fim do nome, e o Explorer nao abre nem apaga pastas assim.

_INVALIDOS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVADOS = {"CON", "PRN", "AUX", "NUL",
               *(f"COM{i}" for i in range(1, 10)),
               *(f"LPT{i}" for i in range(1, 10))}


def limpar_nome(nome: str, limite: int = 80) -> str:
    nome = unicodedata.normalize("NFC", nome or "")
    nome = _INVALIDOS.sub("-", nome)
    nome = " ".join(nome.split())
    if len(nome) > limite:
        nome = nome[:limite].rstrip()
        if " " in nome:
            nome = nome.rsplit(" ", 1)[0]
    nome = nome.strip(". ")
    if nome.upper() in _RESERVADOS:
        nome = "_" + nome
    return nome or "sem_nome"


#: Tamanho maximo do nome da pasta de um pacote, ID incluido.
LIMITE_PASTA = 80


def _raiz_do_arquivo(camada) -> str:
    nome = limpar_nome(camada.nome_arquivo or f"{camada.id}.zip", 90)
    return nome.rsplit(".", 1)[0] if "." in nome else nome


def pasta_sem_id(camada) -> str:
    """O nome da pasta ate a versao 1.1.0: so o do arquivo."""
    return limpar_nome(_raiz_do_arquivo(camada), LIMITE_PASTA)


def pasta_com_id(camada) -> str:
    """
    O nome da pasta de um download novo: o do arquivo mais o ID do GEOSGB.

    O ID cabe DENTRO do limite: quem encurta e o nome, e o caminho mais longo
    do acervo continua do tamanho que era.
    """
    sufixo = "_" + limpar_nome(camada.id, 20)
    return limpar_nome(_raiz_do_arquivo(camada),
                       LIMITE_PASTA - len(sufixo)) + sufixo


def marcar_pastas_ambiguas(camadas):
    """
    Marca as camadas que dividiam a pasta com outra ate a versao 1.1.0.

    Sao 24 no acervo: o SGB repetiu o nome do arquivo, ou ele so diferia depois
    do corte. Numa pasta dessas nao da para saber de quem e o conteudo, entao
    ela nao serve de resposta para nenhuma das duas. A comparacao ignora caixa
    porque o Windows ignora.
    """
    donos = {}
    for c in camadas:
        donos.setdefault(pasta_sem_id(c).lower(), []).append(c)
    for grupo in donos.values():
        for c in grupo:
            c.pasta_ambigua = len(grupo) > 1
    return camadas


# ─── Arvore ──────────────────────────────────────────────────────────────────

class No:
    """Pasta da arvore. Folhas carregam `camada`; galhos carregam `filhos`."""

    __slots__ = ("nome", "filhos", "camada", "pai")

    def __init__(self, nome: str, camada: Camada = None, pai: "No" = None):
        self.nome = nome
        self.camada = camada
        self.filhos = []
        self.pai = pai

    @property
    def eh_folha(self) -> bool:
        return self.camada is not None

    def contar(self) -> int:
        """Quantas camadas existem nesta subarvore."""
        if self.eh_folha:
            return 1
        return sum(f.contar() for f in self.filhos)

    def __repr__(self):
        return f"<No {self.nome!r} {len(self.filhos)} filhos>"


def montar_arvore(camadas) -> No:
    """
    Reconstroi a hierarquia do site a partir das colunas nivel_1..nivel_4.

    Duas camadas podem ter o mesmo titulo dentro da mesma pasta (o SIG e o KML
    da mesma folha, por exemplo), entao as folhas sao diferenciadas pelo tipo.
    """
    raiz = No("Acervo SIG")
    indice = {}
    for cam in camadas:
        atual = raiz
        acumulado = ()
        for parte in cam.pastas:
            acumulado += (parte,)
            no = indice.get(acumulado)
            if no is None:
                no = No(parte, pai=atual)
                indice[acumulado] = no
                atual.filhos.append(no)
            atual = no
        rotulo = cam.titulo
        if cam.tipo == "KML" and not rotulo.upper().startswith("KML"):
            rotulo = f"{rotulo} (KML)"
        atual.filhos.append(No(rotulo, camada=cam, pai=atual))
    return raiz


def filtrar(camadas, termo: str = "", tipos=None):
    """Filtra por texto (sem acento, sem caixa) e por tipo."""
    termo = sem_acento(termo.strip())
    resultado = []
    for cam in camadas:
        if tipos and cam.tipos.isdisjoint(tipos):
            continue
        if termo and not cam.casa(termo):
            continue
        resultado.append(cam)
    return resultado


# ─── Carga ───────────────────────────────────────────────────────────────────

def ler_csv(dados: bytes) -> list:
    texto = dados.decode("utf-8-sig")
    return marcar_pastas_ambiguas(
        [Camada(linha) for linha in csv.DictReader(io.StringIO(texto))])


def carregar(caminho: Path = None) -> list:
    """
    Le o catalogo. Aceita .csv.gz (o embutido) e .csv (uma copia atualizada).

    Se a copia atualizada existir mas estiver corrompida, cai para o embutido:
    um download interrompido nao pode deixar o plugin inutilizavel.
    """
    caminho = Path(caminho) if caminho else EMBUTIDO
    try:
        bruto = caminho.read_bytes()
        if caminho.suffix == ".gz" or bruto[:2] == b"\x1f\x8b":
            bruto = gzip.decompress(bruto)
        camadas = ler_csv(bruto)
        if camadas:
            return camadas
        raise ValueError("catalogo vazio")
    except Exception:
        if caminho != EMBUTIDO:
            return carregar(EMBUTIDO)
        raise


def assinatura_do_embutido() -> str:
    """Identifica o catalogo que veio com esta versao do plugin."""
    return "%08x" % zlib.crc32(EMBUTIDO.read_bytes())


def carregar_com_copia(copia: Path, assinatura: str) -> list:
    """
    O catalogo do painel: a copia de "Atualizar catalogo" mais o embutido.

    `assinatura` e a do embutido no momento em que a copia foi gravada. Se
    ainda e a mesma, a copia e a mais nova e vale sozinha. Se mudou, o plugin
    foi atualizado depois: manda o embutido, e da copia ficam so os itens que
    ele nao tem. Escolher um dos dois perderia dado de um lado ou do outro — a
    copia pode ter novidade do site que o embutido novo ainda nao traz.
    """
    copia = Path(copia)
    if not copia.exists():
        return carregar()
    camadas = carregar(copia)
    if assinatura == assinatura_do_embutido():
        return camadas
    base = carregar()
    conhecidos = {c.id for c in base}
    extras = [c for c in camadas if c.id not in conhecidos]
    if not extras:
        return base
    return marcar_pastas_ambiguas(
        sorted(base + extras, key=lambda c: (c.pastas, c.titulo)))


def filtrar_sig_do_catalogo_completo(dados: bytes) -> bytes:
    """
    Reduz o catalogo.csv completo (35 colunas, 5.258 linhas) as colunas e
    linhas que o plugin usa. E o que roda quando o usuario pede para atualizar
    o catalogo a partir do repositorio.

    O filtro e por TIPO, o mesmo de gerar_catalogo.py, e nao pela coluna
    `eh_sig`: ela responde "isto e dado geoespacial?", e desde que o plugin
    passou a oferecer a carta em PDF as duas perguntas deixaram de ser a
    mesma. Filtrar por eh_sig aqui deixava o catalogo atualizado menor que o
    embutido, e o usuario perdia as cartas ao clicar em "atualizar".

    Aceita o catalogo comprimido, reconhecido pelos bytes magicos e nao pela
    extensao da URL — mesma regra de `carregar`. Cru sao 5,3 MB; comprimido,
    472 KB. Quem esta em campo, que e quem mais usa este plugin, paga essa
    diferenca na franquia de dados.
    """
    from .config import COLUNAS_CATALOGO, TIPOS_INCLUIDOS
    if dados[:2] == b"\x1f\x8b":
        dados = gzip.decompress(dados)
    leitor = csv.DictReader(io.StringIO(dados.decode("utf-8-sig")))
    saida = io.StringIO()
    escritor = csv.DictWriter(saida, fieldnames=COLUNAS_CATALOGO,
                              extrasaction="ignore", lineterminator="\n")
    escritor.writeheader()
    n = 0
    for linha in leitor:
        if (linha.get("tipo") in TIPOS_INCLUIDOS
                and linha.get("status") == "ok"):
            escritor.writerow({c: linha.get(c, "") for c in COLUNAS_CATALOGO})
            n += 1
    if not n:
        raise ValueError("o catalogo baixado nao tem nenhuma camada conhecida")
    return saida.getvalue().encode("utf-8")


def _descomprimir(dados: bytes) -> str:
    if dados[:2] == b"\x1f\x8b":
        dados = gzip.decompress(dados)
    return dados.decode("utf-8-sig")


def ids_do_csv(dados: bytes) -> set:
    """
    Todos os IDs de um catalogo, INCLUSIVE os que o plugin nao oferece.

    Os relatorios e os links quebrados tambem ja foram vistos: sem eles aqui,
    cada atualizacao perguntaria ao site por mais de 500 itens a toa.
    """
    return {(linha.get("id") or "").strip()
            for linha in csv.DictReader(io.StringIO(_descomprimir(dados)))}


def linhas_por_id(dados: bytes) -> dict:
    saida = {}
    for linha in csv.DictReader(io.StringIO(_descomprimir(dados))):
        saida.setdefault((linha.get("id") or "").strip(), []).append(linha)
    return saida


def acrescentar(enxuto: bytes, novas: list) -> bytes:
    """
    Poe as linhas novas no catalogo enxuto, na ordem da arvore.

    A arvore do painel segue a ordem do arquivo; no fim dele, o projeto 1137
    apareceria depois do ultimo projeto, e nao ao lado do 1135.
    """
    if not novas:
        return enxuto
    from .config import COLUNAS_CATALOGO
    linhas = list(csv.DictReader(io.StringIO(_descomprimir(enxuto)))) + novas
    linhas.sort(key=lambda r: tuple(r.get(c) or "" for c in (
        "nivel_1", "nivel_2", "nivel_3", "nivel_4", "titulo")))
    saida = io.StringIO()
    escritor = csv.DictWriter(saida, fieldnames=COLUNAS_CATALOGO,
                              extrasaction="ignore", lineterminator="\n")
    escritor.writeheader()
    escritor.writerows(linhas)
    return saida.getvalue().encode("utf-8")
