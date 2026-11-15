# -*- coding: utf-8 -*-
"""
dialogo_camadas.py — Escolha de quais camadas do pacote entram no projeto.

Um pacote traz de 1 a 16 shapefiles. Adicionar todos poluiria o painel de
camadas; nao adicionar nenhum deixaria o trabalho com o usuario. Entao ele ve
o que veio, com geometria e contagem de feicoes, e marca o que interessa.
"""

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QTreeWidget, QTreeWidgetItem,
    QPushButton, QDialogButtonBox, QHeaderView, QWidget,
)


class DialogoCamadas(QDialog):
    """Devolve, em `selecionadas`, os CamadaEncontrada marcados."""

    #: Teto da largura INICIAL da coluna do nome. O usuario arrasta alem dele.
    LARGURA_MAXIMA_DO_NOME = 380

    def __init__(self, itens, nome_pacote: str, pasta=None, parent=None):
        super().__init__(parent)
        self.itens = itens
        self.pasta = pasta
        self.selecionadas = []
        self.setWindowTitle("Adicionar camadas ao projeto")
        self.resize(860, 480)
        self.setSizeGripEnabled(True)
        self._montar(nome_pacote)

    @staticmethod
    def _formato(item) -> str:
        """
        A extensao do arquivo de origem: ".shp", ".xlsx", ".pdf".

        A coluna "Tipo" diz o que o QGIS fez do arquivo (Point, Tabela,
        Raster); esta diz o que ele E em disco. As duas respondem perguntas
        diferentes — tres abas de uma planilha sao tres tabelas e um .xlsx so.
        """
        nome = item.caminho.name.lower()
        if nome.endswith(".copc.laz"):
            return ".copc.laz"
        return item.caminho.suffix.lower() or "—"

    def abrir_pasta(self):
        """Leva o usuario ao que foi extraido — inclusive o que o QGIS nao abre."""
        from qgis.PyQt.QtCore import QUrl
        from qgis.PyQt.QtGui import QDesktopServices
        if self.pasta:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.pasta)))

    def _montar(self, nome_pacote: str):
        leiaute = QVBoxLayout(self)

        conta = lambda esp: sum(1 for i in self.itens        # noqa: E731
                                if i.especie == esp and i.valida)
        partes = []
        for esp, singular, plural in (("vetor", "vetorial", "vetoriais"),
                                      ("raster", "raster", "rasters"),
                                      ("nuvem", "nuvem de pontos",
                                       "nuvens de pontos"),
                                      ("tabela", "tabela", "tabelas")):
            n = conta(esp)
            if n:
                partes.append(f"{n} {singular if n == 1 else plural}")
        so_download = conta("arquivo")
        if so_download:
            partes.append(f"{so_download} só para download")
        problemas = sum(1 for i in self.itens if not i.valida and i.eh_camada)
        if problemas:
            partes.append(f"{problemas} com problema")

        cabecalho = QLabel(
            f"<b>{nome_pacote}</b><br>"
            f"{len(self.itens)} arquivos no pacote — " + ", ".join(partes))
        cabecalho.setWordWrap(True)
        leiaute.addWidget(cabecalho)

        self.arvore = QTreeWidget()
        self.arvore.setColumnCount(6)
        self.arvore.setHeaderLabels(
            ["Camada", "Formato", "Tipo", "Feições / Pixels", "CRS",
             "Subpasta"])
        self.arvore.setRootIsDecorated(False)
        self.arvore.setAlternatingRowColors(True)
        self.arvore.setSortingEnabled(True)

        for item in self.itens:
            linha = QTreeWidgetItem([
                item.nome,
                self._formato(item),
                item.descricao,
                item.tamanho_descrito,
                item.crs or "—",
                item.subpasta or "—",
            ])
            linha.setData(0, Qt.ItemDataRole.UserRole, item)
            # O nome inteiro e o arquivo de origem, para quem nao quiser
            # alargar a coluna: planilha com varias abas tem nome comprido.
            linha.setToolTip(0, f"{item.nome}\n{item.caminho.name}")
            linha.setFlags(linha.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            if not item.eh_camada:
                # Formato que o QGIS nao abre (XYZ do Geosoft, por exemplo).
                # Aparece para o usuario saber que veio, mas nao e selecionavel.
                linha.setCheckState(0, Qt.CheckState.Unchecked)
                linha.setDisabled(True)
                linha.setToolTip(
                    0, "O QGIS não abre este formato.\n"
                       "O arquivo está extraído na pasta do pacote.")
            elif item.valida:
                # Vetor sem nenhuma feicao raramente e o que se quer ver; vem
                # desmarcado. Raster nao tem contagem, entao entra marcado.
                vazio = item.especie == "vetor" and not item.feicoes
                linha.setCheckState(
                    0, Qt.CheckState.Unchecked if vazio else Qt.CheckState.Checked)
            else:
                linha.setCheckState(0, Qt.CheckState.Unchecked)
                linha.setDisabled(True)
                linha.setToolTip(0, item.erro)
            self.arvore.addTopLevelItem(linha)

        # Todas as colunas em modo Interactive: e o unico em que o usuario
        # arrasta a divisa. Com Stretch e ResizeToContents o Qt trava a
        # largura, e um nome comprido ficava cortado sem ter como ler.
        #
        # A largura inicial ainda sai do conteudo; a do nome tem teto, para
        # uma aba de nome longo nao empurrar as outras colunas para fora.
        cab = self.arvore.header()
        cab.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        cab.setStretchLastSection(True)
        for c in range(self.arvore.columnCount()):
            self.arvore.resizeColumnToContents(c)
            # folga: sem ela o texto de uma coluna encosta no da seguinte
            self.arvore.setColumnWidth(c, self.arvore.columnWidth(c) + 14)
        self.arvore.setColumnWidth(
            0, max(180, min(self.arvore.columnWidth(0),
                            self.LARGURA_MAXIMA_DO_NOME)))
        leiaute.addWidget(self.arvore)

        # Tabela com LATITUDE/LONGITUDE pode virar camada de pontos. Vale para
        # os 129 pacotes de geoquimica que vem como planilha solta, sem o
        # shapefile que o SGB costuma anexar.
        self.espacializar = None
        self.seletor_crs = None
        com_coord = [i for i in self.itens
                     if i.especie == "tabela" and i.coordenadas and i.valida]
        if com_coord:
            leiaute.addWidget(self._bloco_espacializar(com_coord))

        # Planilha de analises SEM coordenada, em pacote que traz o shape das
        # amostras: a coordenada esta no shape e a concentracao na planilha.
        # Sao 205 dos 337 pacotes de geoquimica — ver geoquimica.py.
        self.juntar = None
        com_juncao = [i for i in self.itens
                      if i.especie == "tabela" and i.juncao and i.valida]
        if com_juncao:
            leiaute.addWidget(self._bloco_juntar(com_juncao))

        atalhos = QHBoxLayout()
        for rotulo, estado in (("Marcar todas", Qt.CheckState.Checked),
                               ("Desmarcar todas", Qt.CheckState.Unchecked)):
            b = QPushButton(rotulo)
            b.clicked.connect(lambda _, e=estado: self._marcar_todas(e))
            atalhos.addWidget(b)
        atalhos.addStretch()
        if self.pasta:
            b_pasta = QPushButton("Abrir pasta do pacote")
            b_pasta.setToolTip("Onde tudo foi extraído, inclusive o que o "
                               "QGIS não abre")
            b_pasta.clicked.connect(self.abrir_pasta)
            atalhos.addWidget(b_pasta)
        leiaute.addLayout(atalhos)

        botoes = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        botoes.button(QDialogButtonBox.StandardButton.Ok).setText("Adicionar")
        botoes.accepted.connect(self._confirmar)
        botoes.rejected.connect(self.reject)
        leiaute.addWidget(botoes)

    def _bloco_espacializar(self, com_coord) -> QWidget:
        """Opção de transformar as tabelas com coordenada em pontos."""
        from qgis.PyQt.QtWidgets import QCheckBox
        from .pacote import CRS_PADRAO

        caixa = QWidget()
        linha = QHBoxLayout(caixa)
        linha.setContentsMargins(0, 0, 0, 0)

        quantas = len(com_coord)
        colunas = com_coord[0].coordenadas
        self.espacializar = QCheckBox(
            f"Converter {quantas} tabela{'s' if quantas > 1 else ''} em pontos "
            f"({colunas[0]}/{colunas[1]})")
        self.espacializar.setChecked(True)
        self.espacializar.setToolTip(
            "Grava um GeoPackage ao lado da planilha, com um ponto por linha.\n"
            "Linhas sem coordenada válida são puladas.")
        linha.addWidget(self.espacializar)

        try:
            from qgis.gui import QgsProjectionSelectionWidget
            from qgis.core import QgsCoordinateReferenceSystem
            self.seletor_crs = QgsProjectionSelectionWidget()
            self.seletor_crs.setCrs(QgsCoordinateReferenceSystem(CRS_PADRAO))
            self.seletor_crs.setToolTip(
                "A planilha não declara o datum. O padrão segue o que o próprio\n"
                "SGB usa no shapefile das mesmas análises: SIRGAS 2000.")
            linha.addWidget(self.seletor_crs, 1)
            self.espacializar.toggled.connect(self.seletor_crs.setEnabled)
        except ImportError:
            linha.addStretch()
        return caixa

    def _bloco_juntar(self, com_juncao) -> QWidget:
        """
        Opcao de juntar as planilhas de analise ao shape das amostras.

        O texto diz a chave e quantas linhas casaram, e o tooltip detalha aba
        por aba. A juncao e uma leitura nossa do pacote — qual coluna e a
        chave, qual shape e o das amostras —, e quem conhece o dado precisa
        ver essa leitura antes de aceitar a camada.
        """
        from qgis.PyQt.QtWidgets import QCheckBox

        quantas = len(com_juncao)
        linhas = sum(i.juncao.linhas for i in com_juncao)
        casadas = sum(i.juncao.casadas for i in com_juncao)
        chaves = []
        for i in com_juncao:
            if i.juncao.chave_usada and i.juncao.chave_usada not in chaves:
                chaves.append(i.juncao.chave_usada)
        milhar = lambda n: f"{n:,}".replace(",", ".")       # noqa: E731
        self.juntar = QCheckBox(
            f"Juntar {quantas} tabela{'s' if quantas > 1 else ''} de análise "
            f"ao shape das amostras, por {' / '.join(chaves)} — "
            f"{milhar(casadas)} de {milhar(linhas)} linhas casam")
        self.juntar.setChecked(True)
        dica = ["Grava um GeoPackage ao lado da planilha: um ponto por linha "
                "da planilha, na coordenada da amostra,",
                "com os atributos do shape seguidos dos resultados. Amostra "
                "analisada por mais de um método",
                "vira mais de um ponto no mesmo lugar, com ABERTURA e LEITURA "
                "dizendo qual é qual.", ""]
        for i in com_juncao:
            dica.append(f"{i.nome}: {i.juncao.resumo}")
            dica.extend("    " + d for d in i.juncao.detalhes)
        self.juntar.setToolTip("\n".join(dica))
        return self.juntar

    @property
    def juntar_analises(self) -> bool:
        return bool(self.juntar and self.juntar.isChecked())

    @property
    def crs_escolhido(self) -> str:
        from .pacote import CRS_PADRAO
        if self.seletor_crs is None:
            return CRS_PADRAO
        crs = self.seletor_crs.crs()
        return crs.authid() if crs.isValid() else CRS_PADRAO

    @property
    def converter_em_pontos(self) -> bool:
        return bool(self.espacializar and self.espacializar.isChecked())

    def _marcar_todas(self, estado):
        for i in range(self.arvore.topLevelItemCount()):
            linha = self.arvore.topLevelItem(i)
            if not linha.isDisabled():
                linha.setCheckState(0, estado)

    def _confirmar(self):
        self.selecionadas = [
            self.arvore.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole)
            for i in range(self.arvore.topLevelItemCount())
            if self.arvore.topLevelItem(i).checkState(0) == Qt.CheckState.Checked
        ]
        self.accept()
