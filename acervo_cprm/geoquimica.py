# -*- coding: utf-8 -*-
"""
geoquimica.py — Junta a planilha de analises ao shape das amostras.

Dos 337 pacotes de resultados analiticos do acervo, 205 trazem um shapefile
com o ponto de cada amostra e, A PARTE, as planilhas com o que o laboratorio
mediu. O shape tem a coordenada e a ficha de campo; a planilha tem as
concentracoes. Nenhuma das 670 abas desses pacotes traz coordenada — sem
juntar as duas coisas, a concentracao nao tem lugar no mapa.

Tudo aqui foi medido no acervo inteiro (207 shapes, 1.178 abas, 862 mil linhas
com dado), e duas coisas que pareciam obvias em cinco pacotes eram falsas:

A CHAVE E O NUMERO DE LABORATORIO, nao o de campo.

    numero de laboratorio   casa 99,98% das linhas   ambiguo em 0,01%
    numero de campo         casa 97,80% das linhas   ambiguo em 6,44%

O numero de campo se repete no shape em 119 dos 207 pacotes: a mesma amostra
de campo virou mais de uma amostra de laboratorio, e a unica coisa que muda
entre as feicoes repetidas e o numero de laboratorio. Casar por campo ali
poria a analise no ponto certo com a ficha errada — ou, quando as feicoes tem
coordenadas diferentes, no ponto errado.

A AMOSTRA SE REPETE NA PLANILHA, e nao so por abertura. Em 711 das 1.089 abas
ha mais de uma linha por amostra: cada abertura e cada leitura do laboratorio
e uma linha, com os elementos que aquele metodo mediu. E em 314 abas ate o
trio amostra + abertura + leitura se repete — o que distingue as linhas e o
numero de laboratorio, o job ou o lote.

Por isso a saida e UM PONTO POR LINHA DA PLANILHA, com ABERTURA e LEITURA
preservadas: nenhuma repeticao precisa ser desempatada, e nenhum valor de um
metodo e misturado com o de outro. O mesmo elemento medido por dois metodos
da valores diferentes em 516 abas ("< 2" numa leitura, "ND" na outra) —
achatar em uma linha por amostra obrigaria a escolher um.

Nao importa Qt. O GDAL so e importado dentro das funcoes que leem e gravam,
para o casamento em si (`Indice`, `casar`) rodar em teste puro.
"""

import os
import re
import unicodedata
from pathlib import Path

from .config import SUFIXO_ANALISES

# ─── As colunas-chave ────────────────────────────────────────────────────────

#: O numero de campo e o de laboratorio, nas grafias que o acervo usa.
#:
#: Aplicadas ao nome SEM acento e em minuscula. Levantado nas 1.178 abas e
#: nos 207 shapes: seis grafias para campo e oito para laboratorio —
#: Num_Campo, NUM_CAMPO, num_campo, NÚMERO_DE_CAMPO, NUMERO_DE_CAMPO e
#: "NÚMERO DE CAMPO" com espaco; num_Lab, NÚMERO_DE_LABORATÓRIO... Nenhuma aba
#: tem duas colunas que casem com a mesma expressao.
#:
#: Ancoradas nas duas pontas de proposito. Solta, a de laboratorio casaria com
#: "LABORATÓRIO" (o NOME do laboratorio, coluna que existe em 400 e tantas
#: abas) e a de campo com "Obs_campo".
RE_CAMPO = re.compile(r"^n(um(ero)?)?[\s_.]*(de[\s_]*)?campo$")
RE_LAB = re.compile(r"^n(um(ero)?)?[\s_.]*(de[\s_]*)?lab(oratorio)?$")


def normalizar_nome(nome) -> str:
    """Nome de coluna sem acento, sem caixa e sem espaco sobrando."""
    s = unicodedata.normalize("NFD", str(nome or ""))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", s).strip().lower()


def colunas_chave(nomes) -> tuple:
    """
    (coluna_de_campo, coluna_de_laboratorio) entre os nomes dados.

    Cada uma e o nome ORIGINAL da coluna, ou None se nao houver. O nome
    original importa: ha " LEITURA" e "Ag_ppm " com espaco no acervo, e e por
    ele que o valor e lido depois.
    """
    campo = lab = None
    for nome in nomes:
        n = normalizar_nome(nome)
        if campo is None and RE_CAMPO.match(n):
            campo = nome
        elif lab is None and RE_LAB.match(n):
            lab = nome
    return campo, lab


