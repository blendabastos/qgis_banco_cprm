# -*- coding: utf-8 -*-
"""
pacote.py — Descompactacao dos pacotes SIG e inspecao do que veio dentro.

Um "SIG (Vetores)" do GEOSGB nao e uma camada: e um ZIP com 7 a 16 shapefiles
em subpastas tematicas (Afloramento, Estrutura, Litologia...), mais .prj, .xml
e arquivos .lyr de estilo do ArcGIS. Os KML sao o caso simples: um .kml so.

Este modulo nao importa Qt. A parte que abre camadas usa qgis.core, isolada em
`inspecionar` e `caminho_de_camada`, para o resto rodar em teste puro.
"""

import os
import shutil
import sys
import time
import zipfile
import zlib
from pathlib import Path

from .catalogo import bytes_legivel, limpar_nome
from .config import (EXTENSOES_VETORIAIS, EXTENSOES_RASTER, EXTENSOES_NUVEM,
                     EXTENSOES_TABELA, EXTENSOES_SO_DOWNLOAD,
                     COLUNAS_LATITUDE, COLUNAS_LONGITUDE,
                     SUFIXO_PONTOS, SUFIXO_ANALISES)


# ─── Caminhos longos no Windows ──────────────────────────────────────────────

#: O prefixo de caminho estendido do Windows: quatro caracteres, \\?\ — a
#: contagem de barras e facil de errar, e errar aqui quebra a varredura
#: inteira em silencio. Ha teste cobrando.
PREFIXO_LONGO = "\\\\?\\"

#: A partir daqui o caminho precisa do prefixo. O limite e 260, mas shapefile
#: arrasta .dbf/.shx/.prj com o mesmo nome, entao ficamos com folga.
LIMITE_SEGURO = 240


def sem_prefixo(p) -> Path:
    r"""
    Devolve o caminho sem o prefixo, para guardar e exibir.

    O prefixo e detalhe de implementacao: gravado no projeto do QGIS deixaria
    o .qgz preso a esta maquina.
    """
    texto = str(p)
    if texto.startswith(PREFIXO_LONGO):
        texto = texto[len(PREFIXO_LONGO):]
    return Path(texto)


def caminho_para_abrir(p) -> str:
    r"""
    Caminho pronto para o GDAL, com o prefixo so quando faz falta.

    O GDAL aceita o prefixo — conferido no QGIS 4 com um shapefile de 285
    caracteres —, mas usa-lo em todo arquivo poluiria o projeto sem ganho.
    """
    texto = str(sem_prefixo(p))
    if sys.platform == "win32" and len(texto) >= LIMITE_SEGURO:
        return caminho_longo(texto)
    return texto


def caminho_longo(p) -> str:
    """
    Prefixo \\?\\ para escapar do limite de 260 caracteres.

    Faz falta aqui: a pasta de destino do usuario, mais a pasta do pacote,
    mais as subpastas do ZIP, mais o nome do shapefile passam de 260 com
    facilidade — os nomes internos do ZIP quem escolhe e o SGB.
    """
    p = os.path.abspath(str(p))
    if sys.platform == "win32" and not p.startswith("\\\\?\\"):
        return "\\\\?\\" + p
    return p


# ─── Nomes dentro do ZIP ─────────────────────────────────────────────────────

#: As letras e sinais fora do ASCII que aparecem em nome escrito em portugues.
_PORTUGUES = frozenset("áéíóúâêôãõçàüÁÉÍÓÚÂÊÔÃÕÇÀÜºª°–—")


def _parece_portugues(nome: str) -> bool:
    return all(c.isascii() or c in _PORTUGUES for c in nome)


def nome_corrigido(info: zipfile.ZipInfo) -> str:
    """
    Devolve o nome do membro com os acentos certos.

    Quando o ZIP nao marca a flag de UTF-8 (bit 0x800), o `zipfile` decodifica
    o nome como cp437 — e os pacotes do SGB nao marcam. Ha dois casos, e
    confundi-los corrompe nome que estava bom:

    - **cp437 de verdade.** O KML da folha Regencia guarda o byte 0xA2, que em
      cp437 e "o" com acento agudo. O `zipfile` ja acerta sozinho; nao ha o que
      fazer. Como 0xA2 solto nao e UTF-8 valido, a tentativa abaixo falha e o
      nome original prevalece.
    - **UTF-8 sem a flag**, comum em ZIP feito no Linux. Ai o cp437 produz
      mojibake ("Geol├│gica") e reconstruir os bytes resolve.

    Por isso so trocamos quando o UTF-8 decodifica: sucesso e evidencia forte
    de que os bytes eram UTF-8, ja que sequencia multibyte valida nao acontece
    por acaso. Qualquer outro palpite (cp1252, latin-1) sempre "funciona" e
    transformaria o primeiro caso em lixo.

    - **cp850**, o DOS em portugues, em 33 pacotes de geoquimica. Coincide com
      o cp437 em quase toda letra, menos em "ã", "õ" e nas maiusculas
      acentuadas: "São_Sebastião" vira "S╞o_Sebasti╞o". So entra quando o nome
      tem simbolo que o portugues nao usa e a troca o elimina.
    """
    if info.flag_bits & 0x800:
        return info.filename
    return _acentos_certos(info.filename)


