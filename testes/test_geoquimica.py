# -*- coding: utf-8 -*-
"""
test_geoquimica.py — A juncao da planilha de analises com o shape das amostras.

    "C:\\Program Files\\QGIS 4.0.1\\bin\\python-qgis.bat" testes\\test_geoquimica.py

Os casos aqui nao sao invencao: cada um e uma situacao medida nos 337 pacotes
de resultados analiticos do acervo (207 shapes, 1.178 abas, 862 mil linhas com
dado). Os nomes de coluna, os numeros de amostra e as grafias sao os reais.
"""

import csv
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from acervo_cprm import geoquimica as g              # noqa: E402
from acervo_cprm import pacote                       # noqa: E402


class TesteColunasChave(unittest.TestCase):

    def test_todas_as_grafias_do_acervo(self):
        """Seis grafias de campo e oito de laboratorio, nas 1.178 abas."""
        for nome in ("Num_Campo", "NUM_CAMPO", "num_campo", "Num_campo",
                     "NÚMERO_DE_CAMPO", "NUMERO_DE_CAMPO", "NÚMERO DE CAMPO"):
            with self.subTest(campo=nome):
                self.assertEqual(g.colunas_chave(["CLASSE", nome]),
                                 (nome, None))
        for nome in ("Num_Lab", "NUM_LAB", "num_lab", "num_Lab", "Num_lab",
                     "NÚMERO_DE_LABORATÓRIO", "NUMERO_DE_LABORATORIO",
                     "NÚMERO DE LABORATÓRIO"):
            with self.subTest(lab=nome):
                self.assertEqual(g.colunas_chave(["CLASSE", nome]),
                                 (None, nome))

    def test_nao_confunde_coluna_parecida(self):
        """
        "LABORATÓRIO" e o NOME do laboratorio, coluna de mais de 400 abas, e
        "Obs_campo" e observacao de campo. Sem ancorar a expressao nas duas
        pontas, as duas virariam chave — e nada casaria.
        """
        nomes = ["LABORATÓRIO", "Laboratório", "Obs_campo", "OBS_CAMPO",
                 "Centro_Cus", "JOB", "Nome do Campo", "NUM_CAMPO_ANTIGO"]
        self.assertEqual(g.colunas_chave(nomes), (None, None))

    def test_devolve_o_nome_original(self):
        """E por ele que o valor e lido: ha nome com espaco no acervo."""
        campo, lab = g.colunas_chave(["num_campo ", " NUM_LAB"])
        self.assertEqual((campo, lab), ("num_campo ", " NUM_LAB"))


class TesteChave(unittest.TestCase):

    def test_espaco_e_caixa_nao_contam(self):
        """17 abas trazem "JAV906  " e o shape do mesmo pacote "JAV906"."""
        self.assertEqual(g.chave("JAV906  "), g.chave("jav906"))
        self.assertEqual(g.chave(None), "")
        self.assertEqual(g.chave("   "), "")

    def test_a_frouxa_ignora_zero_a_esquerda_e_separador(self):
        """Serra do Repartimento: "S-472" na planilha, "S-0472" no shape."""
        self.assertEqual(g.chave_frouxa("4264-FB-S-472"),
                         g.chave_frouxa("4264-FB-S-0472"))
        self.assertEqual(g.chave_frouxa("1510-MS-B--B-0008"),
                         g.chave_frouxa("1510-MS-B-B-8"))

    def test_a_frouxa_nao_junta_amostras_diferentes(self):
        self.assertNotEqual(g.chave_frouxa("2319-EM-R-0028A"),
                            g.chave_frouxa("2319-EM-R-0028B"))
        self.assertNotEqual(g.chave_frouxa("2319-EM-R-0028"),
                            g.chave_frouxa("2319-EM-R-0128"))