# ─── As chaves ───────────────────────────────────────────────────────────────

def chave(valor) -> str:
    """
    O valor de uma chave como ele e comparado: sem espaco, em maiuscula.

    O espaco nao e detalhe: 17 abas trazem o numero de laboratorio com espaco
    no fim ("JAV906  ") e o shape do mesmo pacote sem. Comparado cru, nada
    casaria e a planilha inteira ficaria de fora.
    """
    if valor is None:
        return ""
    return re.sub(r"\s+", "", str(valor)).upper()


def chave_frouxa(valor) -> str:
    """
    A chave so com letras e numeros, e os numeros sem zero a esquerda.

    "4264-FB-S-472" na planilha e "4264-FB-S-0472" no shape sao a mesma
    amostra. Em 6 abas o numero de campo so casa assim. E a ULTIMA tentativa,
    depois da chave exata: afrouxar de saida trocaria precisao por alcance sem
    necessidade.
    """
    partes = re.findall(r"[A-Z]+|\d+", chave(valor))
    return "-".join((p.lstrip("0") or "0") if p.isdigit() else p
                    for p in partes)


# ─── O indice do shape ───────────────────────────────────────────────────────

class Indice:
    """
    As amostras de um shape, achaveis por laboratorio e por campo.

    `amostras` e uma lista de (fid, campo, lab, xy). Guarda LISTA de fids por
    chave, e nao um fid so, porque a chave se repete — e e a repeticao que diz
    quando um casamento e ambiguo.
    """

    def __init__(self, amostras):
        self.xy = {}
        self.campo_de = {}
        self.por_lab = {}
        self.por_campo = {}
        self.por_campo_frouxo = {}
        for fid, campo, lab, xy in amostras:
            self.xy[fid] = xy
            c, b = chave(campo), chave(lab)
            self.campo_de[fid] = c
            if b:
                self.por_lab.setdefault(b, []).append(fid)
            if c:
                self.por_campo.setdefault(c, []).append(fid)
                self.por_campo_frouxo.setdefault(
                    chave_frouxa(c), []).append(fid)

    def __len__(self):
        return len(self.xy)

    def mesmo_ponto(self, fids) -> bool:
        """As feicoes dadas estao todas na mesma coordenada?"""
        return len({self.xy[f] for f in fids}) == 1


#: Como uma linha da planilha achou a sua amostra.
POR_LAB = "laboratorio"
POR_CAMPO = "campo"
POR_CAMPO_FROUXO = "campo (grafia aproximada)"

#: Por que uma linha ficou de fora.
SEM_PAR = "sem amostra correspondente no shape"
AMBIGUA = "mais de uma amostra possivel, em pontos diferentes"
SEM_CHAVE = "linha sem numero de laboratorio nem de campo"


def casar(campo, lab, indice: Indice) -> tuple:
    """
    A feicao do shape para uma linha da planilha: (fid, como) ou (None, motivo).

    A ordem e a da confianca medida no acervo:

    1. NUMERO DE LABORATORIO. Unico no shape em todos os pacotes menos cinco.
    2. NUMERO DE CAMPO exato, quando o laboratorio falta ou nao casa. O shape
       tem laboratorio vazio em 273 feicoes de 4 pacotes.
    3. NUMERO DE CAMPO com grafia aproximada (ver `chave_frouxa`).

    Quando a chave leva a MAIS DE UMA feicao, o numero de campo da linha
    desempata. Se ainda sobrar mais de uma, a regra e a do resto do plugin:
    coordenada errada e pior que linha recusada. Se as candidatas estao todas
    no mesmo ponto, a analise cai no lugar certo qualquer que seja a escolhida
    — vale a primeira. Se estao em pontos diferentes, a linha fica de fora e
    e contada.
    """
    c, b = chave(campo), chave(lab)
    if not c and not b:
        return None, SEM_CHAVE

    tentativas = ((POR_LAB, indice.por_lab.get(b) if b else None),
                  (POR_CAMPO, indice.por_campo.get(c) if c else None),
                  (POR_CAMPO_FROUXO,
                   indice.por_campo_frouxo.get(chave_frouxa(c)) if c else None))
    ambigua = False
    for como, fids in tentativas:
        if not fids:
            continue
        if len(fids) > 1 and c:
            # Varias feicoes com a mesma chave: o campo da linha desempata.
            iguais = [f for f in fids if indice.campo_de[f] == c]
            fids = iguais or fids
        if len(fids) == 1 or indice.mesmo_ponto(fids):
            return fids[0], como
        ambigua = True
    return None, (AMBIGUA if ambigua else SEM_PAR)