def _acentos_certos(nome: str) -> str:
    if nome.isascii():
        return nome
    corrigido = _utf8_sem_flag(nome)
    if _parece_portugues(corrigido):
        return corrigido
    try:
        em_cp850 = nome.encode("cp437").decode("cp850")
    except UnicodeError:
        return corrigido
    return em_cp850 if _parece_portugues(em_cp850) else corrigido


def _utf8_sem_flag(nome: str) -> str:
    try:
        bruto = nome.encode("cp437")
    except UnicodeEncodeError:
        return nome
    try:
        return bruto.decode("utf-8")
    except UnicodeDecodeError:
        return nome


def _seguro(destino: Path, relativo: str) -> Path:
    """
    Impede que um membro do ZIP escreva fora da pasta de destino.

    Um ZIP malformado ou malicioso pode trazer "..\\..\\Windows\\System32\\x".
    Nunca vi isso no acervo do SGB, mas extrair arquivo baixado sem checar e
    exatamente como se cai nesse tipo de coisa.
    """
    limpo = relativo.replace("\\", "/")
    partes = [p for p in limpo.split("/")
              if p not in ("", ".", "..") and not p.endswith(":")]
    if not partes:
        return None
    alvo = destino.joinpath(*partes)
    try:
        alvo.resolve().relative_to(Path(destino).resolve())
    except ValueError:
        return None
    return alvo


def pasta_tem_conteudo(pasta) -> bool:
    """
    A pasta existe e tem alguma coisa dentro?

    E como o plugin responde "ja baixei isto?". Fonte unica: havia QUATRO
    copias desta mesma linha — na ficha do painel, no dialogo de download, na
    tarefa de baixar e numa funcao do baixador que ninguem chamava. Todas
    iguais hoje, e nenhuma garantia de que continuariam iguais amanha; a que
    esquecesse o prefixo de caminho longo responderia "nao baixei" para um
    pacote que esta em disco, e o usuario rebaixaria 1,6 GB.
    """
    try:
        p = Path(caminho_longo(pasta))
        return p.is_dir() and any(p.iterdir())
    except OSError:
        return False


#: O arquivo baixado so perde este final quando o pacote esta pronto para uso,
#: ja extraido. E o que separa "baixado" de "parou no meio": uma marca a parte
#: poderia ser apagada, esta e o proprio arquivo.
PARCIAL = ".parcial"


def pasta_completa(pasta, zip_de_antes: str = "",
                   zip_guardado: bool = False) -> bool:
    """
    A pasta tem um pacote inteiro, e nao o resto de um download interrompido?

    `zip_de_antes` e o nome do ZIP numa pasta feita ate a versao 1.1.0, que o
    apagava depois de extrair e nao usava `.parcial` na extracao: ali, o ZIP
    ter sobrado e o sinal de que ela parou — a nao ser que o usuario tenha
    pedido para guarda-lo (`zip_guardado`). O RAR e o PDF com nome `.zip`
    contam sempre: aquela versao nao sabia o que fazer com eles.
    """
    if not pasta_tem_conteudo(pasta):
        return False
    try:
        nomes = os.listdir(caminho_longo(pasta))
    except OSError:
        return False
    if any(n.endswith(PARCIAL) for n in nomes):
        return False
    if len(nomes) == 1 and rar_extraivel(Path(pasta) / nomes[0]):
        # Guardado por um QGIS que nao lia RAR; este le.
        return False
    if zip_de_antes not in nomes:
        return True
    sobra = Path(pasta) / zip_de_antes
    if rar_extraivel(sobra) or e_pdf(sobra):
        return False
    return zip_guardado or not zipfile.is_zipfile(caminho_longo(sobra))


def criar_pasta(caminho: Path):
    """
    mkdir -p, SEMPRE com o prefixo de caminho longo.

    Existe para nao haver mais de um jeito de criar pasta no plugin. O
    `Path.mkdir` cru falha acima de 260 caracteres no `qgis-bin.exe`, que e
    o que roda na maquina do usuario — e nao falha no `python-qgis.bat`,
    que e onde os testes rodam. Tudo que escreve em disco passa por aqui.
    """
    os.makedirs(caminho_longo(caminho), exist_ok=True)


class PacoteCorrompido(Exception):
    """O arquivo chegou com o tamanho certo e nao abre."""


def e_pdf(caminho) -> bool:
    """Pelo conteudo: a carta 4574 e um PDF que o SGB publica como `.zip`."""
    try:
        with open(caminho_longo(caminho), "rb") as f:
            return f.read(5) == b"%PDF-"
    except OSError:
        return False


def e_rar(caminho) -> bool:
    try:
        with open(caminho_longo(caminho), "rb") as f:
            return f.read(6) == b"Rar!\x1a\x07"
    except OSError:
        return False


def rar_guardado(pasta) -> str:
    """O nome do RAR que ficou por extrair nesta pasta, ou ""."""
    try:
        nomes = os.listdir(caminho_longo(pasta))
    except OSError:
        return ""
    if len(nomes) == 1 and e_rar(Path(pasta) / nomes[0]):
        return nomes[0]
    return ""


