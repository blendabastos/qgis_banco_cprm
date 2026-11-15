# -*- coding: utf-8 -*-
"""
tarefa_tabelas.py — Converte as planilhas de geoquimica em segundo plano.

Ha duas conversoes de tabela, e as duas gravam um GeoPackage ao lado da
planilha: a juncao com o shape das amostras (geoquimica.py) e a
espacializacao pelas colunas de coordenada (pacote.criar_pontos).

Rodavam na thread da interface, dentro de `adicionar_ao_projeto`. Na maioria
dos pacotes isso leva menos de um segundo, mas nao em todos: a planilha de
solo do Vale do Ribeira tem 3.514 amostras em dezenas de colunas, e um pacote
com cinco abas grandes deixava o QGIS parado entre o clique em "Adicionar" e
as camadas aparecerem — sem barra, sem botao de cancelar, com cara de travado.
Foi o mesmo relato que originou a barra do download e a da conversao de XYZ.

Como QgsTask, usa a MESMA barra do painel (`andamento` + `progressChanged`):
diz qual planilha esta sendo convertida e quantas linhas ja foram.

Aqui so se GRAVA arquivo. Abrir a camada e po-la no projeto continua na thread
principal, em `pacote.adicionar_ao_projeto`, que recebe os caminhos prontos.
"""

from qgis.core import QgsTask, QgsMessageLog, Qgis
from qgis.PyQt.QtCore import pyqtSignal

from . import geoquimica, pacote

ETIQUETA = "Acervo CPRM"

#: O que fazer com uma tabela.
JUNTAR = "juntar"
PONTOS = "pontos"


def registrar(msg, nivel=Qgis.MessageLevel.Info):
    QgsMessageLog.logMessage(msg, ETIQUETA, nivel)


def trabalhos_de(itens, em_pontos: bool, juntar: bool) -> list:
    """
    [(item, operacao)] para as tabelas que precisam de conversao.

    A juncao vem antes da espacializacao, na mesma ordem de
    `adicionar_ao_projeto` — as duas listas precisam decidir igual, ou a
    tarefa converteria de um jeito e o projeto esperaria o outro.
    """
    trabalhos = []
    for item in itens:
        if item.especie != "tabela":
            continue
        if juntar and item.juncao:
            trabalhos.append((item, JUNTAR))
        elif em_pontos and item.coordenadas:
            trabalhos.append((item, PONTOS))
    return trabalhos


class TarefaPrepararTabelas(QgsTask):
    """
    Converte uma lista de (item, operacao).

    Sinais, emitidos na thread principal pelo `finished` do QgsTask:
        concluido(dict)  — {id(item): caminho do GeoPackage gravado}
        falhou(str)      — "cancelado" ou a mensagem de erro
    """

    concluido = pyqtSignal(object)
    falhou = pyqtSignal(str)

    #: (texto para a barra, linhas ja lidas) — mesmo sinal das outras tarefas,
    #: para a barra do painel servir as tres.
    andamento = pyqtSignal(str, int)

    def __init__(self, trabalhos, crs_authid=pacote.CRS_PADRAO):
        super().__init__("Convertendo tabelas de geoquímica",
                         QgsTask.Flag.CanCancel)
        self.trabalhos = list(trabalhos)
        self.crs_authid = crs_authid
        self.prontos = {}
        #: Tabelas que nao converteram, com o motivo. Nao derrubam as outras:
        #: `adicionar_ao_projeto` as poe no projeto como tabela, sem geometria.
        self.avisos = []
        self.erro = ""

    def run(self):
        """Roda FORA da thread principal: nada de Qt de interface aqui."""
        try:
            pesos = [max(1, self._linhas(item, op))
                     for item, op in self.trabalhos]
            total = sum(pesos) or 1
            feito = 0
            for n, (item, operacao) in enumerate(self.trabalhos):
                if self.isCanceled():
                    return True
                self._um(item, operacao, n, feito, pesos[n], total)
                if self.isCanceled():
                    return True
                feito += pesos[n]
                self.setProgress(100.0 * feito / total)
            return True
        except Exception as e:                      # noqa: BLE001
            self.erro = "%s: %s" % (type(e).__name__, e)
            registrar(self.erro, Qgis.MessageLevel.Critical)
            return False

    @staticmethod
    def _linhas(item, operacao) -> int:
        if operacao == JUNTAR and item.juncao:
            return item.juncao.linhas
        return item.feicoes or 0

    def _um(self, item, operacao, n, feito, peso, total):
        prefixo = ("%d de %d · " % (n + 1, len(self.trabalhos))
                   if len(self.trabalhos) > 1 else "")
        verbo = "juntando ao shape" if operacao == JUNTAR else "em pontos"

        def progresso(linhas, de):
            fracao = min(1.0, linhas / de) if de else 0.0
            self.setProgress(100.0 * (feito + fracao * peso) / total)
            self.andamento.emit(
                "%s%s — %s · %s linhas"
                % (prefixo, item.nome, verbo,
                   "{:,}".format(linhas).replace(",", ".")), linhas)

        # Primeiro sinal antes de ler a planilha: abrir um .xlsx grande leva
        # alguns segundos, e ate la a barra ficaria parada sem dizer em que.
        self.andamento.emit("%s%s — %s…" % (prefixo, item.nome, verbo), 0)
        try:
            if operacao == JUNTAR:
                caminho, gravadas, fora = geoquimica.juntar(
                    item.juncao, nome_camada=item.nome,
                    progresso=progresso, cancelado=self.isCanceled)
                registrar("%s: %d pontos, %d linhas de fora"
                          % (item.nome, gravadas, fora))
            else:
                caminho, gravadas, puladas = pacote.criar_pontos(
                    item, self.crs_authid,
                    progresso=progresso, cancelado=self.isCanceled)
                registrar("%s: %d pontos, %d linhas sem coordenada"
                          % (item.nome, gravadas, puladas))
            self.prontos[id(item)] = caminho
        except geoquimica.Cancelado:
            return
        except Exception as e:                      # noqa: BLE001
            # Uma planilha ruim nao pode impedir as outras quatro de virar
            # camada. Esta entra como tabela, e o motivo vai para o log.
            self.avisos.append("%s: %s" % (item.nome, e))
            registrar("%s não converteu: %s" % (item.nome, e),
                      Qgis.MessageLevel.Warning)

    def finished(self, ok):
        """Roda na thread principal — aqui pode emitir sinal para a interface."""
        if self.isCanceled():
            self.falhou.emit("cancelado")
        elif ok:
            self.concluido.emit(self.prontos)
        else:
            self.falhou.emit(self.erro or "erro desconhecido na conversão")