# ─── O plano de uma juncao ───────────────────────────────────────────────────

class Plano:
    """
    O que a juncao de UMA aba com o shape vai dar, medido antes de gravar.

    E o que o dialogo mostra. A juncao e uma leitura nossa do pacote — qual
    coluna e a chave, qual shape e o das amostras — e quem conhece o dado
    precisa poder ver essa leitura antes de aceitar a camada.
    """

    def __init__(self, tabela, aba, shape):
        self.tabela = Path(tabela)
        self.aba = aba
        self.shape = Path(shape)
        self.col_campo_tabela = None
        self.col_lab_tabela = None
        self.col_campo_shape = None
        self.col_lab_shape = None
        self.linhas = 0             # linhas com dado na aba
        self.por = {POR_LAB: 0, POR_CAMPO: 0, POR_CAMPO_FROUXO: 0}
        self.fora = {SEM_PAR: 0, AMBIGUA: 0, SEM_CHAVE: 0}
        #: Linhas em que o laboratorio casou, mas o numero de campo da linha
        #: nao e o da feicao achada. O laboratorio prevalece; isto so avisa.
        self.discordantes = 0

    @property
    def casadas(self) -> int:
        return sum(self.por.values())

    @property
    def de_fora(self) -> int:
        return sum(self.fora.values())

    @property
    def vale_a_pena(self) -> bool:
        return self.casadas > 0

    @property
    def chave_usada(self) -> str:
        """O nome da coluna da planilha que mais casou — para mostrar."""
        if self.por[POR_LAB] or not self.col_campo_tabela:
            return (self.col_lab_tabela or self.col_campo_tabela or "").strip()
        return self.col_campo_tabela.strip()

    @property
    def resumo(self) -> str:
        """Uma linha para o dialogo: "184 de 184 linhas, por NUM_LAB"."""
        partes = ["%d de %d linhas" % (self.casadas, self.linhas)]
        if self.chave_usada:
            partes.append("por %s" % self.chave_usada)
        return ", ".join(partes)

    @property
    def detalhes(self) -> list:
        """Tudo o que aconteceu, uma frase por linha — para o tooltip."""
        linhas = ["Shape das amostras: %s" % self.shape.name]
        for como, n in self.por.items():
            if n:
                linhas.append("%d linhas casaram pelo numero de %s" % (n, como))
        for motivo, n in self.fora.items():
            if n:
                linhas.append("%d ficam de fora: %s" % (n, motivo))
        if self.discordantes:
            linhas.append(
                "Em %d linhas o numero de campo da planilha nao e o da amostra "
                "achada pelo numero de laboratorio; vale o laboratorio."
                % self.discordantes)
        return linhas

    def __repr__(self):
        return "<Plano %s/%s -> %s: %s>" % (self.tabela.name, self.aba,
                                           self.shape.name, self.resumo)


# ─── Leitura (GDAL) ──────────────────────────────────────────────────────────

def _nomes_dos_campos(camada) -> list:
    definicao = camada.GetLayerDefn()
    return [definicao.GetFieldDefn(i).GetName()
            for i in range(definicao.GetFieldCount())]


def _linha_vazia(valores) -> bool:
    """
    Nenhuma celula com conteudo.

    Vinte abas do acervo tem linhas em branco, e seis delas vao ate o limite
    do Excel — 1.048.575 linhas, das quais umas centenas tem dado. Sem
    descartar, a contagem de "linhas que nao casaram" passaria de um milhao.
    """
    return not any(v is not None and str(v).strip() for v in valores)


#: Quantas linhas em branco seguidas encerram a leitura de uma aba.
#:
#: Seis abas do acervo vao ate o limite do Excel — 1.048.575 linhas, das quais
#: umas centenas tem dado e o resto e formatacao vazia. So atravessar essas
#: linhas custa 10 s por aba dentro do GDAL (medido no pacote Lateritinga,
#: com filtro de atributo e tudo), e a juncao le a aba duas vezes: uma para
#: medir, outra para gravar.
#:
#: Dez mil linhas vazias seguidas e folga larga: a maior lacuna real entre
#: dois blocos de dado, nas 1.178 abas do acervo, nao chega perto disso. A
#: validacao sobre o acervo inteiro da a mesma contagem com e sem o limite —
#: 634.545 linhas, 634.425 juntadas.
LIMITE_DE_VAZIAS = 10_000