def rar_extraivel(caminho) -> bool:
    """
    E um RAR, e o GDAL deste QGIS sabe ler RAR?

    O SGB publica 43 pacotes com nome `.zip` que por dentro sao RAR. O Python
    nao le esse formato; o GDAL le, por `/vsirar/`, quando foi compilado com a
    libarchive — e o caso do QGIS 3.44 e do 4.2 para Windows, e nao o do 3.28.
    Onde nao for, a resposta e False e o arquivo fica guardado como veio.
    """
    if not e_rar(caminho):
        return False
    try:
        from osgeo import gdal
        return "/vsirar/" in gdal.GetFileSystemsPrefixes()
    except (ImportError, AttributeError):
        return False


def _membros_do_rar(raiz: str) -> list:
    """[(nome, tamanho)] dos arquivos, na ordem em que estao gravados."""
    from osgeo import gdal
    membros = []
    try:
        pasta = gdal.OpenDir(raiz, -1)
        if pasta is not None:
            while True:
                item = gdal.GetNextDirEntry(pasta)
                if item is None:
                    break
                if not item.IsDirectory():
                    membros.append((item.name, item.size))
            gdal.CloseDir(pasta)
    except RuntimeError as e:
        raise PacoteCorrompido(str(e)) from e
    if not membros:
        raise PacoteCorrompido("nenhum arquivo dentro do RAR")
    return membros


def _extrair_rar(origem: Path, destino: Path, progresso=None):
    from osgeo import gdal
    # As chaves dizem onde termina o nome do RAR: durante o download ele acaba
    # em `.parcial`, e pela extensao o GDAL nao o reconheceria.
    raiz = "/vsirar/{" + caminho_longo(origem) + "}"
    membros = _membros_do_rar(raiz)
    for n, (nome, tamanho) in enumerate(membros, 1):
        alvo = _seguro(destino, _acentos_certos(nome))
        if alvo is None:
            continue
        criar_pasta(alvo.parent)
        lidos = 0
        try:
            entrada = gdal.VSIFOpenL(f"{raiz}/{nome}", "rb")
        except RuntimeError as e:
            raise PacoteCorrompido(str(e)) from e
        if entrada is None:
            raise PacoteCorrompido(nome)
        try:
            with open(caminho_longo(alvo), "wb") as saida:
                while lidos < tamanho:
                    try:
                        bloco = gdal.VSIFReadL(1, 1 << 20, entrada)
                    except RuntimeError as e:
                        raise PacoteCorrompido(str(e)) from e
                    if not bloco:
                        break
                    saida.write(bloco)
                    lidos += len(bloco)
        finally:
            gdal.VSIFCloseL(entrada)
        if lidos != tamanho:
            raise PacoteCorrompido(f"{nome}: {lidos} de {tamanho} bytes")
        if progresso:
            progresso(n, len(membros))


def extrair(zip_path: Path, destino: Path, progresso=None) -> Path:
    """
    Extrai o pacote em `destino`, corrigindo os nomes. Devolve `destino`.

    `progresso` recebe (feitos, total) para alimentar a barra do QGIS.

    Toda escrita passa pelo prefixo de caminho longo, inclusive a criacao das
    pastas. Havia aqui um `mkdir` sem prefixo ao lado de um `open` COM prefixo:
    o arquivo seria gravado e a pasta que o abriga, nao. Nunca vi falhar em
    teste, e nao e prova de nada — `python-qgis.bat` entende caminho longo e o
    `qgis-bin.exe`, que e quem roda na maquina do usuario, nao entende. Foi
    assim que o bug do `rglob` passou despercebido antes.
    """
    destino = Path(destino)
    criar_pasta(destino)
    if rar_extraivel(zip_path):
        _extrair_rar(zip_path, destino, progresso)
        return destino

    with zipfile.ZipFile(caminho_longo(zip_path)) as z:
        membros = [i for i in z.infolist() if not i.is_dir()]
        for n, info in enumerate(membros, 1):
            alvo = _seguro(destino, nome_corrigido(info))
            if alvo is None:
                continue
            criar_pasta(alvo.parent)
            with z.open(info) as origem, open(caminho_longo(alvo), "wb") as saida:
                while True:
                    bloco = origem.read(1 << 20)
                    if not bloco:
                        break
                    saida.write(bloco)
            if progresso:
                progresso(n, len(membros))
    return destino


# ─── Arquivo dentro do arquivo ───────────────────────────────────────────────

#: Uma extracao que ainda nao terminou. Encontrada depois, e refeita.
EXTRAINDO = ".extraindo"

#: Quantos niveis abrir. O acervo tem um so; o teto e para um ZIP malicioso.
NIVEIS_INTERNOS = 4


def arquivos_internos(pasta, exceto=None) -> list:
    """
    Os ZIP e RAR que vieram DENTRO do pacote e este QGIS sabe extrair.

    Sao 102 pacotes do acervo. Nas Cartas de Anomalias de Tapajos, Carajas e
    Sudeste do Amazonas, o pacote e quatro ZIP (GEOTIFF, KMZ, SHAPEFILE...) e
    um PDF: sem abri-los, so o PDF aparecia.

    So .zip e .rar no nome: planilha e KMZ tambem sao zip por dentro.
    `exceto` e o proprio pacote, quando o usuario pediu para guarda-lo.
    """
    exceto = caminho_longo(exceto).lower() if exceto else ""
    achados = []
    for p in sorted(Path(caminho_longo(pasta)).rglob("*")):
        if (p.suffix.lower() not in (".zip", ".rar") or not p.is_file()
                or str(p).lower() == exceto
                or any(parte.endswith(EXTRAINDO) for parte in p.parts)):
            continue
        if zipfile.is_zipfile(str(p)) or rar_extraivel(p):
            achados.append(sem_prefixo(p))
    return achados


