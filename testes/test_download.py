# -*- coding: utf-8 -*-
"""
test_download.py — A pasta de cada pacote e a pergunta "ja baixei isto?".

    python-qgis.bat testes/test_download.py

Sem rede: a tarefa de verdade baixa de um endereco file://.
"""

import io
import struct
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from qgis.core import QgsApplication                          # noqa: E402

APP = QgsApplication.instance() or QgsApplication([], True)
APP.initQgis()

from qgis.PyQt.QtCore import QUrl                             # noqa: E402
from qgis.PyQt.QtWidgets import QLabel                        # noqa: E402

from temporario import PastaTemporaria          # noqa: E402
from acervo_cprm import baixador, catalogo as cat, config, pacote  # noqa: E402

MEMBROS = {"SIG/a.shp": b"a" * 500, "SIG/b.shp": b"b" * 500,
           "leiame.txt": b"c" * 500}


class Fechou(BaseException):
    """O QGIS fechou neste ponto: nada depois disto roda."""


def _zip(membros=MEMBROS) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for nome, dados in membros.items():
            z.writestr(nome, dados)
    return buf.getvalue()


def _rar4(membros=MEMBROS) -> bytes:
    """RAR do formato antigo, sem compressao: 3 dos 43 do acervo."""
    def bloco(tipo, marcas, corpo):
        b = struct.pack("<BHH", tipo, marcas, 7 + len(corpo)) + corpo
        return struct.pack("<H", zlib.crc32(b) & 0xffff) + b
    saida = b"Rar!\x1a\x07\x00" + bloco(0x73, 0, bytes(6))
    for nome, dados in membros.items():
        nome = nome.replace("/", "\\").encode("cp850")
        saida += bloco(0x74, 0x8000, struct.pack(
            "<IIBIIBBHI", len(dados), len(dados), 2, zlib.crc32(dados),
            0x5a000000, 20, 0x30, len(nome), 32) + nome) + dados
    return saida + bloco(0x7b, 0x4000, b"")


def _rar5(membros=MEMBROS) -> bytes:
    """RAR do formato novo, sem compressao: 40 dos 43."""
    def v(n):
        saida = b""
        while True:
            n, b = n >> 7, n & 127
            saida += bytes([b | (128 if n else 0)])
            if not n:
                return saida

    def bloco(corpo):
        corpo = v(len(corpo)) + corpo
        return struct.pack("<I", zlib.crc32(corpo)) + corpo
    saida = b"Rar!\x1a\x07\x01\x00" + bloco(v(1) + v(0) + v(0))
    for nome, dados in membros.items():
        nome = nome.encode()
        saida += bloco(
            v(2) + v(2) + v(len(dados)) + v(4) + v(len(dados)) + v(32)
            + struct.pack("<I", zlib.crc32(dados)) + v(0) + v(0)
            + v(len(nome)) + nome) + dados
    return saida + bloco(v(5) + v(0) + v(0))


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = PastaTemporaria()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.destino = self.tmp / "destino"
        self.destino.mkdir()
        self.manter_zip = False
        original = config.ler
        config.ler = lambda k: (self.manter_zip if k == "manter_zip"
                                else original(k))
        self.addCleanup(setattr, config, "ler", original)

    def camada(self, id_="1", nome="pacote.zip", dados=None, tamanho=None):
        dados = _zip() if dados is None else dados
        fonte = self.tmp / f"fonte_{id_}"
        fonte.write_bytes(dados)
        return cat.Camada({
            "id": id_, "titulo": "T" + id_, "nivel_1": "N",
            "tipo": "SIG (Vetores)", "nome_arquivo": nome,
            "tamanho_bytes": str(len(dados) if tamanho is None else tamanho),
            "link_download": QUrl.fromLocalFile(str(fonte)).toString()})

    def tarefa(self, camada, forcar=False):
        return baixador.TarefaBaixar(camada, self.destino, forcar)

    def baixado(self, camada) -> bool:
        return baixador.esta_baixado(
            camada, baixador.caminhos_do_pacote(camada, self.destino)[1])

    def arquivos(self, camada) -> list:
        pasta = baixador.caminhos_do_pacote(camada, self.destino)[1]
        return sorted(p.relative_to(pasta).as_posix()
                      for p in pasta.rglob("*") if p.is_file())

    def pasta_antiga(self, camada, membros=MEMBROS) -> Path:
        """Uma pasta como a versao 1.1.0 deixava."""
        pasta = self.destino / cat.pasta_sem_id(camada)
        for nome, dados in membros.items():
            (pasta / nome).parent.mkdir(parents=True, exist_ok=True)
            (pasta / nome).write_bytes(dados)
        return pasta