def _linhas_uteis(camada, col_campo, col_lab):
    """
    As linhas da aba que tem dado: (feicao, campo, lab).

    Pula linha em branco e para depois de `LIMITE_DE_VAZIAS` seguidas. Olha
    primeiro so as duas chaves, que e barato; as outras celulas so sao lidas
    quando as duas chaves estao vazias, para distinguir linha em branco de
    linha com dado e sem chave — que nao entra na juncao, mas e contada.
    """
    n = camada.GetLayerDefn().GetFieldCount()
    vazias = 0
    camada.ResetReading()
    for feicao in camada:
        campo = feicao.GetField(col_campo) if col_campo else None
        lab = feicao.GetField(col_lab) if col_lab else None
        if not chave(campo) and not chave(lab):
            if _linha_vazia(feicao.GetField(i) for i in range(n)):
                vazias += 1
                if vazias >= LIMITE_DE_VAZIAS:
                    break
                continue
        vazias = 0
        yield feicao, campo, lab


def indexar_shape(caminho) -> tuple:
    """
    (Indice, coluna_de_campo, coluna_de_laboratorio) de um shapefile.

    Devolve (None, None, None) se o arquivo nao abrir, nao for de pontos ou
    nao tiver nenhuma das colunas-chave — e o caso dos outros shapes que as
    vezes vem no pacote, como os de afloramento da Folha Iguatu.
    """
    from osgeo import ogr
    from .pacote import caminho_para_abrir

    ds = ogr.Open(caminho_para_abrir(caminho))
    if ds is None:
        return None, None, None
    try:
        camada = ds.GetLayer(0)
        if camada is None or ogr.GT_Flatten(camada.GetGeomType()) != ogr.wkbPoint:
            return None, None, None
        col_campo, col_lab = colunas_chave(_nomes_dos_campos(camada))
        if not col_campo and not col_lab:
            return None, None, None
        amostras = []
        for feicao in camada:
            geometria = feicao.GetGeometryRef()
            if geometria is None or geometria.IsEmpty():
                continue
            amostras.append((
                feicao.GetFID(),
                feicao.GetField(col_campo) if col_campo else None,
                feicao.GetField(col_lab) if col_lab else None,
                (geometria.GetX(), geometria.GetY())))
        return Indice(amostras), col_campo, col_lab
    finally:
        ds = None


def _abrir_aba(tabela, aba):
    """(datasource, camada) da aba. Quem chama solta o datasource."""
    from .pacote import _abrir_planilha
    ds = _abrir_planilha(tabela)
    if ds is None:
        raise ValueError("nao foi possivel abrir a tabela")
    camada = ds.GetLayerByName(aba) if aba else ds.GetLayer(0)
    if camada is None:
        raise ValueError("aba %r nao encontrada" % aba)
    return ds, camada


def planejar(tabela, aba, shape, indice=None, colunas_do_shape=None):
    """
    Mede a juncao de uma aba com um shape, sem gravar nada.

    Devolve um `Plano`, ou None se a aba nao tiver coluna-chave ou o shape nao
    servir. `indice` e `colunas_do_shape` evitam reler o shape quando o mesmo
    serve a varias abas — e o caso normal: um shape, cinco planilhas.
    """
    if indice is None:
        indice, col_campo_shp, col_lab_shp = indexar_shape(shape)
    else:
        col_campo_shp, col_lab_shp = colunas_do_shape
    if indice is None or not len(indice):
        return None

    ds = None
    try:
        ds, camada = _abrir_aba(tabela, aba)
        col_campo, col_lab = colunas_chave(_nomes_dos_campos(camada))
        if not col_campo and not col_lab:
            return None
        plano = Plano(tabela, aba, shape)
        plano.col_campo_tabela, plano.col_lab_tabela = col_campo, col_lab
        plano.col_campo_shape, plano.col_lab_shape = col_campo_shp, col_lab_shp
        for _feicao, campo, lab in _linhas_uteis(camada, col_campo, col_lab):
            plano.linhas += 1
            fid, como = casar(campo, lab, indice)
            if fid is None:
                plano.fora[como] += 1
                continue
            plano.por[como] += 1
            if como == POR_LAB and chave(campo):
                # Discordancia de verdade: o numero de campo da linha EXISTE
                # no shape, e e de outra amostra. Grafia diferente da mesma
                # amostra nao conta — ha 12 abas em que o campo da planilha e
                # escrito de outro jeito do comeco ao fim, e contar isso
                # daria 14 mil avisos onde ha 3 mil casos.
                donos = indice.por_campo_frouxo.get(chave_frouxa(campo))
                if donos and fid not in donos:
                    plano.discordantes += 1
        return plano
    finally:
        ds = None


