# Acervo SIG — CPRM/SGB

Plugin de QGIS para baixar as camadas do acervo do Serviço Geológico do Brasil
(SGB/CPRM) publicadas no portal
[GEOSGB](https://geosgb.sgb.gov.br/downloads/), e adicioná-las ao projeto.

São **4.719 camadas, 643 GB** — os arquivos do portal com link em funcionamento
que interessam a quem trabalha com o mapa. Ficam de fora os 480 relatórios de
texto e os 54 links quebrados.

Você busca a folha ou o projeto no painel, confirma o download, escolhe o que do
pacote interessa, e as camadas entram no mapa. Sem navegar o site, sem
descompactar à mão, sem procurar onde o arquivo caiu.

Também entrega pronto para o mapa o que exigiria tratamento manual: os **126 projetos aerogeofísicos** em
formato Geosoft (248 GB de XYZ, perto de 1,4 bilhão de pontos) viram tabelas de
pontos, e as **planilhas de geoquímica** sem shapefile viram camadas a partir
das colunas de coordenada.

> **Funciona do QGIS 3.28 ao 4**, com o mesmo pacote. Testado no 3.28.15, no
> 3.44.17 e no 4.2.2 para Windows.

---

## Instalação

```powershell
python empacotar.py --instalar
```

Gera `dist/acervo_cprm-<versão>.zip` e copia para o perfil do QGIS 4
(`--qgis 3` copia para o do QGIS 3). Depois, no
QGIS: **Plugins → Manage and Install Plugins → Installed**, e marque
*Acervo SIG - CPRM/SGB*.

Em outra máquina, use o ZIP em **Install from ZIP**.

Sem dependência externa: só a biblioteca padrão do Python e o que já vem no
QGIS.

---

## Como usar

O botão na barra de ferramentas abre o painel, ancorado à direita.

1. **Busque.** O campo filtra por folha, projeto ou palavra, ignorando acento e
   caixa — `geologica` acha `Geológica`. O seletor ao lado restringe por tipo.
2. **Clique na camada.** Uma ficha mostra título, tipo, tamanho e caminho, e
   avisa se o pacote já está baixado. Clicar não transfere nada.
3. **Confirme.** O botão **Baixar…** (ou duplo clique) abre um diálogo com o
   que será transferido, o tamanho, o destino e o ID no GEOSGB. Acima de 200 MB
   há aviso explícito. Se o pacote já estiver em disco, o botão vira
   **Adicionar ao projeto**.
4. **Converta o XYZ, se houver.** Em pacote de aerogeofísica, o plugin lista os
   arquivos Geosoft com o que deduziu de cada um e você marca o que converter.
5. **Escolha o que entra.** O plugin lista cada arquivo do pacote com tipo,
   contagem e CRS. Camadas vazias vêm desmarcadas; o que o QGIS não abre
   aparece como *somente download*.

As camadas entram num grupo com o nome do pacote, recolhido, no topo do painel
de camadas — vetores acima dos rasters, para o GeoTIFF não esconder os
lineamentos. Download e conversão rodam em segundo plano, com barra de progresso
no topo do mapa e botão de cancelar.

**Pasta de destino** — padrão `Documentos\Acervo CPRM`, alterável no rodapé.
Cada pacote ganha uma pasta própria direto ali, e é ela que responde "já baixei
isto?".

**Atualizar catálogo** — busca a versão mais recente no repositório e acrescenta
o que o SGB publicou no site desde então. Se falhar, o plugin segue com o
catálogo que já estava em uso.

> A lista fica por último no painel, e é de propósito: ancorado à direita, o
> painel tem a altura da janela do QGIS, e com a ficha e os botões no rodapé
> eles caíam fora do monitor. Com a árvore em último, tudo o que se clica fica a
> uma distância fixa do topo.

---

## O que está disponível

| Tipo | Camadas | Abre no QGIS como |
|---|---:|---|
| Vetores | 1.523 | vetor |
| Mapa (PDF) | 2.062 | raster, quando for GeoPDF |
| Geoquímica — planilha | 336 | tabela — ou pontos |
| KML | 301 | vetor |
| Geofísica — Geotiff | 243 | raster, sem a moldura branca |
| Geofísica — XYZ | 141 | tabela de pontos |
| Nuvem de pontos (LiDAR) | 56 | nuvem de pontos |
| Ortofoto e raster | 56 | raster |
| Geoquímica — CSV | 1 | tabela — ou pontos |

### Conversão de XYZ aerogeofísico em camada de pontos

Converte os arquivos XYZ do Geosoft — formato que o QGIS não lê — em camada
vetorial de pontos, uma feição por estação de medida.

- **Atributos:** linha de voo, tipo de linha (medida ou `Tie`), número do voo,
  data e todos os canais do levantamento (magnetometria, gamaespectrometria,
  altimetria), um campo por canal.
- **CRS:** identificado por arquivo, em grau decimal (`EPSG:4326`), UTM
  (Córrego Alegre, SAD69, WGS 84 ou SIRGAS 2000, fusos 18S a 25S) ou Mercator
  Equatorial sobre esfera Clarke 1880. Quando não é determinável, o fuso é
  escolhido na tela; o plugin não converte sem CRS.
- **Validação:** a extensão resultante é conferida contra o território
  brasileiro e contra a caixa de coordenadas declarada no leiame do projeto.
  Divergência bloqueia a conversão.
- **Saída:** GeoParquet (padrão) ou GeoPackage, gravada ao lado do XYZ de
  origem, com opção de remover o arquivo bruto.

### Espacialização de planilhas de geoquímica

Gera camada de pontos a partir das colunas de coordenada de tabelas `.xlsx`,
`.xls` e `.csv` sem shapefile associado — 132 dos 337 pacotes de geoquímica do
acervo.

- **Entrada:** colunas `LATITUDE`/`LONGITUDE` (ou `LAT`/`LON`), em graus
  decimais, uma camada por aba da planilha. Coordenada em UTM não é convertida;
  nenhuma planilha do acervo depende disso.
- **CRS:** SIRGAS 2000 (`EPSG:4674`) por padrão, o mesmo que o SGB declara no
  shapefile das mesmas análises; alterável no seletor de projeção do QGIS.
- **Saída:** GeoPackage ao lado da planilha, com todos os atributos originais
  preservados. Registros sem coordenada válida são descartados.

### Junção das análises de geoquímica ao shape das amostras

Junta a planilha de resultados analíticos ao shapefile das amostras do mesmo
pacote — 205 dos 337 pacotes de geoquímica. O shape traz a coordenada e a ficha
de campo; a planilha traz as concentrações, sem coordenada.

- **Chave:** o número de laboratório (`Num_Lab`, `NÚMERO_DE_LABORATÓRIO` e mais
  seis grafias), detectado por expressão regular sobre o nome da coluna. O
  número de campo é a reserva. Medido no acervo inteiro: o laboratório casa
  99,98% das linhas; o campo, 97,80%, e se repete no shape em 119 pacotes.
- **Saída:** um ponto por **linha da planilha**, com os atributos do shape
  seguidos dos resultados. A amostra analisada por mais de um método vira mais
  de um ponto no mesmo lugar, com `ABERTURA` e `LEITURA` dizendo qual é qual —
  o mesmo elemento dá valores diferentes por método em 516 abas.
- **Transparência:** o diálogo mostra a coluna usada e quantas linhas casaram;
  o que não casa fica de fora e é contado. A coluna `juncao_por` registra como
  cada linha achou a sua amostra.
- **Arquivos:** GeoPackage ao lado da planilha. Planilha e shape originais não
  são alterados. Roda em segundo plano, com barra de progresso.

### Máscara de transparência nos GeoTIFF de geofísica

Acrescenta banda alfa aos GeoTIFF RGB dos levantamentos aerogeofísicos, que são
publicados sem `nodata`, sem máscara e sem canal alfa.

- **Máscara:** os pixels de fundo — o enquadramento branco fora da área
  levantada, de 33% a 49% da imagem — ficam transparentes. Pixels brancos
  internos à área de dado, como as anomalias K-Th-U saturadas de uma composição
  ternária, permanecem opacos.
- **Saída:** o mesmo GeoTIFF com 4 bandas, georreferência e valores RGB
  inalterados, recomprimido em DEFLATE. Aplicado automaticamente no download dos
  pacotes do tipo `Geofísica-Geotiff`.

### Filtro espacial do catálogo

Restringe a árvore do acervo às camadas que intersectam uma extensão geográfica.

- **Só nesta tela:** interseção com a extensão visível do mapa, reprojetada do
  CRS do projeto para `EPSG:4326`.
- **Ir para cidade:** enquadra o mapa num dos 5.571 municípios do IBGE e aplica
  o filtro.
- **Indexação:** o catálogo do GEOSGB não publica geometria. A envoltória de
  cada camada é derivada do código de folha da Carta Internacional ao
  Milionésimo no título (`SC.24`, `SB.21-Z-A-III-2`, escalas 1:1.000.000 a
  1:25.000) e, para a aerogeofísica, do número do projeto (`1009-XYZ`) contra a
  camada índice do geoportal do SGB. Cobertura de **76,8%** do acervo; o
  restante é ocultado pelo filtro, com a contagem exibida no painel.
- **Sem rede:** as tabelas de municípios (IBGE) e de projetos (geoportal SGB)
  são embutidas no plugin. Em execução, o plugin só acessa o GEOSGB.

---

## Arquitetura

```
acervo_cprm/
├── __init__.py           classFactory
├── metadata.txt          manifesto (do QGIS 3.28 ao 4.99)
├── plugin.py             ação na barra, ciclo de vida do painel
├── painel.py             QDockWidget: árvore, busca, ficha, ações
├── dialogo_download.py   confirmação antes de transferir
├── dialogo_camadas.py    seleção do que entra no projeto
├── dialogo_xyz.py        o que converter, e por que o plugin leu assim
├── baixador.py           QgsTask: download, verificação, extração
├── geosgb.py             lê no site do SGB o que o catálogo ainda não tem
├── tarefa_catalogo.py    QgsTask: atualização do catálogo
├── tarefa_xyz.py         QgsTask: conversão do XYZ, com progresso
├── tarefa_tabelas.py     QgsTask: conversão das planilhas de geoquímica
├── geoquimica.py         junta a planilha de análises ao shape das amostras
├── xyz.py                o leitor de XYZ: dialetos, coordenada, CRS
├── alfa.py               tira a moldura branca dos GeoTIFF da geofísica
├── pacote.py             descompactação, inspeção, adição ao projeto
├── catalogo.py           leitura do catálogo, árvore, nomes seguros
├── folhas.py             onde cada camada fica, pela malha do IBGE
├── municipios.py         busca por cidade, offline
├── projetos.py           área dos projetos, do geoportal do SGB
├── config.py             preferências e as listas de tipos/extensões
└── dados/
    ├── catalogo_sig.csv.gz   174 KB, 4.719 camadas
    ├── municipios.csv.gz     101 KB, 5.571 municípios do IBGE
    └── projetos.csv.gz         9 KB, 376 projetos aerogeofísicos
```

`catalogo.py`, `folhas.py`, `municipios.py`, `projetos.py`, `xyz.py`,
`geoquimica.py` e a maior parte de `pacote.py` **não importam Qt**, então rodam em teste puro. Os diálogos
e o painel são só apresentação.

Decisões que valem registro:

- **Download e conversão em `QgsTask`.** O maior pacote tem 1,6 GB e o maior XYZ
  12,4 GB. Na thread da interface, o QGIS congelaria.
- **Rede via `QgsNetworkAccessManager`, não `urllib`.** O NAM respeita o proxy,
  os certificados e o timeout configurados no QGIS.
- **`config.TIPOS_INCLUIDOS` é fonte única do que entra no catálogo.** O
  gerador e o *Atualizar catálogo* filtram por ela, e um teste falha se o
  catálogo trouxer tipo fora dela. O seletor do painel é uma lista própria, que
  agrupa esses tipos e pega os rótulos em `config.ROTULO_TIPO`.
- **Análise antes de conversão, sempre.** `xyz.analisar()` lê 4.000 linhas e já
  verifica a extensão resultante, antes de gastar 30 minutos com o arquivo todo.
- **Caminhos longos.** Toda escrita passa por `pacote.criar_pasta`, que sempre
  usa o prefixo `\\?\` do Windows. Sem ele, `rglob` devolve lista vazia em
  silêncio acima de 260 caracteres.

> Os comentários do código guardam o **porquê** de cada uma dessas decisões,
> com o caso real e o número medido que a motivaram — o caso dos acentos em
> cp437 no `pacote.py`, a folha de 1:100.000 em `folhas.py`, as cinco formas de
> coordenada no `xyz.py`. Leia-os antes de mexer.

---

## O catálogo

O catálogo já traz o `link_download` verificado.
O plugin só conversa com o site do SGB no *Atualizar catálogo*: ele baixa o
`catalogo.csv.gz` deste repositório e acrescenta o que o site lista e o catálogo
ainda não tem (`geosgb.py`), comparando os IDs.

```powershell
python gerar_catalogo.py --origem caminho\catalogo.csv
```

Lê o `catalogo.csv` completo, filtra por `config.TIPOS_INCLUIDOS` e
`status=ok`, mantém 12 das 35 colunas e grava comprimido — de 5,3 MB para
174 KB. Sem `--origem`, procura o `catalogo.csv` na raiz do repositório.

---

## Testes

```powershell
$q = "C:\Program Files\QGIS 4.2.2\bin\python-qgis.bat"

& $q testes\test_plugin.py              # lógica + um download real
& $q testes\test_plugin.py --sem-rede   # sem tocar a rede
& $q testes\test_xyz.py                 # o leitor de XYZ aerogeofísico
& $q testes\test_alfa.py                # a banda alfa dos GeoTIFF
& $q testes\test_geoquimica.py          # a junção das análises ao shape
& $q testes\test_carga.py               # o plugin com interface de verdade
& $q testes\test_download.py            # a pasta do pacote e as interrupções
& $q testes\test_geosgb.py              # as novidades do site do SGB
& $q testes\test_folhas.py              # a localização pela folha
& $q testes\test_municipios.py          # ir para um município
& $q testes\test_projetos.py            # a localização dos projetos
```

São **384 testes** — 78 de lógica, 53 do leitor de XYZ, 34 da junção de
geoquímica, 27 da malha do IBGE, 19 dos municípios, 10 dos projetos, 23 da banda
alfa, 40 do download, 15 das novidades do site e 85 com interface de verdade —, rodando dentro do QGIS e não contra dublês: é o único jeito de pegar enum
renomeado entre o PyQt5 e o PyQt6 ou sinal que não existe mais.

`test_xyz.py` usa recortes reais dos arquivos do SGB. Quase todo teste ali trava
um defeito que existiu de verdade durante o desenvolvimento. `test_plugin.py`
termina baixando o menor SIG real do acervo (66 KB) e verificando que as 7
camadas abrem com geometria e CRS corretos. `test_carga.py` sobe o plugin com um
`QgisInterface` falso e uma `QMainWindow` real.

---

## Limitações

**Sem simbologia.** Os pacotes trazem arquivos `.lyr`, formato fechado do
ArcGIS, que o QGIS não lê. As camadas chegam com a cor padrão.

**XYZ depende de dedução.** Em 11 dos 126 projetos não há nome de coluna nenhum
e a leitura sai de faixa de valores; em 3 o CRS é um Mercator sem código EPSG. A
tela mostra de onde veio cada decisão, mas quem conhece o dado deve olhar.

**O filtro espacial alcança 76,8% do acervo.** Os 23,2% restantes são LiDAR,
ortofoto e parte da geoquímica, que não dizem onde ficam. Eles somem quando o
filtro está ligado, e o painel diz quantos são.

**Catálogo tem validade.** Os links foram verificados quando o catálogo foi
gerado. Se um falhar, *Atualizar catálogo* costuma resolver.

**RAR no QGIS antigo.** 43 pacotes do SGB são RAR com nome `.zip`, e o GDAL do
QGIS 3.28 não lê esse formato. Neles o arquivo fica guardado como veio, com o
aviso de extrair pelo 7-Zip. No 3.44 e no 4.2 a extração é automática.

---

## Licença

MIT. Os dados baixados são do Serviço Geológico do Brasil — consulte os termos
de uso do [GEOSGB](https://geosgb.sgb.gov.br/).
