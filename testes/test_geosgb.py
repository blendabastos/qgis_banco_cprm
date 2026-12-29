# -*- coding: utf-8 -*-
"""
test_geosgb.py — As novidades do site e o "Atualizar catalogo".

    "C:\\Program Files\\QGIS 4.2.2\\bin\\python-qgis.bat" testes\\test_geosgb.py

Sem rede: o HTML e as respostas sao recortes reais do site, de 29/12/2026.
"""

import csv
import gzip
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from acervo_cprm import catalogo as cat                         # noqa: E402
from acervo_cprm import geosgb                                  # noqa: E402
from acervo_cprm.config import TIPOS_INCLUIDOS                  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent

#: Os <li> de arquivo nao sao fechados, como no site.
ARVORE = """
<a href='#' data-arquivo='8223'>1137-XYZ</a>
<div id="arquivos"><div><ul><li>Downloads<ul>
<li>Levantamentos Geofísicos e Produtos Associados<ul>
<li>Projetos Aerogeofísicos (XYZ e Geotif)<ul>
<li>1135-Projeto Aerogeofísico Sudeste do Tocantins<ul>
<li data-jstree='{}' ><a href="#" data-arquivo="8135">1135-XYZ</a></ul>
</li>
<li>1137-Projeto Aerogeofísico Leste de Goiás - Fase II<ul>
<li data-jstree='{}' ><a href="#" data-arquivo="8222">1137-Geotif e KMZ</a><li
 data-jstree='{}' ><a href="#" data-arquivo="8223">1137-XYZ</a><li><a href="#"
 data-arquivo="8226">Mapas Aerogeofísico do Projeto &amp; Fase II</a><li><a
 href="#" data-arquivo="8224">Relatório Técnico do Projeto - Fase II</a></ul>
</li></ul></li></ul></li></ul></li></ul></div></div>
<a data-arquivo="99">fora da árvore</a>
"""
PASTA_1137 = ("Levantamentos Geofísicos e Produtos Associados",
              "Projetos Aerogeofísicos (XYZ e Geotif)",
              "1137-Projeto Aerogeofísico Leste de Goiás - Fase II")
DIR_1137 = "Downloads/Levantamentos_Geofisicos/1137-Leste_de_Goias/"
UUID = "13f7c9c0-7c03-48ec-ac73-da0c9e33995e"


class RedeFalsa:
    """Responde como o site; guarda o que foi perguntado."""

    def __init__(self, completo=b""):
        self.completo = completo
        self.pedidos = []
        self.site_no_ar = True
        self.arquivos = {
            "8222": (DIR_1137 + "1137_Geotif_e_KMZ.zip", None),
            "8223": (DIR_1137 + "1137_XYZ.zip", None),
            "8226": (DIR_1137 + "Fase_II_MAPA.zip",
                     "https://rigeo.sgb.gov.br//handle/doc/26299"),
            "8214": ("Downloads/x/Caninde_MAPA.zip",
                     f"https://rigeo.sgb.gov.br/bitstreams/{UUID}/download"),
        }

    def buscar(self, url, dados=None):
        self.pedidos.append(url if dados is None else dados.decode())
        if url == "repositorio":
            return self.completo
        if url == geosgb.PAGINA:
            if not self.site_no_ar:
                raise OSError("fora do ar")
            return ARVORE.encode("utf-8")
        if url == geosgb.CONSULTA:
            u, original = self.arquivos[dados.decode().rsplit("=", 1)[1]]
            return json.dumps({"URL": u,
                               "LINK_ORIGINAL_ARQUIVO": original}).encode()
        if "pid/find" in url:
            return b'{"uuid": "item"}'
        if "/bundles?" in url:
            return json.dumps({"_embedded": {"bundles": [
                {"name": "LICENSE", "uuid": "l"},
                {"name": "ORIGINAL", "uuid": "o"}]}}).encode()
        if "bundles/o/" in url:
            return json.dumps({"_embedded": {"bitstreams": [
                {"name": "1137_mag.pdf", "sizeBytes": 15, "uuid": "u1"},
                {"name": "1137_gt.pdf", "sizeBytes": 16, "uuid": "u2"}]}}
            ).encode()
        if url.endswith("core/bitstreams/" + UUID):
            return b'{"name": "carta_caninde.pdf", "sizeBytes": 12178907}'
        raise OSError("url inesperada: " + url)

    def medir(self, url):
        return 475546019


class ComArvoreCurta(unittest.TestCase):
    def setUp(self):
        minimo = geosgb.MINIMO_DE_ITENS
        geosgb.MINIMO_DE_ITENS = 1
        self.addCleanup(setattr, geosgb, "MINIMO_DE_ITENS", minimo)