class TesteCasar(unittest.TestCase):
    """O casamento em si, sem GDAL: `Indice` e `casar` sao puros."""

    def setUp(self):
        self.indice = g.Indice([
            # fid, campo, lab, xy
            (0, "2319-NP-R-0001", "JAV906", (-48.60, -27.40)),
            (1, "2319-EM-R-0028A", "JAV907", (-48.61, -27.41)),
            # mesma amostra de campo, duas de laboratorio, MESMO ponto
            (2, "2159-FA-S-0004", "IAH411", (-48.85, -24.74)),
            (3, "2159-FA-S-0004", "IAH999", (-48.85, -24.74)),
            # mesma amostra de campo, duas de laboratorio, pontos DIFERENTES
            (4, "1765-EF-L-01000", "KAA001", (-48.00, -24.00)),
            (5, "1765-EF-L-01000", "KAA002", (-48.90, -24.90)),
            # sem numero de laboratorio no shape
            (6, "4264-FB-S-0472", None, (-50.00, -4.00)),
        ])

    def test_o_laboratorio_e_a_primeira_chave(self):
        self.assertEqual(g.casar("2319-NP-R-0001", "JAV906  ", self.indice),
                         (0, g.POR_LAB))

    def test_o_laboratorio_prevalece_sobre_o_campo(self):
        """
        Em 0,48% das linhas os dois numeros apontam para amostras diferentes.
        O de laboratorio e o que identifica a analise.
        """
        self.assertEqual(g.casar("2319-EM-R-0028A", "JAV906", self.indice),
                         (0, g.POR_LAB))

    def test_o_laboratorio_separa_o_campo_repetido(self):
        """
        O numero de campo se repete no shape em 119 dos 207 pacotes, e o que
        muda entre as feicoes e o numero de laboratorio. Por campo, a linha
        cairia nas duas; por laboratorio, cai em uma so.
        """
        self.assertEqual(g.casar("1765-EF-L-01000", "KAA002", self.indice),
                         (5, g.POR_LAB))

    def test_sem_laboratorio_vale_o_campo(self):
        self.assertEqual(g.casar("2319-NP-R-0001", None, self.indice),
                         (0, g.POR_CAMPO))
        self.assertEqual(g.casar("2319-NP-R-0001", "NAOEXISTE", self.indice),
                         (0, g.POR_CAMPO))

    def test_a_grafia_aproximada_e_a_ultima_tentativa(self):
        self.assertEqual(g.casar("4264-FB-S-472", None, self.indice),
                         (6, g.POR_CAMPO_FROUXO))

    def test_campo_repetido_no_mesmo_ponto_e_aceito(self):
        """A analise cai no lugar certo qualquer que seja a feicao."""
        fid, como = g.casar("2159-FA-S-0004", None, self.indice)
        self.assertIn(fid, (2, 3))
        self.assertEqual(como, g.POR_CAMPO)

    def test_campo_repetido_em_pontos_diferentes_e_recusado(self):
        """
        Coordenada errada e pior que linha recusada — a regra do plugin. A
        linha fica de fora e e contada, em vez de cair num ponto escolhido ao
        acaso.
        """
        self.assertEqual(g.casar("1765-EF-L-01000", None, self.indice),
                         (None, g.AMBIGUA))

    def test_sem_par_e_sem_chave(self):
        self.assertEqual(g.casar("9999-XX-X-0001", "ZZZ000", self.indice),
                         (None, g.SEM_PAR))
        self.assertEqual(g.casar(None, "  ", self.indice),
                         (None, g.SEM_CHAVE))


# ─── Com GDAL: pacote sintetico no molde dos reais ───────────────────────────

#: Campos do shape, como no acervo: caixa mista e cortados em 10 caracteres.
CAMPOS_SHAPE = ["Projeto", "Classe", "Num_Campo", "Num_Lab", "pH"]

AMOSTRAS = [
    # projeto, classe, num_campo, num_lab, pH, lon, lat
    ("Biguaçu", "Rocha", "2319-NP-R-0001", "JAV906", "5.5", -48.60, -27.40),
    ("Biguaçu", "Rocha", "2319-EM-R-0028A", "JAV907", "6.0", -48.61, -27.41),
    ("Biguaçu", "Solo", "2319-AK-L-0017", None, "4.8", -48.62, -27.42),
]

CABECALHO = ["PROJETO_AMOSTRAGEM", "CLASSE", "NUM_CAMPO", "NUM_LAB",
             "ABERTURA", "LEITURA", "pH", "Mo_ppm ", "Cu_ppm "]