def _pasta_livre(arquivo: Path) -> Path:
    """GEOTIFF.zip -> GEOTIFF; com numero se o nome ja estiver tomado."""
    nome = limpar_nome(arquivo.stem)
    alvo, n = arquivo.with_name(nome), 2
    while os.path.exists(caminho_longo(alvo)):
        alvo = arquivo.with_name(f"{nome} ({n})")
        n += 1
    return alvo


def _insistir(acao, *args):
    """O antivirus segura arquivo recem-gravado por um instante."""
    for _ in range(9):
        try:
            return acao(*args)
        except PermissionError:
            time.sleep(0.3)
    return acao(*args)


def extrair_internos(pasta, exceto=None, avisar=None, cancelado=None) -> list:
    """
    Extrai cada arquivo interno para uma pasta com o nome dele, e o apaga.

    Devolve [(caminho, motivo)] dos que nao abriram: esses ficam como vieram e
    nao impedem os outros. Falta de espaco em disco nao e um deles, e levanta.
    `avisar(nome, n, total)` alimenta a barra.
    """
    falhas = {}
    for _ in range(NIVEIS_INTERNOS):
        pendentes = [p for p in arquivos_internos(pasta, exceto)
                     if p not in falhas]
        if not pendentes:
            break
        for n, arquivo in enumerate(pendentes, 1):
            if cancelado is not None and cancelado():
                return list(falhas.items())
            if avisar:
                avisar(arquivo.name, n, len(pendentes))
            alvo = _pasta_livre(arquivo)
            parcial = alvo.with_name(alvo.name + EXTRAINDO)
            shutil.rmtree(caminho_longo(parcial), ignore_errors=True)
            try:
                extrair(arquivo, parcial)
            except (PacoteCorrompido, zipfile.BadZipFile, zlib.error,
                    EOFError, RuntimeError) as e:
                shutil.rmtree(caminho_longo(parcial), ignore_errors=True)
                falhas[arquivo] = str(e)
                continue
            _insistir(os.replace, caminho_longo(parcial), caminho_longo(alvo))
            _insistir(os.remove, caminho_longo(arquivo))
    return list(falhas.items())


# ─── Inspecao ────────────────────────────────────────────────────────────────

class CamadaEncontrada:
    """Uma camada achada dentro do pacote extraido — vetorial ou raster."""

    __slots__ = ("caminho", "nome", "subpasta", "especie", "geometria",
                 "feicoes", "dimensoes", "bandas", "crs", "codificacao",
                 "coordenadas", "aba", "juncao", "erro")

    def __init__(self, caminho: Path, raiz: Path, especie: str = "vetor"):
        self.caminho = Path(caminho)
        self.nome = self.caminho.stem
        rel = self.caminho.parent.relative_to(raiz)
        self.subpasta = str(rel) if str(rel) != "." else ""
        self.especie = especie          # "vetor" ou "raster"
        self.geometria = ""
        self.feicoes = None
        self.dimensoes = ""
        self.bandas = None
        self.crs = ""
        self.codificacao = ""
        self.coordenadas = None      # (campo_lat, campo_lon), se a tabela tiver
        self.aba = None              # nome da aba, em planilha com varias
        self.juncao = None           # geoquimica.Plano, se casa com um shape
        self.erro = ""

    @property
    def valida(self) -> bool:
        return not self.erro

    @property
    def eh_camada(self) -> bool:
        """False para o que so pode ser baixado, nunca aberto no QGIS."""
        return self.especie != "arquivo"

    @property
    def descricao(self) -> str:
        """O que mostrar na coluna de tipo do dialogo."""
        if self.especie == "arquivo":
            return "somente download"
        if self.erro:
            return self.erro
        if self.especie == "raster":
            return f"Raster, {self.bandas} banda{'s' if self.bandas != 1 else ''}"
        if self.especie == "tabela":
            base = "Tabela"
            if self.coordenadas:
                base += f" ({self.coordenadas[0]}/{self.coordenadas[1]})"
            elif self.juncao:
                base += f" — casa com o shape ({self.juncao.resumo})"
            return base
        if self.especie == "nuvem":
            return "Nuvem de pontos"
        return self.geometria or "—"

    @property
    def tamanho_descrito(self) -> str:
        """Feicoes para vetor e nuvem, pixels para raster, bytes para o resto."""
        if self.especie in ("raster", "arquivo"):
            return self.dimensoes or "—"
        if self.feicoes is None:
            return "—"
        return f"{self.feicoes:,}".replace(",", ".")

    def __repr__(self):
        return (f"<CamadaEncontrada {self.especie} {self.nome!r} "
                f"{self.descricao}>")


def _tamanho_legivel(p: Path) -> str:
    """Tamanho do arquivo em disco; a formatacao e a de `catalogo`, e so la."""
    try:
        n = os.path.getsize(caminho_longo(p))
    except OSError:
        return "—"
    return bytes_legivel(n) if n > 0 else "0 B"


