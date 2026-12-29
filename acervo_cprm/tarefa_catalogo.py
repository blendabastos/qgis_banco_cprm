# -*- coding: utf-8 -*-
"""
tarefa_catalogo.py — "Atualizar catalogo", em segundo plano.

Dois passos: o catalogo do repositorio, que e a base, e depois as novidades que
o SGB publicou desde que ele foi gerado (geosgb.py). Sao algumas consultas por
novidade, entao roda como QgsTask, com a mesma barra do download.
"""

import os

from qgis.core import Qgis, QgsBlockingNetworkRequest, QgsTask
from qgis.PyQt.QtCore import QUrl, pyqtSignal
from qgis.PyQt.QtNetwork import QNetworkRequest

from . import catalogo as cat
from . import geosgb
from .baixador import registrar
from .config import TIPOS_INCLUIDOS


def _pedido(url: str) -> QNetworkRequest:
    pedido = QNetworkRequest(QUrl(url))
    pedido.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                        QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
    pedido.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader,
                     "QGIS Acervo CPRM")
    return pedido


def _conferir(rede, erro):
    if erro != QgsBlockingNetworkRequest.ErrorCode.NoError:
        raise OSError(rede.errorMessage() or "falha de rede")
    return rede.reply()


def buscar(url: str, dados: bytes = None) -> bytes:
    """GET, ou POST de formulario quando ha `dados`. Respeita o proxy do QGIS."""
    rede = QgsBlockingNetworkRequest()
    pedido = _pedido(url)
    if dados is None:
        erro = rede.get(pedido, True)        # True: sem cache
    else:
        pedido.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader,
                         "application/x-www-form-urlencoded")
        erro = rede.post(pedido, dados)
    return bytes(_conferir(rede, erro).content())


def medir(url: str) -> int:
    """Tamanho do arquivo, sem baixa-lo."""
    rede = QgsBlockingNetworkRequest()
    resposta = _conferir(rede, rede.head(_pedido(url)))
    return int(bytes(resposta.rawHeader(b"Content-Length")) or 0)


class TarefaAtualizarCatalogo(QgsTask):
    """
    Monta o catalogo atualizado e grava em `destino`.

    So grava no fim: cancelar, ou cair a rede no meio, deixa o catalogo que ja
    estava em uso.
    """

    concluido = pyqtSignal()
    falhou = pyqtSignal(str)
    andamento = pyqtSignal(str, int)

    def __init__(self, url: str, destino, buscar=buscar, medir=medir):
        super().__init__("Atualizando o catálogo", QgsTask.Flag.CanCancel)
        self.url = url
        self.destino = destino
        self._buscar = buscar
        self._medir = medir
        self.novidades = 0        # camadas que o repositorio ainda nao tem
        self.sem_link = []        # titulos que o site lista e nao resolveram
        self.erro_do_site = ""    # o site nao respondeu; ficou so a base
        self.mensagem = ""

    def run(self) -> bool:
        try:
            self.andamento.emit("baixando o catálogo do repositório", 0)
            completo = self._buscar(self.url)
            enxuto = cat.filtrar_sig_do_catalogo_completo(completo)
            self.setProgress(10)
            linhas = []
            try:
                linhas = self._novidades(cat.ids_do_csv(completo))
            except Exception as e:                       # noqa: BLE001
                # O site fora do ar nao invalida a base que ja veio.
                self.erro_do_site = str(e)
                registrar(f"Novidades do GEOSGB: {e}",
                          Qgis.MessageLevel.Warning)
            if self.isCanceled():
                return False
            self.novidades = len(linhas)
            self._gravar(cat.acrescentar(enxuto, linhas))
            self.setProgress(100)
            return True
        except Exception as e:                           # noqa: BLE001
            self.mensagem = str(e)
            registrar(f"Atualizar catálogo: {e}", Qgis.MessageLevel.Critical)
            return False

    def _gravar(self, dados: bytes):
        """
        Grava ao lado e so entao troca: CSV cortado ao meio ainda abre, e o
        painel mostraria metade do acervo sem avisar.
        """
        novo = self.destino.with_name(self.destino.name + ".novo")
        novo.write_bytes(dados)
        os.replace(novo, self.destino)

    def _novidades(self, conhecidos: set) -> list:
        self.andamento.emit("lendo a árvore do GEOSGB", 0)
        itens = geosgb.ler_arvore(
            self._buscar(geosgb.PAGINA).decode("utf-8", "replace"))
        novos = [i for i in itens if i.id not in conhecidos]
        anteriores = self._resolvidas_antes()
        linhas = []
        for n, item in enumerate(novos, 1):
            if self.isCanceled():
                return []
            self.andamento.emit(f"novidade {n} de {len(novos)}: "
                                f"{item.titulo[:50]}", n)
            if item.id in anteriores:
                linhas.extend(anteriores[item.id])
            else:
                try:
                    linhas.extend(geosgb.resolver(
                        item, TIPOS_INCLUIDOS, self._buscar, self._medir))
                except Exception as e:                   # noqa: BLE001
                    self.sem_link.append(item.titulo)
                    registrar(f"[{item.id}] {item.titulo}: {e}",
                              Qgis.MessageLevel.Warning)
            self.setProgress(15 + 80 * n / len(novos))
        return linhas

    def _resolvidas_antes(self) -> dict:
        """{id: linhas} da copia em disco, para nao perguntar tudo de novo."""
        try:
            return cat.linhas_por_id(self.destino.read_bytes())
        except (OSError, ValueError):
            return {}

    def finished(self, ok: bool):
        if ok:
            self.concluido.emit()
        elif self.isCanceled():
            self.falhou.emit("cancelado")
        else:
            self.falhou.emit(self.mensagem or "falhou")