LINHAS = [
    # a mesma amostra por dois metodos: o mesmo elemento, valores diferentes
    ["Biguaçu", "Rocha", "2319-NP-R-0001", "JAV906  ", "HNO3 a Frio",
     "Absorção Atômica", "", "< 2", "15"],
    ["Biguaçu", "Rocha", "2319-NP-R-0001", "JAV906  ", "",
     "Espectrografia Ótica de Emissão", "", "ND", ""],
    ["Biguaçu", "Rocha", "2319-EM-R-0028A", "JAV907  ", "HNO3 a Frio",
     "Absorção Atômica", "7.1", "3", "22"],
    # shape sem numero de laboratorio: casa pelo campo
    ["Biguaçu", "Solo", "2319-AK-L-0017", "JAX494", "", "Colorimetria",
     "", "", "9"],
    # amostra que nao esta no shape
    ["Biguaçu", "Rocha", "2319-XX-R-9999", "ZZZ000", "", "", "", "1", "1"],
    # linha em branco, como as que vao ate o limite do Excel
    ["", "", "", "", "", "", "", "", ""],
]


def criar_pacote(pasta: Path, com_shape=True, linhas=LINHAS,
                 cabecalho=CABECALHO, nome_tabela="Biguaçu - Rocha.csv"):
    """Shape de amostras mais planilha de analises, sem coordenada."""
    from osgeo import ogr, osr
    if com_shape:
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(4674)
        ds = ogr.GetDriverByName("ESRI Shapefile").CreateDataSource(
            str(pasta / "Biguacu.shp"))
        camada = ds.CreateLayer("Biguacu", srs, ogr.wkbPoint,
                                ["ENCODING=UTF-8"])
        for nome in CAMPOS_SHAPE:
            camada.CreateField(ogr.FieldDefn(nome, ogr.OFTString))
        for *valores, lon, lat in AMOSTRAS:
            f = ogr.Feature(camada.GetLayerDefn())
            for i, v in enumerate(valores):
                if v is not None:
                    f.SetField(i, v)
            ponto = ogr.Geometry(ogr.wkbPoint)
            ponto.AddPoint_2D(lon, lat)
            f.SetGeometry(ponto)
            camada.CreateFeature(f)
        ds = None
    tabela = pasta / nome_tabela
    with open(tabela, "w", encoding="utf-8", newline="") as arq:
        w = csv.writer(arq)
        w.writerow(cabecalho)
        w.writerows(linhas)
    return tabela