def _codificacao(shp: Path) -> str:
    """
    Codificacao da tabela de atributos.

    Se ha .cpg, ele manda. Sem .cpg, o QGIS assumiria UTF-8 — e os .dbf do SGB
    costumam ser latin-1, entao "Formação" viraria "Forma\\xc3\\xa7\\xc3\\xa3o".
    A busca e case-insensitive porque vi .CPG e .cpg no mesmo pacote.
    """
    for vizinho in Path(caminho_longo(shp.parent)).iterdir():
        if vizinho.stem.lower() == shp.stem.lower() \
                and vizinho.suffix.lower() == ".cpg":
            try:
                declarado = vizinho.read_text(encoding="ascii",
                                              errors="ignore").strip()
                if declarado:
                    return declarado
            except OSError:
                pass
            break
    return "ISO-8859-1"


def pdf_georreferenciado(caminho: Path) -> bool:
    """
    O PDF tem georreferencia que o GDAL saiba ler?

    Exige as DUAS coisas, geotransform e sistema de coordenadas. O driver PDF
    abre qualquer PDF como raster rasterizado pelo Poppler: sem esta pergunta,
    um relatorio de texto entraria no projeto como uma imagem sem lugar no
    mapa, e o QGIS a empilharia sobre a origem do plano.

    Devolve False se o GDAL nao estiver disponivel (teste fora do QGIS) ou se
    o arquivo estiver corrompido: nesses casos a carta ainda aparece na lista,
    so que como arquivo.
    """
    try:
        from osgeo import gdal
    except ImportError:
        return False
    try:
        gdal.PushErrorHandler("CPLQuietErrorHandler")
        try:
            ds = gdal.Open(caminho_longo(caminho))
            if ds is None:
                return False
            return (ds.GetGeoTransform(can_return_null=True) is not None
                    and bool(ds.GetProjection()))
        finally:
            gdal.PopErrorHandler()
    except Exception:
        return False


def listar_arquivos(raiz: Path) -> list:
    """
    Acha os arquivos que podem virar camada, varrendo recursivamente.

    Devolve pares (caminho, especie), com especie "vetor", "raster", "nuvem",
    "tabela" ou "arquivo".

    A regra e de PERMISSAO: so vira camada o que esta numa das listas de
    extensao do config. Um sidecar como "GEOLOGIA_PREDITIVO.tif.aux.xml"
    termina em .xml, nao esta em lista nenhuma, e por isso nao vira camada
    duplicada — nao e preciso enumerar o que ignorar.
    """
    # A varredura SEMPRE usa o prefixo: sem ele o Windows devolve uma lista
    # vazia, em silencio, para pasta com caminho acima de 260 caracteres. Foi
    # o que aconteceu com o pacote "ARIM - Faixas Marginais", cujos arquivos
    # chegam a 350 — enquanto o de Juazeirinho, com 245, funcionava.
    raiz_curta = sem_prefixo(raiz)
    achados = []
    for caminho in sorted(Path(caminho_longo(raiz_curta)).rglob("*")):
        if not caminho.is_file():
            continue
        caminho = sem_prefixo(caminho)
        ext = caminho.suffix.lower()
        if caminho.name.endswith((SUFIXO_PONTOS, SUFIXO_ANALISES)):
            # GeoPackage que o proprio plugin gerou de uma tabela. Listar de
            # novo mostraria a mesma amostragem duas vezes: a aba e os pontos
            # dela. A conversao e reofertada a partir da tabela.
            continue
        if ext == ".pdf":
            # A carta do SGB e quase sempre um GeoPDF; sem georreferencia ela
            # so pode ser listada. Quem decide e o GDAL, nao a extensao.
            achados.append((caminho, "raster" if pdf_georreferenciado(caminho)
                            else "arquivo"))
        elif ext in EXTENSOES_VETORIAIS:
            achados.append((caminho, "vetor"))
        elif ext in EXTENSOES_RASTER:
            achados.append((caminho, "raster"))
        elif ext in EXTENSOES_NUVEM:
            achados.append((caminho, "nuvem"))
        elif ext in EXTENSOES_TABELA:
            achados.append((caminho, "tabela"))
        elif ext in EXTENSOES_SO_DOWNLOAD:
            achados.append((caminho, "arquivo"))
    return achados


def abrir_camada(item: "CamadaEncontrada"):
    """
    Cria a camada do QGIS correspondente, sem adicionar ao projeto.

    Devolve None para o que o QGIS nao abre (especie "arquivo").
    """
    from qgis.core import QgsVectorLayer, QgsRasterLayer

    if item.especie == "arquivo":
        return None
    if item.especie == "raster":
        return QgsRasterLayer(caminho_para_abrir(item.caminho), item.nome,
                              "gdal")
    if item.especie == "nuvem":
        from qgis.core import QgsPointCloudLayer
        return QgsPointCloudLayer(caminho_para_abrir(item.caminho),
                                  item.nome, "pdal")
    uri = caminho_para_abrir(item.caminho)
    if item.aba:
        uri += f"|layername={item.aba}"
    camada = QgsVectorLayer(uri, item.nome, "ogr")
    if item.codificacao:
        camada.setProviderEncoding(item.codificacao)
    return camada


