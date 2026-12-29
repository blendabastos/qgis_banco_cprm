# Acervo SIG - CPRM/SGB

[Português](README.md) | **English**

QGIS plugin to search, download and open layers from
[GEOSGB](https://geosgb.sgb.gov.br/downloads/), the data collection of the
Geological Survey of Brazil (SGB/CPRM).

It offers **4,788 layers and 650 GB** of geological maps, airborne geophysics,
geochemistry, LiDAR and orthophotos. It works on **QGIS 3.28 to 4**, with no
external dependencies. The plugin interface is in Portuguese.

## What it does

- **Search** by map sheet, project or keyword, with a file extension filter.
- **Spatial filter:** shows only what covers the visible map area or a
  municipality.
- **Background downloads**, with a progress bar and a cancel button. Packages are
  unzipped and you choose what goes into the project.
- **XYZ files** from airborne geophysics become point layers, in GeoParquet or
  GeoPackage.
- **Geochemistry spreadsheets** become points, using their coordinate columns or
  joined to the sample shapefile.
- **Geophysics GeoTIFFs** have their white frame removed.

## Installation

In QGIS, open **Plugins → Manage and Install Plugins** and search for
*Acervo SIG - CPRM*.

To install from source, with QGIS closed:

```powershell
python empacotar.py --instalar
```

This creates the ZIP in `dist/` and copies the plugin to the QGIS 4 profile. Use
`--qgis 3` for QGIS 3.

## How to use

1. Click the plugin button on the toolbar.
2. Search for a layer and click it to see its details.
3. Click **Baixar…** (Download) and confirm.
4. Choose what goes on the map.

Files are saved in `Documentos\Acervo CPRM`, inside your documents folder. To
change it, use **Pasta de destino…** (Destination folder). The **Atualizar
catálogo** (Update catalog) button adds what SGB has published since the last
version.

## What is available

| Extension | Packages | Opens as |
|---|---:|---|
| PDF (maps) | 2,118 | raster, if georeferenced |
| SHP | 1,534 | vector |
| KML / KMZ | 878 | vector |
| GeoTIFF | 800 | raster |
| XLSX / CSV | 337 | table or points |
| XYZ | 161 | points, after conversion |
| LAS | 56 | point cloud |
| JP2 | 56 | raster |

Mixed packages, such as `Base (Vetores, Kmz e Geotif)`, count under each
extension.

## Limitations

- **Spatial filter:** covers 76.1% of the collection. The rest does not state its
  location, and the panel shows how many were left out.
- **XYZ conversion:** some files do not include column names or the coordinate
  system. Check what the plugin inferred before converting.
- **White frame:** not removed in mixed packages.
- **Symbology:** packages come with `.lyr` files, an ArcGIS format that QGIS does
  not read. Layers are added with the default color.
- **RAR:** QGIS 3.28 cannot extract this format. This affects 43 packages, which
  need 7-Zip.

## Development

The plugin code is in `acervo_cprm/`, and the comments (in Portuguese) explain
the reason for each decision.

| Command | Purpose |
|---|---|
| `python empacotar.py` | builds the plugin ZIP |
| `python atualizar_catalogo.py` | adds what is new on GEOSGB to `catalogo.csv.gz` |
| `python gerar_catalogo.py --origem catalogo.csv` | builds the catalog shipped with the plugin |

The 400 tests run with the QGIS Python, one file at a time:

```powershell
& "C:\Program Files\QGIS 4.2.2\bin\python-qgis.bat" testes\test_plugin.py
```

Tested on Windows with QGIS 3.28.15, 3.44.17 and 4.2.2.

## License

[MIT](LICENSE). The data belongs to the Geological Survey of Brazil; see the
[GEOSGB](https://geosgb.sgb.gov.br/) terms of use.

Questions or suggestions:
[issues](https://github.com/blendabastos/qgis_banco_cprm/issues) or
[LinkedIn](https://www.linkedin.com/in/blendabastos).