def planejar_pacote(itens) -> int:
    """
    Preenche `item.juncao` nas tabelas do pacote que casam com um shape.

    `itens` e a lista de `CamadaEncontrada` que `pacote.inspecionar` devolve.
    Devolve quantas tabelas ganharam plano.

    So entra tabela SEM coordenada propria. As 419 abas dos pacotes sem shape
    trazem LATITUDE e LONGITUDE, e para elas o caminho e o que ja existia —
    espacializar pela coluna. Nos pacotes com shape, nenhuma das 670 abas tem
    coordenada: as duas situacoes nao se cruzam no acervo.

    Quando o pacote tem mais de um shape com coluna-chave, cada aba fica com o
    que casar mais linhas.
    """
    shapes = []
    for item in itens:
        if (item.especie == "vetor" and item.valida
                and item.caminho.suffix.lower() == ".shp"):
            try:
                indice, col_campo, col_lab = indexar_shape(item.caminho)
            except Exception:                           # noqa: BLE001
                # Shape que nao abre nao serve de base para a juncao; as
                # tabelas do pacote seguem pelo caminho sem juncao.
                indice = None
            if indice is not None and len(indice):
                shapes.append((item.caminho, indice, (col_campo, col_lab)))
    if not shapes:
        return 0

    feitas = 0
    for item in itens:
        if item.especie != "tabela" or not item.valida or item.coordenadas:
            continue
        melhor = None
        for caminho, indice, colunas in shapes:
            try:
                plano = planejar(item.caminho, item.aba, caminho, indice, colunas)
            except Exception:                           # noqa: BLE001
                plano = None
            if plano and (melhor is None or plano.casadas > melhor.casadas):
                melhor = plano
        if melhor is not None and melhor.vale_a_pena:
            item.juncao = melhor
            feitas += 1
    return feitas


# ─── Gravacao ────────────────────────────────────────────────────────────────

#: Campo acrescentado a saida dizendo como cada linha achou a sua amostra.
CAMPO_PROCEDENCIA = "juncao_por"

#: Sufixo das colunas da planilha cujo nome ja existe no shape.
#:
#: "Classe" e "pH" existem dos dois lados e NAO sao a mesma coisa: o pH do
#: shape e medida de campo, o da planilha e de laboratorio. O GeoPackage nao
#: distingue caixa em nome de campo, entao "CLASSE" colidiria com "Classe".
#: A do shape fica com o nome; a da planilha ganha o sufixo.
SUFIXO_COLISAO = "_analise"


def caminho_de_saida(tabela, aba=None) -> Path:
    """Onde a camada juntada de uma aba e gravada, ao lado da planilha."""
    from .pacote import limpar_para_arquivo
    tabela = Path(tabela)
    meio = ("_" + limpar_para_arquivo(aba)) if aba else ""
    return tabela.with_name(tabela.stem + meio + SUFIXO_ANALISES)


def _nome_livre(nome, usados) -> str:
    """Nome de campo que ainda nao existe na saida, sem distinguir caixa."""
    nome = (nome or "").strip() or "campo"
    candidato, n = nome, 2
    if candidato.lower() in usados:
        candidato = nome + SUFIXO_COLISAO
    while candidato.lower() in usados:
        candidato = "%s%s_%d" % (nome, SUFIXO_COLISAO, n)
        n += 1
    usados.add(candidato.lower())
    return candidato


def _copia_do_campo(origem, usados):
    """
    Um campo novo com o tipo do de origem e um nome livre na saida.

    Campo a campo, e nao `ogr.FieldDefn(origem)`: a ligacao Python do GDAL
    nao tem construtor de copia, e passar a definicao levanta TypeError.
    """
    from osgeo import ogr
    campo = ogr.FieldDefn(_nome_livre(origem.GetName(), usados),
                          origem.GetType())
    campo.SetSubType(origem.GetSubType())
    campo.SetWidth(origem.GetWidth())
    campo.SetPrecision(origem.GetPrecision())
    return campo


class Cancelado(Exception):
    """A gravacao foi interrompida a pedido do usuario."""


#: A cada quantas linhas o progresso e avisado e o cancelamento consultado.
PASSO_PROGRESSO = 500