class TestePasta(Base):
    def test_a_pasta_leva_o_id(self):
        c = self.camada("6059", "SC-21-Y-A-V_VETORES.zip")
        self.assertEqual(
            baixador.caminhos_do_pacote(c, self.destino)[1].name,
            "SC-21-Y-A-V_VETORES_6059")

    def test_duas_camadas_com_o_mesmo_arquivo(self):
        """O caso relatado: 6059 baixada, 4286 aparecia como baixada."""
        a = self.camada("6059", dados=_zip({"a.shp": b"a" * 99}))
        b = self.camada("4286", dados=_zip({"b.shp": b"b" * 99}))
        cat.marcar_pastas_ambiguas([a, b])
        self.assertTrue(self.tarefa(a).run())
        self.assertFalse(self.baixado(b))
        self.assertTrue(self.tarefa(b).run())
        self.assertEqual(self.arquivos(a), ["a.shp"])
        self.assertEqual(self.arquivos(b), ["b.shp"])

    def test_o_acervo_inteiro_sem_pasta_repetida(self):
        camadas = cat.carregar()
        nomes = {cat.pasta_com_id(c).lower() for c in camadas}
        self.assertEqual(len(nomes), len(camadas))

    def test_o_id_nao_alonga_o_maior_nome(self):
        """O ID cabe dentro dos 80 caracteres de sempre."""
        for c in cat.carregar():
            nome = cat.pasta_com_id(c)
            self.assertLessEqual(len(nome), cat.LIMITE_PASTA, nome)
            self.assertTrue(nome.endswith("_" + c.id), nome)

    def test_caminho_acima_do_limite_do_windows(self):
        longo = "/".join(["subpasta_" + "x" * 60] * 4) + "/litologia.shp"
        c = self.camada(nome="n" * 120 + ".zip", dados=_zip({longo: b"z" * 99}))
        t = self.tarefa(c)
        self.assertTrue(t.run(), t.mensagem)
        self.assertGreater(len(str(t.pasta_extraida / longo)), 260)
        self.assertEqual(
            [p.name for p, _ in pacote.listar_arquivos(t.pasta_extraida)],
            ["litologia.shp"])

    def test_pasta_antiga_continua_valendo(self):
        c = self.camada()
        antiga = self.pasta_antiga(c)
        self.assertTrue(self.baixado(c))
        self.assertEqual(
            baixador.caminhos_do_pacote(c, self.destino)[1], antiga)

    def test_pasta_antiga_disputada_nao_vale(self):
        a, b = self.camada("1"), self.camada("2")
        cat.marcar_pastas_ambiguas([a, b])
        self.pasta_antiga(a)
        self.assertFalse(self.baixado(a))
        self.assertFalse(self.baixado(b))

    def test_colisao_que_surge_depois_nao_muda_a_pasta_nova(self):
        """O 2489 era unico ate o SGB publicar o 8208 com o mesmo nome."""
        c = self.camada("2489")
        self.assertTrue(self.tarefa(c).run())
        cat.marcar_pastas_ambiguas([c, self.camada("8208")])
        self.assertTrue(self.baixado(c))