#: Datum padrao ao espacializar uma tabela.
#:
#: Nao e chute: o shapefile que o SGB entrega junto das mesmas analises declara
#: GEOGCS["GCS_SIRGAS"] no .prj — SIRGAS 2000, oficial no Brasil desde 2005.
#: Seguimos o que o proprio orgao faz com o mesmo dado.
CRS_PADRAO = "EPSG:4674"


def criar_pontos(item, crs_authid: str = CRS_PADRAO, sobrescrever: bool = True,
                 progresso=None, cancelado=None):
    """
    Espacializa uma tabela: grava <nome>_pontos.gpkg ao lado dela e devolve
    (caminho, gravadas, puladas).

    129 pacotes de geoquimica baixam como planilha solta, sem o shapefile que o
    SGB costuma anexar — para esses, a coordenada so existe nas colunas
    LATITUDE/LONGITUDE. Gravar um GeoPackage, em vez de uma camada de memoria,
    faz o resultado sobreviver ao fechar o projeto.

    Usa GDAL direto, nao QgsVectorLayer, de proposito: o provedor OGR do QGIS
    mantem um pool de conexoes e a planilha continuava aberta depois da
    conversao, com o Windows recusando mover ou apagar a pasta do pacote.
    Com `ogr`, `ds = None` fecha na hora.
    """
    from osgeo import ogr, osr

    if not item.coordenadas:
        raise ValueError("a tabela nao tem colunas de coordenada")

    aba = f"_{limpar_para_arquivo(item.aba)}" if item.aba else ""
    destino = item.caminho.with_name(item.caminho.stem + aba + SUFIXO_PONTOS)
    if os.path.exists(caminho_longo(destino)) and not sobrescrever:
        return destino, None, None

    campo_lat, campo_lon = item.coordenadas
    origem = saida = None
    gravadas = puladas = 0
    interrompida = False
    try:
        origem = _abrir_planilha(item.caminho)
        if origem is None:
            raise ValueError("nao foi possivel abrir a tabela")
        entrada = (origem.GetLayerByName(item.aba) if item.aba
                   else origem.GetLayer(0))
        if entrada is None:
            raise ValueError(f"aba '{item.aba}' nao encontrada")
        definicao = entrada.GetLayerDefn()

        driver = ogr.GetDriverByName("GPKG")
        if os.path.exists(caminho_longo(destino)):
            driver.DeleteDataSource(caminho_para_abrir(destino))
        saida = driver.CreateDataSource(caminho_para_abrir(destino))

        srs = osr.SpatialReference()
        srs.SetFromUserInput(crs_authid)
        camada = saida.CreateLayer(item.nome[:60] or "pontos", srs,
                                   ogr.wkbPoint, ["OVERWRITE=YES"])
        for i in range(definicao.GetFieldCount()):
            camada.CreateField(definicao.GetFieldDefn(i))

        nomes = [definicao.GetFieldDefn(i).GetName()
                 for i in range(definicao.GetFieldCount())]
        alvo = camada.GetLayerDefn()
        total = item.feicoes or 0
        for n_lidas, feicao in enumerate(entrada, 1):
            # A cada 500 linhas: avisa a barra e ouve o botao de cancelar.
            if n_lidas % 500 == 0:
                if progresso is not None:
                    progresso(n_lidas, total)
                if cancelado is not None and cancelado():
                    interrompida = True
                    break
            par = coordenada_valida(feicao.GetField(campo_lat),
                                    feicao.GetField(campo_lon))
            if par is None:
                puladas += 1
                continue
            nova = ogr.Feature(alvo)
            for i, nome in enumerate(nomes):
                nova.SetField(i, feicao.GetField(nome))
            ponto = ogr.Geometry(ogr.wkbPoint)
            ponto.AddPoint_2D(par[0], par[1])       # x = longitude
            nova.SetGeometry(ponto)
            camada.CreateFeature(nova)
            nova = None
            gravadas += 1
    finally:
        saida = None            # fecha e grava o GeoPackage
        origem = None           # solta a planilha na hora

    if interrompida or not gravadas:
        try:
            os.remove(caminho_longo(destino))
        except OSError:
            pass
        if interrompida:
            from .geoquimica import Cancelado
            raise Cancelado()
        raise ValueError("nenhuma linha tinha coordenada utilizavel")
    return destino, gravadas, puladas


def limpar_para_arquivo(texto: str) -> str:
    """Nome de aba vira parte de nome de arquivo."""
    import re as _re
    return _re.sub(r"[^A-Za-z0-9_-]+", "_", (texto or "")).strip("_")[:40]


def coordenada_valida(lat, lon):
    """
    Converte o par em (x, y) para o ponto, ou None se nao servir.

    Planilha de campo tem celula vazia, texto no lugar de numero e virgula
    decimal. Zero/zero tambem cai aqui: e o Golfo da Guine, nao o Brasil.

    Funcao pura — testavel sem QGIS.
    """
    def numero(valor):
        if valor is None:
            return None
        if isinstance(valor, (int, float)):
            return float(valor)
        texto = str(valor).strip().replace(",", ".")
        try:
            return float(texto)
        except ValueError:
            return None

    lat = numero(lat)
    lon = numero(lon)
    if lat is None or lon is None:
        return None
    if not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
        return None
    if lat == 0 and lon == 0:
        return None
    return lon, lat