def juntar(plano: Plano, destino=None, nome_camada=None, progresso=None,
           cancelado=None) -> tuple:
    """
    Grava a camada de pontos de uma aba: (caminho, gravadas, de_fora).

    Um ponto por LINHA da planilha, na coordenada da amostra do shape, com os
    atributos do shape seguidos dos da planilha. A ordem importa para quem
    abre a tabela: primeiro quem e a amostra, depois o que foi medido nela.

    GeoPackage, e nao shapefile: o .dbf corta nome de campo em 10 caracteres,
    e "NÚMERO_DE_LABORATÓRIO" e "Fe2O3_T_pct" viram coisas indistinguiveis.

    Usa GDAL direto pela mesma razao de `pacote.criar_pontos`: o provedor do
    QGIS deixaria a planilha aberta e o Windows recusaria mexer na pasta.

    `progresso(feitas, total)` e `cancelado()` sao opcionais, para a tarefa em
    segundo plano alimentar a barra. Cancelada, a saida pela metade e apagada
    e a funcao levanta `Cancelado`.
    """
    from osgeo import ogr
    from .pacote import caminho_longo, caminho_para_abrir

    destino = Path(destino) if destino else caminho_de_saida(plano.tabela,
                                                             plano.aba)
    indice, col_campo_shp, col_lab_shp = indexar_shape(plano.shape)
    if indice is None:
        raise ValueError("o shape das amostras nao pode ser lido")

    origem_shp = origem_tab = saida = None
    gravadas = de_fora = lidas = 0
    interrompida = False
    try:
        origem_shp = ogr.Open(caminho_para_abrir(plano.shape))
        amostras = origem_shp.GetLayer(0)
        def_shp = amostras.GetLayerDefn()
        origem_tab, tabela = _abrir_aba(plano.tabela, plano.aba)
        def_tab = tabela.GetLayerDefn()
        col_campo, col_lab = colunas_chave(_nomes_dos_campos(tabela))

        driver = ogr.GetDriverByName("GPKG")
        if os.path.exists(caminho_longo(destino)):
            driver.DeleteDataSource(caminho_para_abrir(destino))
        saida = driver.CreateDataSource(caminho_para_abrir(destino))
        camada = saida.CreateLayer(
            (nome_camada or destino.stem)[:60] or "analises",
            amostras.GetSpatialRef(), ogr.wkbPoint)

        usados = {"fid", "geom"}
        for i in range(def_shp.GetFieldCount()):
            camada.CreateField(_copia_do_campo(def_shp.GetFieldDefn(i),
                                               usados))
        n_shp = def_shp.GetFieldCount()
        for i in range(def_tab.GetFieldCount()):
            camada.CreateField(_copia_do_campo(def_tab.GetFieldDefn(i),
                                               usados))
        n_tab = def_tab.GetFieldCount()
        camada.CreateField(ogr.FieldDefn(
            _nome_livre(CAMPO_PROCEDENCIA, usados), ogr.OFTString))
        alvo = camada.GetLayerDefn()

        camada.StartTransaction()
        for linha, campo, lab in _linhas_uteis(tabela, col_campo, col_lab):
            lidas += 1
            if lidas % PASSO_PROGRESSO == 0:
                if progresso is not None:
                    progresso(lidas, plano.linhas)
                if cancelado is not None and cancelado():
                    interrompida = True
                    break
            valores = [linha.GetField(i) for i in range(n_tab)]
            fid, como = casar(campo, lab, indice)
            if fid is None:
                de_fora += 1
                continue
            amostra = amostras.GetFeature(fid)
            nova = ogr.Feature(alvo)
            for i in range(n_shp):
                if amostra.IsFieldSetAndNotNull(i):
                    nova.SetField(i, amostra.GetField(i))
            for i, valor in enumerate(valores):
                if valor is not None:
                    nova.SetField(n_shp + i, valor)
            nova.SetField(n_shp + n_tab, como)
            nova.SetGeometry(amostra.GetGeometryRef().Clone())
            camada.CreateFeature(nova)
            nova = None
            gravadas += 1
        camada.CommitTransaction()
    finally:
        saida = None            # fecha e grava o GeoPackage
        origem_tab = None       # solta a planilha na hora
        origem_shp = None

    if interrompida or not gravadas:
        try:
            os.remove(caminho_longo(destino))
        except OSError:
            pass
        if interrompida:
            raise Cancelado()
        raise ValueError("nenhuma linha da planilha casou com o shape")
    return destino, gravadas, de_fora