class TesteInterrupcao(Base):
    def test_ciclo_normal(self):
        c = self.camada()
        self.assertFalse(self.baixado(c))
        self.assertTrue(self.tarefa(c).run())
        self.assertTrue(self.baixado(c))
        self.assertEqual(self.arquivos(c), sorted(MEMBROS))

    def test_arquivo_solto(self):
        c = self.camada(nome="carta.pdf", dados=b"%PDF" + b"x" * 200)
        self.assertTrue(self.tarefa(c).run())
        self.assertTrue(self.baixado(c))
        self.assertEqual(self.arquivos(c), ["carta.pdf"])

    def test_fechou_durante_o_download(self):
        c = self.camada()
        t = self.tarefa(c)
        pacote.criar_pasta(t.pasta)
        t.parcial.write_bytes(_zip()[:100])
        self.assertFalse(self.baixado(c))
        self.assertTrue(self.tarefa(c).run())
        self.assertEqual(self.arquivos(c), sorted(MEMBROS))

    def _interromper_extracao(self, c, erro):
        t = self.tarefa(c)

        def parar(feitos, _total):
            raise erro
        t._progresso_extracao = parar
        return t

    def test_fechou_durante_a_extracao(self):
        c = self.camada()
        for self.manter_zip in (False, True):
            with self.assertRaises(Fechou):
                self._interromper_extracao(c, Fechou()).run()
            self.assertFalse(self.baixado(c))
            # o download estava inteiro: retoma sem ir a rede
            t = self.tarefa(c)
            t._baixar = lambda: self.fail("baixou de novo sem precisar")
            self.assertTrue(t.run(), t.mensagem)
            self.assertTrue(self.baixado(c))
            esperado = sorted(list(MEMBROS)
                              + (["pacote.zip"] if self.manter_zip else []))
            self.assertEqual(self.arquivos(c), esperado)
            import shutil
            shutil.rmtree(t.pasta_extraida)

    def test_disco_cheio_na_extracao(self):
        c = self.camada()
        t = self._interromper_extracao(c, OSError("disco cheio"))
        self.assertFalse(t.run())
        self.assertIn("disco cheio", t.mensagem)
        self.assertFalse(self.baixado(c))

    def test_fechou_durante_a_limpeza_do_baixar_de_novo(self):
        c = self.camada()
        self.assertTrue(self.tarefa(c).run())
        t = self.tarefa(c, forcar=True)
        original, apagados = t._apagar, []

        def apaga_um(p):
            if apagados:
                raise Fechou
            apagados.append(p)
            original(p)
        t._apagar = apaga_um
        rmtree = baixador.shutil.rmtree
        baixador.shutil.rmtree = lambda p, **k: apaga_um(p)
        try:
            with self.assertRaises(Fechou):
                t.run()
        finally:
            baixador.shutil.rmtree = rmtree
        self.assertFalse(self.baixado(c))

    def test_pacote_corrompido_nao_e_reaproveitado(self):
        """Tamanho certo e conteudo ruim: a proxima tentativa vai a rede."""
        c = self.camada()
        ruim = bytearray(_zip())
        ruim[60:200] = b"\0" * 140
        t = self.tarefa(c)
        pacote.criar_pasta(t.pasta)
        t.parcial.write_bytes(bytes(ruim))
        self.assertFalse(t.run())
        self.assertIn("corrompido", t.mensagem)
        self.assertFalse(self.baixado(c))
        self.assertTrue(self.tarefa(c).run())
        self.assertEqual(self.arquivos(c), sorted(MEMBROS))

    def test_falha_de_rede_com_sobra_na_pasta(self):
        """A metade extraida de antes nao pode passar por pacote inteiro."""
        c = self.camada()
        t = self.tarefa(c)
        pacote.criar_pasta(t.pasta)
        t.parcial.write_bytes(b"x")
        with open(t.pasta / "aberto_no_qgis.shp", "wb") as travado:
            travado.write(b"y")
            c.link = QUrl.fromLocalFile(str(self.tmp / "sumiu")).toString()
            self.assertFalse(self.tarefa(c).run())
        self.assertFalse(self.baixado(c))

    def test_outro_programa_segura_o_arquivo(self):
        c = self.camada()
        t = self.tarefa(c)
        original, preso = baixador.time.sleep, []
        extrair = t._extrair

        def extrair_e_prender():
            extrair()
            preso.append(open(t.parcial, "rb"))
        t._extrair = extrair_e_prender
        baixador.time.sleep = lambda _s: preso and preso.pop().close()
        try:
            self.assertTrue(t.run(), t.mensagem)
        finally:
            baixador.time.sleep = original
        self.assertTrue(self.baixado(c))

    def test_pasta_antiga_que_parou_na_extracao(self):
        c = self.camada()
        pasta = self.pasta_antiga(c, {"SIG/a.shp": b"a" * 10})
        (pasta / "pacote.zip").write_bytes(_zip())
        self.assertFalse(self.baixado(c))
        self.manter_zip = True              # ai o ZIP esta la de proposito
        self.assertTrue(self.baixado(c))
        self.manter_zip = False
        t = self.tarefa(c)
        t._baixar = lambda: self.fail("o ZIP antigo estava inteiro")
        self.assertTrue(t.run(), t.mensagem)
        self.assertEqual(self.arquivos(c), sorted(MEMBROS))

    def test_zip_que_por_dentro_e_pdf(self):
        """A Santa Maria da Vitoria (4574): `.zip` no nome, PDF no conteudo."""
        pdf = b"%PDF-1.6" + b"x" * 200
        c = self.camada(nome="carta.v2.zip", dados=pdf)
        self.assertTrue(self.tarefa(c).run())
        self.assertTrue(self.baixado(c))
        self.assertEqual(self.arquivos(c), ["carta.v2.pdf"])

    def test_pdf_com_nome_zip_ja_baixado_pela_1_1_0(self):
        pdf = b"%PDF-1.6" + b"x" * 200
        c = self.camada(nome="carta.zip", dados=pdf)
        for self.manter_zip in (False, True):
            self.pasta_antiga(c, {"carta.zip": pdf})
            self.assertFalse(self.baixado(c))
            t = self.tarefa(c)
            t._baixar = lambda: self.fail("so faltava trocar o nome")
            self.assertTrue(t.run(), t.mensagem)
            self.assertTrue(self.baixado(c))
            self.assertEqual(self.arquivos(c), ["carta.pdf"])


