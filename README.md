<h1 align="center">Copernicus Marine Delivery package (CLI & Python)</h1>

<div align="center">
  <a href="https://pypi.org/project/copernicusmarine-delivery/"><img src="https://img.shields.io/pypi/v/copernicusmarine-delivery.svg" alt="PyPI" /></a>
  <a href="https://anaconda.org/conda-forge/copernicusmarine-delivery"><img src="https://img.shields.io/conda/vn/conda-forge/copernicusmarine-delivery?logo=anaconda" alt="conda-forge" />
</div>
<div align="center">
  <a href="https://pypi.org/project/copernicusmarine-delivery/"><img src="https://img.shields.io/badge/platform-windows | linux | macos-lightgrey" alt="Supported Platforms" /></a>
  <a href="https://copernicusmarine-delivery.readthedocs.io/en/"><img src="https://img.shields.io/readthedocs/copernicusmarine-delivery/stable?logo=readthedocs" alt="Documentation" /></a>
  <a href="https://joinup.ec.europa.eu/collection/eupl/eupl-text-eupl-12"><img src="https://img.shields.io/badge/licence-EUPL-lightblue" alt="Licence" /></a>
</div>

![Copernicus Marine Service and Mercator Ocean international logos](https://www.mercator-ocean.eu/wp-content/uploads/2022/05/Cartouche_CMEMS_poisson_MOi.png)


> [!WARNING]  
> This is a package for the **data producers** of the Copernicus Marine Service.
> If you need to access and download data, please use the [`copernicusmarine` package](https://toolbox-docs.marine.copernicus.eu/en/stable/).

> [!WARNING]  
> This package is in development and may undergo significant changes.

Python library to help data producers upload data to the Copernicus Marine Data Store (MDS). After uploading your data to the ingestion service, it will be validated and published to the MDS Data Lake, available to users.

This package exposes both a **command line interface (CLI)** and a **Python API**
to submit and get the status of data deliveries (uploads and deletes).

## Documentation

Please refer to the [documentation](https://copernicusmarine-delivery.readthedocs.io/en/stable/)
for more information on how to use this package.