class TesteArvore(ComArvoreCurta):

    def test_le_id_titulo_e_pastas(self):
        itens = {i.id: i for i in geosgb.ler_arvore(ARVORE)}
        self.assertEqual(set(itens), {"8135", "8222", "8223", "8226", "8224"})
        self.assertEqual(itens["8223"].titulo, "1137-XYZ")
        self.assertEqual(itens["8223"].pastas, PASTA_1137)
        self.assertEqual(itens["8226"].titulo,
                         "Mapas Aerogeofísico do Projeto & Fase II")

    def test_pagina_que_nao_e_a_arvore_e_recusada(self):
        """Site em manutencao nao pode virar "tudo em dia"."""
        with self.assertRaises(ValueError):
            geosgb.ler_arvore("<html>em manutenção</html>")


class TesteTipo(unittest.TestCase):

    def test_acerta_o_tipo_no_catalogo_inteiro(self):
        """Contra o tipo que o SGB declara, nas 5.258 linhas."""
        with gzip.open(RAIZ / "catalogo.csv.gz") as f:
            linhas = list(csv.DictReader(io.StringIO(
                f.read().decode("utf-8-sig"))))
        erros = [(r["tipo"], geosgb.tipo_de(r["titulo"], r["url_servidor"]),
                  r["titulo"]) for r in linhas if r["tipo_origem"] == "sgb"
                 and geosgb.tipo_de(r["titulo"], r["url_servidor"])
                 != r["tipo"]]
        self.assertLess(len(erros) / len(linhas), 0.02, erros[:20])

    def test_base_com_vetores_nao_e_geotiff(self):
        self.assertEqual(geosgb.tipo_de(
            "Base (Vetores, Kmz e Geotif) - Folha SF.21-V-B-III"),
            "SIG (Vetores)")


class TesteResolver(unittest.TestCase):

    def _resolver(self, id_, titulo):
        self.rede = RedeFalsa()
        return geosgb.resolver(geosgb.ItemDoSite(id_, titulo, PASTA_1137),
                               TIPOS_INCLUIDOS, self.rede.buscar,
                               self.rede.medir)

    def test_arquivo_do_servidor_do_sgb(self):
        linha, = self._resolver("8223", "1137-XYZ")
        self.assertEqual(linha["link_download"],
                         geosgb.SERVIDOR + DIR_1137 + "1137_XYZ.zip")
        self.assertEqual(linha["tipo"], "Geofísica-XYZ")
        self.assertEqual(linha["tamanho_bytes"], "475546019")

    def test_arquivo_do_rigeo_ganha_a_extensao_de_verdade(self):
        linha, = self._resolver("8214", "Carta Geológica - Canidé")
        self.assertEqual(linha["nome_arquivo"], "Caninde_MAPA.pdf")
        self.assertEqual(linha["formato"], ".pdf")
        self.assertIn(UUID, linha["link_download"])

    def test_item_com_varios_arquivos_vira_varias_linhas(self):
        linhas = self._resolver("8226", "Mapas Aerogeofísico do Projeto")
        self.assertEqual([r["nome_arquivo"] for r in linhas],
                         ["1137_mag.pdf", "1137_gt.pdf"])
        self.assertIn("1137_gt.pdf", linhas[1]["titulo"])

    def test_relatorio_nem_e_consultado(self):
        self.assertEqual(self._resolver("8224", "Relatório Técnico"), [])
        self.assertEqual(self.rede.pedidos, [])