def _le_rar() -> bool:
    from osgeo import gdal
    return "/vsirar/" in gdal.GetFileSystemsPrefixes()


precisa_ler_rar = unittest.skipUnless(
    _le_rar(), "o GDAL deste QGIS nao le RAR")


class TesteRar(Base):
    """Os 43 pacotes que o SGB publica com nome `.zip` e conteudo RAR."""

    FORMATOS = (("RAR4", _rar4), ("RAR5", _rar5))

    @precisa_ler_rar
    def test_extrai_os_dois_formatos(self):
        membros = dict(MEMBROS, **{"São João/Água.txt": b"d" * 50})
        for id_, (rotulo, fazer) in enumerate(self.FORMATOS):
            with self.subTest(rotulo):
                c = self.camada(str(id_), dados=fazer(membros))
                t = self.tarefa(c)
                self.assertTrue(t.run(), t.mensagem)
                self.assertTrue(self.baixado(c))
                self.assertEqual(self.arquivos(c), sorted(membros))
                for nome, dados in membros.items():
                    self.assertEqual((t.pasta_extraida / nome).read_bytes(),
                                     dados)

    @precisa_ler_rar
    def test_guardado_sem_extrair_pela_1_1_0(self):
        """O RAR ja esta em disco: extrai dali, sem baixar de novo."""
        c = self.camada(dados=_rar5())
        for self.manter_zip in (False, True):
            self.pasta_antiga(c, {"pacote.zip": _rar5()})
            self.assertFalse(self.baixado(c))
        self.manter_zip = False
        t = self.tarefa(c)
        t._baixar = lambda: self.fail("o RAR ja estava em disco")
        self.assertTrue(t.run(), t.mensagem)
        self.assertEqual(self.arquivos(c), sorted(MEMBROS))

    @precisa_ler_rar
    def test_corrompido(self):
        for id_, (rotulo, fazer) in enumerate(self.FORMATOS):
            with self.subTest(rotulo):
                # Sem compressao, o leitor so acusa falta de dado; no RAR
                # compactado do SGB, byte trocado tambem vira falta.
                ruim = fazer({"a.shp": b"a" * 5000})[:-2000]
                c = self.camada(str(id_), dados=ruim)
                t = self.tarefa(c)
                self.assertFalse(t.run())
                self.assertIn("corrompido", t.mensagem)
                self.assertFalse(self.baixado(c))

    @precisa_ler_rar
    def test_nao_escreve_fora_da_pasta(self):
        c = self.camada(dados=_rar5({"../../fora.txt": b"x" * 99,
                                     "bom.txt": b"y" * 99}))
        self.tarefa(c).run()
        self.assertFalse(any(p.name == "fora.txt" and
                             self.destino not in p.parents
                             for p in self.tmp.rglob("*")))

    def test_qgis_sem_leitor_de_rar(self):
        """Fica guardado como veio, e nao em laco de "nao baixado"."""
        c, t = self._baixar_sem_leitor()
        self.assertEqual(self.arquivos(c), ["pacote.zip"])
        self.assertEqual(pacote.rar_guardado(t.pasta_extraida), "pacote.zip")

    def _baixar_sem_leitor(self):
        from osgeo import gdal
        with mock.patch.object(gdal, "GetFileSystemsPrefixes",
                               lambda: ["/vsizip/"]):
            c = self.camada(dados=_rar5())
            t = self.tarefa(c)
            self.assertTrue(t.run(), t.mensagem)
            self.assertTrue(self.baixado(c))
        return c, t

    @precisa_ler_rar
    def test_guardado_por_um_qgis_antigo_e_aberto_num_novo(self):
        """QGIS 3.28 e 4 no mesmo computador, com a mesma pasta de destino."""
        c, _ = self._baixar_sem_leitor()
        self.assertFalse(self.baixado(c))
        t = self.tarefa(c)
        t._baixar = lambda: self.fail("o RAR ja estava em disco")
        self.assertTrue(t.run(), t.mensagem)
        self.assertEqual(self.arquivos(c), sorted(MEMBROS))

    @precisa_ler_rar
    def test_guardado_junto_do_que_foi_extraido(self):
        """Com "manter o ZIP", o RAR fica na pasta e nao pede nova extracao."""
        self.manter_zip = True
        c = self.camada(dados=_rar5())
        t = self.tarefa(c)
        self.assertTrue(t.run(), t.mensagem)
        self.assertTrue(self.baixado(c))
        self.assertEqual(pacote.rar_guardado(t.pasta_extraida), "")