class TesteJuncao(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="geoq_"))
        self.tabela = criar_pacote(self.tmp)
        self.shape = self.tmp / "Biguacu.shp"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _plano(self):
        return g.planejar(self.tabela, None, self.shape)

    def _feicoes(self, caminho):
        from osgeo import ogr
        ds = ogr.Open(str(caminho))
        camada = ds.GetLayer(0)
        nomes = [camada.GetLayerDefn().GetFieldDefn(i).GetName()
                 for i in range(camada.GetLayerDefn().GetFieldCount())]
        saida = []
        for f in camada:
            d = {n: f.GetField(n) for n in nomes}
            d["_xy"] = (f.GetGeometryRef().GetX(), f.GetGeometryRef().GetY())
            saida.append(d)
        crs = camada.GetSpatialRef().GetAuthorityCode(None)
        ds = None
        return nomes, saida, crs

    def test_o_plano_conta_antes_de_gravar(self):
        p = self._plano()
        self.assertEqual(p.linhas, 5, "a linha em branco entrou na conta")
        self.assertEqual(p.casadas, 4)
        self.assertEqual(p.por[g.POR_LAB], 3)
        self.assertEqual(p.por[g.POR_CAMPO], 1)
        self.assertEqual(p.fora[g.SEM_PAR], 1)
        self.assertEqual(p.chave_usada, "NUM_LAB")
        self.assertIn("4 de 5", p.resumo)
        self.assertFalse(list(self.tmp.glob("*.gpkg")), "planejar gravou")

    def test_um_ponto_por_linha_da_planilha(self):
        """
        A amostra analisada por dois metodos vira DOIS pontos no mesmo lugar,
        com ABERTURA e LEITURA dizendo qual e qual. O mesmo elemento da
        valores diferentes por metodo em 516 abas do acervo — achatar em uma
        linha por amostra obrigaria a escolher um.
        """
        destino, gravadas, de_fora = g.juntar(self._plano())
        self.assertEqual((gravadas, de_fora), (4, 1))
        _, feicoes, crs = self._feicoes(destino)
        self.assertEqual(crs, "4674", "o CRS e o do shape")
        da_amostra = [f for f in feicoes if f["Num_Campo"] == "2319-NP-R-0001"]
        self.assertEqual(len(da_amostra), 2)
        self.assertEqual({f["_xy"] for f in da_amostra}, {(-48.60, -27.40)})
        self.assertEqual({f["Mo_ppm"] for f in da_amostra}, {"< 2", "ND"})
        self.assertEqual({f["LEITURA"] for f in da_amostra},
                         {"Absorção Atômica",
                          "Espectrografia Ótica de Emissão"})

    def test_atributos_do_shape_e_da_planilha_juntos(self):
        destino, _, _ = g.juntar(self._plano())
        nomes, feicoes, _ = self._feicoes(destino)
        # primeiro quem e a amostra, depois o que foi medido nela
        self.assertEqual(nomes[:len(CAMPOS_SHAPE)], CAMPOS_SHAPE)
        f = next(x for x in feicoes if x["Num_Lab"] == "JAV907")
        self.assertEqual(f["Projeto"], "Biguaçu")
        self.assertEqual(f["Cu_ppm"], "22")
        self.assertEqual(f[g.CAMPO_PROCEDENCIA], g.POR_LAB)

    def test_coluna_de_mesmo_nome_nao_e_sobrescrita(self):
        """
        "Classe" e "pH" existem dos dois lados e nao sao a mesma coisa: o pH
        do shape e de campo, o da planilha e de laboratorio. O GeoPackage nao
        distingue caixa, entao "CLASSE" colidiria com "Classe".
        """
        destino, _, _ = g.juntar(self._plano())
        nomes, feicoes, _ = self._feicoes(destino)
        self.assertIn("pH", nomes)
        self.assertIn("pH" + g.SUFIXO_COLISAO, nomes)
        self.assertIn("CLASSE" + g.SUFIXO_COLISAO, nomes)
        self.assertEqual(len({n.lower() for n in nomes}), len(nomes))
        f = next(x for x in feicoes if x["Num_Lab"] == "JAV907")
        self.assertEqual(f["pH"], "6.0")                        # de campo
        self.assertEqual(f["pH" + g.SUFIXO_COLISAO], "7.1")     # de laboratorio

    def test_nome_de_coluna_perde_o_espaco_sobrando(self):
        """O acervo tem "Mo_ppm " e " LEITURA" com espaco."""
        destino, _, _ = g.juntar(self._plano())
        nomes, _, _ = self._feicoes(destino)
        self.assertIn("Mo_ppm", nomes)
        self.assertEqual([n for n in nomes if n != n.strip()], [])

    def test_shape_sem_laboratorio_casa_pelo_campo(self):
        destino, _, _ = g.juntar(self._plano())
        _, feicoes, _ = self._feicoes(destino)
        f = next(x for x in feicoes if x["Num_Campo"] == "2319-AK-L-0017")
        self.assertEqual(f[g.CAMPO_PROCEDENCIA], g.POR_CAMPO)
        self.assertEqual(f["_xy"], (-48.62, -27.42))

    def test_avisa_quando_campo_e_laboratorio_discordam(self):
        linhas = [["Biguaçu", "Rocha", "2319-EM-R-0028A", "JAV906", "", "",
                   "", "1", "1"]]
        tabela = criar_pacote(self.tmp, com_shape=False, linhas=linhas,
                              nome_tabela="discorda.csv")
        p = g.planejar(tabela, None, self.shape)
        self.assertEqual(p.casadas, 1)
        self.assertEqual(p.discordantes, 1)
        self.assertTrue(any("laboratorio" in d for d in p.detalhes))

    def test_nada_casa_nao_deixa_arquivo_para_tras(self):
        linhas = [["X", "Rocha", "0000-XX-R-0001", "QQQ111", "", "", "",
                   "1", "1"]]
        tabela = criar_pacote(self.tmp, com_shape=False, linhas=linhas,
                              nome_tabela="nada.csv")
        p = g.planejar(tabela, None, self.shape)
        self.assertFalse(p.vale_a_pena)
        with self.assertRaises(ValueError):
            g.juntar(p)
        self.assertFalse(list(self.tmp.glob("nada*.gpkg")))

    def test_tabela_sem_coluna_chave_nao_tem_plano(self):
        """Elevacao do Rio Grande e HYBRAS: 86 abas sem as colunas."""
        tabela = criar_pacote(self.tmp, com_shape=False,
                              cabecalho=["code", "Depth", "horizon"],
                              linhas=[["a", "1", "A"]],
                              nome_tabela="hybras.csv")
        self.assertIsNone(g.planejar(tabela, None, self.shape))

    def test_nao_trava_a_planilha_nem_o_shape(self):
        """Mesmo cuidado de `criar_pontos`: o Windows nao pode recusar."""
        g.juntar(self._plano())
        os.remove(self.tabela)
        os.remove(self.shape)
        self.assertFalse(self.tabela.exists())

    def test_juntar_de_novo_substitui_a_saida(self):
        destino, _, _ = g.juntar(self._plano())
        destino2, gravadas, _ = g.juntar(self._plano())
        self.assertEqual(destino, destino2)
        self.assertEqual(gravadas, 4)
        self.assertEqual(len(self._feicoes(destino)[1]), 4)