class TesteTarefa(ComArvoreCurta):

    def setUp(self):
        super().setUp()
        self.tmp = Path(tempfile.mkdtemp(prefix="cat_"))
        import shutil
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.destino = self.tmp / "catalogo_sig.csv"
        self.completo = self._catalogo_sem_os_novos()
        self.antes = len(cat.ler_csv(
            cat.filtrar_sig_do_catalogo_completo(self.completo)))

    @staticmethod
    def _catalogo_sem_os_novos():
        """O catalogo real, como era antes de o 1137 ser publicado nele."""
        with gzip.open(RAIZ / "catalogo.csv.gz") as f:
            leitor = csv.DictReader(io.StringIO(f.read().decode("utf-8-sig")))
        novos = {"8222", "8223", "8224", "8226"}
        saida = io.StringIO()
        escritor = csv.DictWriter(saida, fieldnames=leitor.fieldnames)
        escritor.writeheader()
        escritor.writerows(r for r in leitor if r["id"] not in novos)
        return saida.getvalue().encode("utf-8")

    def _tarefa(self, rede):
        from acervo_cprm.tarefa_catalogo import TarefaAtualizarCatalogo
        return TarefaAtualizarCatalogo("repositorio", self.destino,
                                       rede.buscar, rede.medir)

    def test_o_projeto_novo_entra_na_ordem_dos_projetos(self):
        """O caso relatado: 1137 no site e fora do plugin."""
        rede = RedeFalsa(self.completo)
        t = self._tarefa(rede)
        self.assertTrue(t.run(), t.mensagem)
        self.assertEqual((t.novidades, t.sem_link), (4, []))
        camadas = cat.carregar(self.destino)
        self.assertEqual(len(camadas), self.antes + 4)
        pastas = []
        for c in camadas:
            if c.pastas[1:2] == PASTA_1137[1:2] and c.pastas[2] not in pastas:
                pastas.append(c.pastas[2])
        i = pastas.index(PASTA_1137[2])
        self.assertTrue(pastas[i - 1].startswith("1136-"), pastas[i - 1])

    def test_a_segunda_vez_nao_pergunta_de_novo(self):
        self._tarefa(RedeFalsa(self.completo)).run()
        rede = RedeFalsa(self.completo)
        t = self._tarefa(rede)
        self.assertTrue(t.run(), t.mensagem)
        self.assertEqual(rede.pedidos, ["repositorio", geosgb.PAGINA])
        self.assertEqual(len(cat.carregar(self.destino)), self.antes + 4)

    def test_site_fora_do_ar_fica_com_o_repositorio_e_diz(self):
        rede = RedeFalsa(self.completo)
        rede.site_no_ar = False
        t = self._tarefa(rede)
        self.assertTrue(t.run())
        self.assertIn("fora do ar", t.erro_do_site)
        self.assertEqual(len(cat.carregar(self.destino)), self.antes)

    def test_um_item_ruim_nao_derruba_os_outros(self):
        rede = RedeFalsa(self.completo)
        rede.arquivos["8222"] = ("", None)
        t = self._tarefa(rede)
        self.assertTrue(t.run())
        self.assertEqual((t.novidades, t.sem_link), (3, ["1137-Geotif e KMZ"]))

    def test_cancelar_nao_mexe_no_catalogo_em_uso(self):
        self.destino.write_bytes(b"o que estava")
        t = self._tarefa(RedeFalsa(self.completo))
        t.isCanceled = lambda: True
        self.assertFalse(t.run())
        self.assertEqual(self.destino.read_bytes(), b"o que estava")

    def test_gravacao_interrompida_nao_estraga_o_catalogo_em_uso(self):
        """CSV cortado ao meio ainda abre: faltaria camada sem aviso nenhum."""
        self.assertTrue(self._tarefa(RedeFalsa(self.completo)).run())
        antes = self.destino.read_bytes()

        def pela_metade(caminho, dados):
            with open(caminho, "wb") as f:
                f.write(dados[:len(dados) // 2])
            raise OSError("disco cheio")

        t = self._tarefa(RedeFalsa(self.completo))
        with mock.patch.object(Path, "write_bytes", pela_metade):
            self.assertFalse(t.run())
        self.assertIn("disco cheio", t.mensagem)
        self.assertEqual(self.destino.read_bytes(), antes)

    def test_o_botao_do_painel(self):
        from qgis.PyQt.QtWidgets import QMainWindow
        from acervo_cprm import config
        from acervo_cprm.painel import PainelAcervo
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_carga import IfaceFalso
        original = config.pasta_catalogo_atualizado
        config.pasta_catalogo_atualizado = lambda: self.destino
        self.addCleanup(setattr, config, "pasta_catalogo_atualizado", original)
        janela = QMainWindow()
        iface = IfaceFalso(janela)
        painel = PainelAcervo(iface, janela)
        painel._iniciar_tarefa = lambda t: None
        rede = RedeFalsa(self.completo)
        painel.b_atualizar.click()
        t = painel.tarefas[-1]
        t.url, t._buscar, t._medir = "repositorio", rede.buscar, rede.medir
        self.assertFalse(painel.b_atualizar.isEnabled())
        self.assertEqual(len(iface.messageBar().widgets), 1)
        t.finished(t.run())
        self.assertTrue(painel.b_atualizar.isEnabled())
        self.assertEqual(iface.messageBar().widgets, [])
        self.assertEqual(len(painel.camadas), self.antes + 4)
        self.assertIn("4 delas novidades", iface.messageBar().mensagens[-1][1])
        painel.busca.setText("1137")
        painel.aplicar_filtro()
        self.assertGreater(painel.arvore.topLevelItemCount(), 0)


if __name__ == "__main__":
    from qgis.core import QgsApplication
    app = QgsApplication([], True)
    app.initQgis()
    try:
        unittest.main(exit=False, verbosity=2)
    finally:
        app.exitQgis()