class TesteArquivoDentroDoArquivo(Base):
    """Tapajos, Carajas e Sudeste do Amazonas: quatro ZIP e um PDF."""

    DENTRO = {"F/GEOTIFF.zip": _zip({"mapa.tif": b"t" * 99}),
              "F/SHAPEFILE.zip": _zip({"a.shp": b"s" * 99}),
              "F/LEIA-ME.pdf": b"%PDF-1.4" + b"p" * 99}
    PRONTO = ["F/GEOTIFF/mapa.tif", "F/LEIA-ME.pdf", "F/SHAPEFILE/a.shp"]

    def test_extrai_os_de_dentro(self):
        c = self.camada(dados=_zip(self.DENTRO))
        t = self.tarefa(c)
        self.assertTrue(t.run(), t.mensagem)
        self.assertEqual(self.arquivos(c), self.PRONTO)

    def test_pasta_ja_baixada_e_completada_sem_rede(self):
        c = self.camada(dados=_zip(self.DENTRO))
        self.pasta_antiga(c, self.DENTRO)
        self.assertTrue(self.baixado(c))
        self.assertTrue(baixador.falta_extrair(c, self.destino))
        t = self.tarefa(c)
        with mock.patch.object(t, "_baixar", side_effect=AssertionError):
            self.assertTrue(t.run(), t.mensagem)
        self.assertEqual(self.arquivos(c), self.PRONTO)
        self.assertFalse(baixador.falta_extrair(c, self.destino))

    def test_o_pacote_guardado_nao_e_extraido_de_novo(self):
        self.manter_zip = True
        c = self.camada(dados=_zip(self.DENTRO))
        self.assertTrue(self.tarefa(c).run())
        esperado = self.PRONTO + ["pacote.zip"]
        self.assertEqual(self.arquivos(c), esperado)
        self.assertFalse(baixador.falta_extrair(c, self.destino))
        self.assertTrue(self.tarefa(c).run())
        self.assertEqual(self.arquivos(c), esperado)

    def test_nome_ja_tomado(self):
        """Fernando de Noronha traz FDN.tif e FDN.tif.zip lado a lado."""
        c = self.camada(dados=_zip({
            "FDN.tif": b"fora" * 9, "FDN.tif.zip": _zip({"FDN.tif": b"x"})}))
        self.assertTrue(self.tarefa(c).run())
        self.assertEqual(self.arquivos(c), ["FDN.tif", "FDN.tif (2)/FDN.tif"])

    def test_planilha_e_kmz_nao_sao_abertos(self):
        c = self.camada(dados=_zip({"a.kmz": _zip(), "b.xlsx": _zip()}))
        self.assertTrue(self.tarefa(c).run())
        self.assertEqual(self.arquivos(c), ["a.kmz", "b.xlsx"])

    def test_um_corrompido_nao_impede_os_outros(self):
        ruim = bytearray(_zip({"x.tif": b"x" * 500}))
        ruim[100] ^= 0xff
        c = self.camada(dados=_zip(dict(self.DENTRO, **{
            "F/A.zip": bytes(ruim)})))
        t = self.tarefa(c)
        self.assertTrue(t.run(), t.mensagem)
        self.assertEqual(self.arquivos(c), ["F/A.zip"] + self.PRONTO)

    def test_fechou_no_meio(self):
        c = self.camada(dados=_zip(self.DENTRO))
        pasta = self.pasta_antiga(c, self.DENTRO)
        with mock.patch.object(pacote.os, "replace", side_effect=Fechou):
            self.assertRaises(Fechou, self.tarefa(c).run)
        self.assertTrue((pasta / "F/GEOTIFF.zip").exists())
        self.assertTrue(self.tarefa(c).run())
        self.assertEqual(self.arquivos(c), self.PRONTO)

    def test_nao_escreve_fora_da_pasta(self):
        c = self.camada(dados=_zip({
            "a.zip": _zip({"../../../fora.txt": b"x" * 9})}))
        self.assertTrue(self.tarefa(c).run())
        self.assertEqual(self.arquivos(c), ["a/fora.txt"])

    def test_rar_dentro(self):
        if not _le_rar():
            self.skipTest("este GDAL nao le RAR")
        c = self.camada(dados=_zip({"1091/1100.rar": _rar5()}))
        self.assertTrue(self.tarefa(c).run())
        self.assertEqual(self.arquivos(c), [
            "1091/1100/SIG/a.shp", "1091/1100/SIG/b.shp",
            "1091/1100/leiame.txt"])

    def test_o_dialogo_oferece_adicionar(self):
        """So o PDF aparecia, e o dialogo dizia que nada abria no QGIS."""
        from acervo_cprm.dialogo_download import DialogoDownload
        c = self.camada(dados=_zip(self.DENTRO))
        pasta = self.pasta_antiga(c, self.DENTRO)
        d = DialogoDownload(c, self.destino, pasta)
        self.assertTrue(d.ja_em_disco)
        self.assertNotEqual(d.abriveis, 0)