class TesteProgressoECancelamento(unittest.TestCase):
    """O que a barra do painel precisa: progresso frequente e cancelar."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="geoqc_"))
        n = g.PASSO_PROGRESSO * 3 + 7
        linhas = [["Biguaçu", "Rocha", "2319-NP-R-0001", "JAV906", "", str(i),
                   "", "1", "1"] for i in range(n)]
        self.tabela = criar_pacote(self.tmp, linhas=linhas)
        self.plano = g.planejar(self.tabela, None, self.tmp / "Biguacu.shp")
        self.esperadas = n

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_progresso_e_chamado_varias_vezes(self):
        chamadas = []
        _, gravadas, _ = g.juntar(
            self.plano, progresso=lambda feitas, total: chamadas.append(
                (feitas, total)))
        self.assertEqual(gravadas, self.esperadas)
        self.assertGreaterEqual(len(chamadas), 3)
        self.assertEqual({t for _, t in chamadas}, {self.esperadas})
        self.assertEqual([f for f, _ in chamadas],
                         sorted(f for f, _ in chamadas))

    def test_cancelar_nao_deixa_arquivo_pela_metade(self):
        """Uma camada com metade das analises e pior que camada nenhuma."""
        with self.assertRaises(g.Cancelado):
            g.juntar(self.plano, cancelado=lambda: True)
        self.assertFalse(list(self.tmp.glob("*.gpkg")))

    def test_dez_mil_linhas_vazias_encerram_a_leitura(self):
        """
        Seis abas do acervo vao ate o limite do Excel, 1.048.575 linhas, com
        umas centenas de linhas de dado. Atravessar o resto custava 35 s por
        aba na thread da interface. Uma lacuna menor que o limite nao encerra.
        """
        vazia = [""] * len(CABECALHO)
        dado = ["Biguaçu", "Rocha", "2319-NP-R-0001", "JAV906", "", "", "",
                "1", "1"]
        linhas = ([dado] + [vazia] * 200 + [dado]
                  + [vazia] * (g.LIMITE_DE_VAZIAS + 5) + [dado])
        tabela = criar_pacote(self.tmp, com_shape=False, linhas=linhas,
                              nome_tabela="lacuna.csv")
        p = g.planejar(tabela, None, self.tmp / "Biguacu.shp")
        self.assertEqual(p.linhas, 2, "a lacuna curta encerrou, ou a longa não")


class TesteNoPacote(unittest.TestCase):
    """Pelo caminho que o painel percorre: inspecionar, planejar, adicionar."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="geoqp_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_tabela_do_pacote_ganha_o_plano(self):
        criar_pacote(self.tmp)
        itens = pacote.inspecionar(self.tmp)
        self.assertEqual(g.planejar_pacote(itens), 1)
        tabela = next(i for i in itens if i.especie == "tabela")
        self.assertIsNotNone(tabela.juncao)
        self.assertEqual(tabela.juncao.shape.name, "Biguacu.shp")
        self.assertIn("casa com o shape", tabela.descricao)

    def test_pacote_sem_shape_nao_tem_juncao(self):
        """132 pacotes: a planilha traz LATITUDE/LONGITUDE e segue por ali."""
        criar_pacote(
            self.tmp, com_shape=False,
            cabecalho=["NÚMERO_DE_CAMPO", "NÚMERO_DE_LABORATÓRIO",
                       "LATITUDE", "LONGITUDE", "Cu_ppm"],
            linhas=[["2159-FA-S-0004", "IAH411", "-24.74", "-48.85", "9"]])
        itens = pacote.inspecionar(self.tmp)
        self.assertEqual(g.planejar_pacote(itens), 0)
        self.assertIsNone(itens[0].juncao)
        self.assertEqual(itens[0].coordenadas, ("LATITUDE", "LONGITUDE"))

    def test_outro_shape_no_pacote_nao_atrapalha(self):
        """
        A Folha Iguatu traz tres shapes; so um e o das amostras. Os de
        afloramento nao tem as colunas-chave e ficam de fora da escolha.
        """
        from osgeo import ogr, osr
        criar_pacote(self.tmp)
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(4674)
        ds = ogr.GetDriverByName("ESRI Shapefile").CreateDataSource(
            str(self.tmp / "Afloramentos.shp"))
        camada = ds.CreateLayer("Afloramentos", srs, ogr.wkbPoint)
        camada.CreateField(ogr.FieldDefn("ESTACAO", ogr.OFTString))
        f = ogr.Feature(camada.GetLayerDefn())
        ponto = ogr.Geometry(ogr.wkbPoint)
        ponto.AddPoint_2D(-39.0, -6.0)
        f.SetGeometry(ponto)
        camada.CreateFeature(f)
        ds = None
        itens = pacote.inspecionar(self.tmp)
        g.planejar_pacote(itens)
        tabela = next(i for i in itens if i.especie == "tabela")
        self.assertEqual(tabela.juncao.shape.name, "Biguacu.shp")

    def test_a_saida_nao_vira_camada_extra(self):
        """
        O GeoPackage da juncao fica ao lado da planilha. Listar de novo
        mostraria as mesmas analises duas vezes; a juncao e reofertada a
        partir da planilha, como na espacializacao.
        """
        criar_pacote(self.tmp)
        itens = pacote.inspecionar(self.tmp)
        g.planejar_pacote(itens)
        tabela = next(i for i in itens if i.especie == "tabela")
        destino, _, _ = g.juntar(tabela.juncao)
        self.assertTrue(destino.exists())
        self.assertTrue(destino.name.endswith("_analises.gpkg"))
        self.assertEqual(len(pacote.inspecionar(self.tmp)), len(itens))

    def test_adicionar_ao_projeto_entrega_pontos(self):
        from qgis.core import QgsProject, QgsWkbTypes
        criar_pacote(self.tmp)
        itens = pacote.inspecionar(self.tmp)
        g.planejar_pacote(itens)
        tabela = [i for i in itens if i.especie == "tabela"]
        try:
            adicionadas, falhas = pacote.adicionar_ao_projeto(
                tabela, "teste", juntar=True)
            self.assertEqual(falhas, [])
            camada = adicionadas[0]
            self.assertEqual(camada.featureCount(), 4)
            self.assertEqual(camada.geometryType(),
                             QgsWkbTypes.GeometryType.PointGeometry)
            self.assertEqual(camada.crs().authid(), "EPSG:4674")
        finally:
            QgsProject.instance().clear()

    def test_sem_marcar_a_tabela_entra_como_tabela(self):
        from qgis.core import QgsProject, QgsWkbTypes
        criar_pacote(self.tmp)
        itens = pacote.inspecionar(self.tmp)
        g.planejar_pacote(itens)
        tabela = [i for i in itens if i.especie == "tabela"]
        try:
            adicionadas, _ = pacote.adicionar_ao_projeto(tabela, "teste")
            self.assertEqual(adicionadas[0].geometryType(),
                             QgsWkbTypes.GeometryType.NullGeometry)
            self.assertFalse(list(self.tmp.glob("*_analises.gpkg")))
        finally:
            QgsProject.instance().clear()


if __name__ == "__main__":
    from qgis.core import QgsApplication
    app = QgsApplication([], False)
    app.initQgis()
    try:
        unittest.main(exit=False, verbosity=2)
    finally:
        app.exitQgis()