def _abrir_planilha(caminho: Path):
    """
    Abre a planilha com a primeira linha sempre tratada como cabecalho.

    Sem HEADERS=FORCE o OGR decide sozinho, e decide diferente conforme o
    conteudo: numa planilha em que tudo e texto ele lê o cabecalho como dado e
    batiza os campos de Field1, Field2... Aí LATITUDE/LONGITUDE somem e a
    tabela nao pode ser espacializada.
    """
    from osgeo import gdal, ogr
    # Sem UseExceptions(): e estado global do processo, e o QGIS carrega dezenas
    # de plugins que compartilham o mesmo GDAL. Conferimos o retorno.
    try:
        ds = gdal.OpenEx(caminho_para_abrir(caminho), gdal.OF_VECTOR,
                         open_options=["HEADERS=FORCE"])
        if ds is not None:
            return ds
    except (AttributeError, RuntimeError):
        pass        # binding antigo, ou driver que nao aceita a opcao
    return ogr.Open(caminho_para_abrir(caminho))


def _abas_da_planilha(caminho: Path, raiz: Path) -> list:
    """
    Uma camada por aba da planilha.

    As tabelas de geoquimica do SGB separam o dado por meio amostral: a do ARIM
    Serido tem "Contagem" (1 linha, so um resumo), "Mineralometria" (169) e
    "Sedimento de corrente" (197). Ler so a primeira aba entregava a linha de
    resumo e escondia as 366 amostras.
    """
    from osgeo import ogr        # noqa: F401  (usado pelo _abrir_planilha)

    itens = []
    ds = None
    try:
        ds = _abrir_planilha(caminho)
        if ds is None:
            item = CamadaEncontrada(caminho, raiz, "tabela")
            item.erro = "não foi possível abrir"
            return [item]

        varias = ds.GetLayerCount() > 1
        for i in range(ds.GetLayerCount()):
            camada = ds.GetLayer(i)
            definicao = camada.GetLayerDefn()
            item = CamadaEncontrada(caminho, raiz, "tabela")
            if varias:
                item.aba = camada.GetName()
                item.nome = f"{caminho.stem[:40]} — {camada.GetName()}"
            item.feicoes = camada.GetFeatureCount()
            item.coordenadas = _achar_coordenadas(
                definicao.GetFieldDefn(j).GetName()
                for j in range(definicao.GetFieldCount()))
            itens.append(item)
    except Exception as e:                          # noqa: BLE001
        item = CamadaEncontrada(caminho, raiz, "tabela")
        item.erro = f"não foi possível ler: {e}"
        itens = [item]
    finally:
        ds = None
    return itens


def _achar_coordenadas(campos) -> tuple:
    """
    Procura as colunas de coordenada numa tabela.

    As planilhas de geoquimica do SGB trazem LATITUDE e LONGITUDE — a tabela do
    Projeto Calcario Itaituba, por exemplo. Saber disso nao muda o que o plugin
    faz hoje (adiciona como tabela, sem geometria), mas e a informacao que diz
    ao usuario que aquela planilha pode virar pontos no mapa.
    """
    nomes = {c.lower().strip(): c for c in campos}
    lat = next((nomes[n] for n in COLUNAS_LATITUDE if n in nomes), None)
    lon = next((nomes[n] for n in COLUNAS_LONGITUDE if n in nomes), None)
    return (lat, lon) if lat and lon else None


def _subcamadas_vetoriais(caminho: Path) -> list:
    """
    Os nomes das camadas dentro de um arquivo vetorial.

    Um .shp tem uma so, mas KML, KMZ, GeoPackage e GML tem quantas quiserem. O
    KML de Regencia, por exemplo, traz "Drenagem" (27 feicoes), "Corpos
    d'agua" (60) e "Litologia" (23): abrir so a primeira entregava 27 de 110 e
    descartava o resto em silencio.

    Lista vazia quando nao da para perguntar (OGR ausente, arquivo ilegivel):
    o chamador segue pelo caminho de sempre, de uma camada so.
    """
    try:
        from osgeo import gdal
    except ImportError:
        return []
    try:
        gdal.PushErrorHandler("CPLQuietErrorHandler")
        try:
            ds = gdal.OpenEx(caminho_longo(caminho), gdal.OF_VECTOR)
            if ds is None:
                return []
            return [ds.GetLayer(i).GetName() for i in range(ds.GetLayerCount())]
        finally:
            gdal.PopErrorHandler()
    except Exception:
        return []


def _uma_por_subcamada(caminho: Path, raiz: Path, nomes: list) -> list:
    """Um item do dialogo para cada camada de dentro do arquivo."""
    from qgis.core import QgsWkbTypes

    itens = []
    for nome in nomes:
        item = CamadaEncontrada(caminho, raiz, "vetor")
        item.aba = nome
        item.nome = f"{caminho.stem[:40]} — {nome}"
        camada = abrir_camada(item)
        if camada is None or not camada.isValid():
            item.erro = "não foi possível abrir"
            itens.append(item)
            continue
        item.geometria = QgsWkbTypes.geometryDisplayString(
            camada.geometryType())
        item.feicoes = camada.featureCount()
        crs = camada.crs()
        item.crs = crs.authid() or (crs.description() if crs.isValid() else "")
        if not crs.isValid():
            item.erro = "sem sistema de coordenadas"
        itens.append(item)
    return itens