class TesteUsuarioMexeNaPasta(Base):
    def test_apagar_um_arquivo_nao_muda_nada(self):
        c = self.camada()
        for self.manter_zip in (False, True):
            self.assertTrue(self.tarefa(c, forcar=True).run())
            pasta = baixador.caminhos_do_pacote(c, self.destino)[1]
            (pasta / "leiame.txt").unlink()
            self.assertTrue(self.baixado(c))

    def test_apagar_a_pasta(self):
        import shutil
        c = self.camada()
        t = self.tarefa(c)
        t.run()
        shutil.rmtree(t.pasta_extraida)
        self.assertFalse(self.baixado(c))


class TesteNomesCp850(unittest.TestCase):
    def _nome(self, bruto: bytes) -> str:
        info = zipfile.ZipInfo()
        info.flag_bits = 0
        info.filename = bruto.decode("cp437")
        return pacote.nome_corrigido(info)

    def test_os_nomes_do_acervo(self):
        for certo in ("São_Sebastião_Geoquimica_Solo.xlsx",
                      "LEIA_ME_Rio_Maranhão.pdf",
                      "Biguaçu - Geoquímica de Água.xlsx",
                      "LEIA_ME_Estudo_na_Área_A.pdf"):
            self.assertEqual(self._nome(certo.encode("cp850")), certo)

    def test_utf8_e_cp437_seguem_certos(self):
        self.assertEqual(self._nome("Formação Açu.shp".encode()),
                         "Formação Açu.shp")
        self.assertEqual(self._nome(b"Geol\xa2gica.kml"), "Geológica.kml")


