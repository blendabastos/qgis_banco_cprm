# Acervo SIG - CPRM/SGB

**Português** | [English](README.en.md)

Plugin de QGIS para buscar, baixar e abrir as camadas do
[GEOSGB](https://geosgb.sgb.gov.br/downloads/), o acervo do Serviço Geológico do
Brasil (SGB/CPRM).

São **4.788 camadas e 650 GB** de mapas geológicos, aerogeofísica, geoquímica,
LiDAR e ortofotos. Funciona do **QGIS 3.28 ao 4**, sem dependências externas.

## O que ele faz

- **Busca** por folha, projeto ou palavra, com filtro por extensão.
- **Filtro espacial:** mostra só o que cobre a tela do mapa ou um município.
- **Download em segundo plano**, com barra de progresso e botão de cancelar. O
  pacote é descompactado e você escolhe o que entra no projeto.
- **Arquivos XYZ** de aerogeofísica viram camada de pontos, em GeoParquet ou
  GeoPackage.
- **Planilhas de geoquímica** viram pontos, pelas colunas de coordenada ou
  unidas ao shape das amostras.
- **GeoTIFF de geofísica** perde a moldura branca.

## Instalação

No QGIS, abra **Complementos → Gerenciar e Instalar Complementos** e procure por
*Acervo SIG - CPRM*.

Para instalar a partir do código, com o QGIS fechado:

```powershell
python empacotar.py --instalar
```

O comando gera o ZIP em `dist/` e copia o plugin para o perfil do QGIS 4. Use
`--qgis 3` para o QGIS 3.

## Como usar

1. Clique no botão do plugin na barra de ferramentas.
2. Busque a camada e clique nela para ver a ficha.
3. Clique em **Baixar…** e confirme.
4. Escolha o que entra no mapa.

Os arquivos ficam em `Documentos\Acervo CPRM`. Para mudar, use **Pasta de
destino…**. O botão **Atualizar catálogo** acrescenta o que o SGB publicou desde
a última versão.

## O que está disponível

| Extensão | Pacotes | Abre como |
|---|---:|---|
| PDF (mapas) | 2.118 | raster, se tiver georreferência |
| SHP | 1.534 | vetor |
| KML / KMZ | 878 | vetor |
| GeoTIFF | 800 | raster |
| XLSX / CSV | 337 | tabela ou pontos |
| XYZ | 161 | pontos, depois de convertido |
| LAS | 56 | nuvem de pontos |
| JP2 | 56 | raster |

Pacotes mistos, como `Base (Vetores, Kmz e Geotif)`, contam em cada extensão.

## Limitações

- **Filtro espacial:** alcança 76,1% do acervo. O restante não informa onde fica,
  e o painel mostra quantos ficaram de fora.
- **Conversão de XYZ:** parte dos arquivos não traz o nome das colunas ou o
  sistema de coordenadas. Confira o que o plugin deduziu antes de converter.
- **Moldura branca:** não é removida nos pacotes mistos.
- **Simbologia:** os pacotes trazem `.lyr`, formato do ArcGIS que o QGIS não lê.
  As camadas entram com a cor padrão.
- **RAR:** o QGIS 3.28 não extrai esse formato. São 43 pacotes, que precisam do
  7-Zip.

## Desenvolvimento

O código do plugin está em `acervo_cprm/`, e os comentários explicam o porquê de
cada decisão.

| Comando | Para que serve |
|---|---|
| `python empacotar.py` | gera o ZIP do plugin |
| `python atualizar_catalogo.py` | acrescenta as novidades do GEOSGB ao `catalogo.csv.gz` |
| `python gerar_catalogo.py --origem catalogo.csv` | gera o catálogo embutido no plugin |

Os 400 testes rodam com o Python do QGIS, um arquivo por vez:

```powershell
& "C:\Program Files\QGIS 4.2.2\bin\python-qgis.bat" testes\test_plugin.py
```

Testado no Windows com o QGIS 3.28.15, 3.44.17 e 4.2.2.

## Licença

[MIT](LICENSE). Os dados são do Serviço Geológico do Brasil; consulte os termos
de uso do [GEOSGB](https://geosgb.sgb.gov.br/).

Dúvidas ou sugestões:
[issues](https://github.com/blendabastos/qgis_banco_cprm/issues) ou
[LinkedIn](https://www.linkedin.com/in/blendabastos).