def inspecionar(raiz: Path) -> list:
    """
    Abre cada candidata e le o que descreve a camada: geometria e feicoes no
    caso vetorial, dimensoes e bandas no raster.

    Precisa do QGIS carregado. Uma camada que nao abre entra na lista mesmo
    assim, com `erro` preenchido: e melhor o usuario ver "nao abriu" do que o
    arquivo sumir sem explicacao.
    """
    from qgis.core import QgsWkbTypes

    resultado = []
    for caminho, especie in listar_arquivos(raiz):
        if especie == "tabela":
            resultado.extend(_abas_da_planilha(caminho, raiz))
            continue
        if especie == "vetor":
            nomes = _subcamadas_vetoriais(caminho)
            if len(nomes) > 1:
                resultado.extend(_uma_por_subcamada(caminho, raiz, nomes))
                continue

        item = CamadaEncontrada(caminho, raiz, especie)
        if caminho.suffix.lower() == ".shp":
            item.codificacao = _codificacao(caminho)

        if especie == "arquivo":
            # Nao e camada, mas o usuario precisa saber que veio no pacote.
            item.dimensoes = _tamanho_legivel(caminho)
            resultado.append(item)
            continue

        camada = abrir_camada(item)
        if camada is None or not camada.isValid():
            item.erro = "não foi possível abrir"
            resultado.append(item)
            continue

        if especie == "raster":
            item.bandas = camada.bandCount()
            item.dimensoes = f"{camada.width():,}×{camada.height():,}".replace(
                ",", ".")
        elif especie == "nuvem":
            item.feicoes = camada.pointCount()
        elif especie == "tabela":
            item.feicoes = camada.featureCount()
            item.coordenadas = _achar_coordenadas(
                f.name() for f in camada.fields())
            # Tabela nao tem CRS, e isso nao e defeito: sair aqui evita
            # marca-la como "sem sistema de coordenadas".
            resultado.append(item)
            continue
        else:
            item.geometria = QgsWkbTypes.geometryDisplayString(
                camada.geometryType())
            item.feicoes = camada.featureCount()

        crs = camada.crs()
        item.crs = crs.authid() or (crs.description() if crs.isValid() else "")
        if not crs.isValid():
            item.erro = "sem sistema de coordenadas"
        resultado.append(item)
    return resultado


def adicionar_ao_projeto(itens, nome_grupo: str, em_pontos: bool = False,
                         crs_authid: str = CRS_PADRAO, juntar: bool = False,
                         prontos: dict = None):
    """
    Adiciona as camadas num grupo com o nome do pacote, recolhido.

    Devolve (adicionadas, falhas). O grupo entra no topo da arvore para nao se
    perder embaixo de tudo quando ja ha muita coisa no projeto.

    Vetores vao acima dos rasters: um GeoTIFF de geofisica adicionado por cima
    esconderia os lineamentos e o limite da folha.

    Com `juntar`, a tabela que tem plano de juncao (`item.juncao`) entra como
    camada de pontos, um por linha da planilha, na coordenada da amostra do
    shape — ver geoquimica.py.

    `prontos` e {id(item): caminho} das tabelas que a tarefa em segundo plano
    ja converteu (tarefa_tabelas.py). Para essas, aqui so resta abrir o
    GeoPackage — a conversao nao roda de novo na thread da interface.
    """
    from qgis.core import QgsProject, QgsVectorLayer
    prontos = prontos or {}

    projeto = QgsProject.instance()
    grupo = projeto.layerTreeRoot().insertGroup(0, nome_grupo)
    grupo.setExpanded(False)

    ordem = {"vetor": 0, "nuvem": 1, "raster": 2, "tabela": 3}
    ordenados = sorted(itens, key=lambda i: (ordem.get(i.especie, 9),
                                             i.subpasta, i.nome))
    adicionadas, falhas = [], []
    for item in ordenados:
        if id(item) in prontos:
            camada = QgsVectorLayer(caminho_para_abrir(prontos[id(item)]),
                                    item.nome, "ogr")
        elif juntar and item.especie == "tabela" and item.juncao:
            try:
                from . import geoquimica
                caminho, _gravadas, _fora = geoquimica.juntar(
                    item.juncao, nome_camada=item.nome)
                camada = QgsVectorLayer(caminho_para_abrir(caminho),
                                        item.nome, "ogr")
            except Exception:
                # Juntar falhou: melhor a tabela crua do que nada.
                camada = abrir_camada(item)
        elif (em_pontos and item.especie == "tabela" and item.coordenadas):
            try:
                caminho, _gravadas, _puladas = criar_pontos(item, crs_authid)
                camada = QgsVectorLayer(str(caminho), item.nome, "ogr")
            except Exception:
                # Espacializar falhou: melhor a tabela crua do que nada.
                camada = abrir_camada(item)
        else:
            camada = abrir_camada(item)
        if camada is None or not camada.isValid():
            falhas.append(item)
            continue
        projeto.addMapLayer(camada, False)     # False: nao inserir na raiz
        grupo.addLayer(camada)
        adicionadas.append(camada)

    if not adicionadas:
        projeto.layerTreeRoot().removeChildNode(grupo)
    return adicionadas, falhas