class TesteTamanho(unittest.TestCase):
    def test_como_se_escreve_em_portugues(self):
        for n, texto in ((383000000, "365,3 MB"), (1073000000, "1.023,3 MB"),
                         (2**30, "1,0 GB"), (500, "500 B"), (0, "?")):
            self.assertEqual(cat.bytes_legivel(n), texto)


class TesteCopiaDoCatalogo(unittest.TestCase):
    """A copia de "Atualizar catalogo" diante de uma versao nova do plugin."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.copia = Path(tmp.name) / "catalogo_sig.csv"
        self.embutido = cat.carregar()

    def _gravar(self, linhas):
        import csv
        with open(self.copia, "w", encoding="utf-8", newline="") as f:
            e = csv.DictWriter(f, config.COLUNAS_CATALOGO, restval="")
            e.writeheader()
            e.writerows(linhas)

    @staticmethod
    def _linha(id_, titulo="T"):
        return {"id": id_, "titulo": titulo, "nivel_1": "ZZ", "tipo": "KML",
                "nome_arquivo": id_ + ".zip", "tamanho_bytes": "1"}

    def test_sem_copia(self):
        self.assertEqual(len(cat.carregar_com_copia(self.copia, "")),
                         len(self.embutido))

    def test_copia_feita_com_este_plugin_vale_sozinha(self):
        self._gravar([self._linha("1")])
        self.assertEqual(len(cat.carregar_com_copia(
            self.copia, cat.assinatura_do_embutido())), 1)

    def test_copia_de_outra_versao_nao_esconde_o_embutido(self):
        """Media: copia de 1.000 camadas, e o painel mostrava so as 1.000."""
        conhecido = self.embutido[0]
        self._gravar([self._linha(conhecido.id, "titulo velho"),
                      self._linha("999999")])
        for assinatura in ("", "00000000"):
            juntas = cat.carregar_com_copia(self.copia, assinatura)
            self.assertEqual(len(juntas), len(self.embutido) + 1)
            por_id = {c.id: c for c in juntas}
            self.assertIn("999999", por_id)
            self.assertEqual(por_id[conhecido.id].titulo, conhecido.titulo)


class TesteTela(Base):
    def _painel(self):
        from qgis.PyQt.QtWidgets import QMainWindow
        sys.path.insert(0, str(RAIZ / "testes"))
        from test_carga import IfaceFalso
        from acervo_cprm.painel import PainelAcervo
        self.janela = QMainWindow()
        self.iface = IfaceFalso(self.janela)
        return PainelAcervo(self.iface, self.janela)

    def test_geotiff_ja_baixado_perde_a_moldura(self):
        """Sem baixar de novo: o 1137 tem 2,1 GB."""
        from acervo_cprm import painel as mod
        sys.path.insert(0, str(RAIZ / "testes"))
        from test_alfa import gravar_rgb, mapa_com_moldura
        dados = mapa_com_moldura()
        dados[:, :10, :8] = 77                    # dado no canto
        for tipo, passa in ((config.TIPO_COM_MOLDURA_BRANCA, True),
                            ("SIG (Vetores)", False)):
            c = self.camada(nome=f"g{passa}.zip")
            c.tipo = tipo
            pasta = self.pasta_antiga(c, {"leiame.txt": b"x"})
            tif = gravar_rgb(pasta / "eU.tif", dados)

            class Falso:
                def __init__(self, *a, **k):
                    self.ja_em_disco = self.adicionar_depois = True
                    self.rebaixar = False

                def exec(self):
                    return 1

            original = mod.DialogoDownload, config.pasta_destino
            mod.DialogoDownload = Falso
            config.pasta_destino = lambda: self.destino
            try:
                painel = self._painel()
                painel._camada_selecionada = lambda c=c: c
                feitos = []
                painel._baixar = lambda cam, d, add: feitos.append(
                    baixador.TarefaBaixar(cam, d))
                painel._apos_baixar = lambda *a: None
                painel.pedir_download()
            finally:
                mod.DialogoDownload, config.pasta_destino = original
            self.assertEqual(len(feitos), int(passa))
            if passa:
                feitos[0]._baixar = lambda: self.fail("baixou de novo")
                self.assertTrue(feitos[0].run())
                from osgeo import gdal
                self.assertEqual(gdal.Open(str(tif)).RasterCount, 4)

    def test_aviso_de_rar_que_este_qgis_nao_le(self):
        from osgeo import gdal
        from acervo_cprm.dialogo_download import DialogoDownload
        with mock.patch.object(gdal, "GetFileSystemsPrefixes",
                               lambda: ["/vsizip/"]):
            c = self.camada(dados=_rar5())
            t = self.tarefa(c)
            self.assertTrue(t.run(), t.mensagem)
            d = DialogoDownload(c, self.destino, t.pasta_extraida)
            self.assertTrue(any("7-Zip" in r.text()
                                for r in d.findChildren(QLabel)))
            painel = self._painel()
            avisos = []
            painel._aviso = lambda texto, *a: avisos.append(texto)
            painel._escolher_camadas(str(t.pasta_extraida), c)
        self.assertIn("RAR", avisos[-1])

    def test_aviso_de_que_nada_abre(self):
        from acervo_cprm.dialogo_download import DialogoDownload
        c = self.camada(nome="carta.pdf", dados=b"%PDF" + b"x" * 200)
        t = self.tarefa(c)
        self.assertTrue(t.run())
        d = DialogoDownload(c, self.destino, t.pasta_extraida)
        self.assertTrue(d.ja_em_disco)
        self.assertTrue(any("nada nele abre" in r.text()
                            for r in d.findChildren(QLabel)))

    def test_interrompido_oferece_baixar(self):
        from acervo_cprm.dialogo_download import DialogoDownload
        c = self.camada()
        t = self.tarefa(c)
        pacote.criar_pasta(t.pasta)
        t.parcial.write_bytes(b"x")
        self.assertFalse(
            DialogoDownload(c, self.destino, t.pasta_extraida).ja_em_disco)

    def test_mensagem_final_diz_so_o_que_aconteceu(self):
        from qgis.core import QgsProject
        self.addCleanup(QgsProject.instance().clear)
        (self.tmp / "p").mkdir()
        (self.tmp / "p" / "a.geojson").write_text(
            '{"type":"FeatureCollection","features":[{"type":"Feature",'
            '"properties":{"n":1},"geometry":{"type":"Point",'
            '"coordinates":[-43,-19]}}]}', encoding="utf-8")
        painel = self._painel()
        painel._converter_e_adicionar(
            pacote.inspecionar(self.tmp / "p"), "t", em_pontos=True,
            crs_authid="EPSG:4674", juntar=True)
        texto = self.iface.messageBar().mensagens[-1][1]
        self.assertIn("1 camadas adicionadas", texto)
        self.assertNotIn("juntadas", texto)
        self.assertNotIn("espacializadas", texto)

        # e continua dizendo quando houve conversao de verdade
        import csv
        (self.tmp / "q").mkdir()
        with open(self.tmp / "q" / "t.csv", "w", newline="") as f:
            csv.writer(f).writerows([["AMOSTRA", "LATITUDE", "LONGITUDE"],
                                     ["A1", "-19.5", "-43.5"]])
        painel._iniciar_tarefa = lambda t: t.finished(t.run())
        painel._converter_e_adicionar(
            pacote.inspecionar(self.tmp / "q"), "t", em_pontos=True,
            crs_authid="EPSG:4674", juntar=True)
        texto = self.iface.messageBar().mensagens[-1][1]
        self.assertIn("espacializadas em EPSG:4674", texto)
        self.assertNotIn("juntadas", texto)


if __name__ == "__main__":
    unittest.main(verbosity=2)
