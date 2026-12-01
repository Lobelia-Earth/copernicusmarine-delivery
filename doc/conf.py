# Configuration file for the Sphinx documentation builder.
#
# For the full list of built-in configuration values, see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

import tomllib
from pathlib import Path

from copernicusmarine_delivery.auth import get_config
from copernicusmarine_delivery.context import get_ingestion_service_url

data = tomllib.loads((Path(__file__).parent.parent / "pyproject.toml").read_text())

# -- Project information -----------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#project-information

project = data["project"]["name"]
copyright = "2026, Lobelia Earth"
author = data["project"]["authors"][0]["name"]
version = data["project"]["version"]
release = version

# -- General configuration ---------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#general-configuration

extensions = [
    "myst_parser",
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx_copybutton",
    "sphinx_click",
    "sphinxcontrib.autodoc_pydantic",
]

# Google-style docstrings (Args/Returns/Raises): readable in editors on hover.
napoleon_google_docstring = True
napoleon_numpy_docstring = False
napoleon_attr_annotations = True

# Show `Path` instead of `pathlib.Path` in types.
python_use_unqualified_type_names = True

# Pydantic models: a table of fields (with types and defaults) instead of the
# constructor signature, and none of the pydantic internals.
autodoc_pydantic_model_show_json = False
autodoc_pydantic_model_show_config_summary = False
autodoc_pydantic_model_show_validator_summary = False
autodoc_pydantic_model_show_validator_members = False
autodoc_pydantic_model_show_field_summary = False
autodoc_pydantic_model_hide_paramlist = True
autodoc_pydantic_model_members_order = "bysource"
autodoc_pydantic_field_list_validators = False
autodoc_pydantic_field_show_constraints = False

myst_enable_extensions = [
    "colon_fence",
    "deflist",
    "substitution",
]

_limits = get_config(get_ingestion_service_url()).api_limits
_recommended_delivery_size_gb = _limits.max_delivery_size_gb * 0.95
myst_substitutions = {
    "recommended_delivery_size_gb": f"{_recommended_delivery_size_gb:g}",
    "recommended_delivery_size_bytes": f"{round(_recommended_delivery_size_gb * 1024**3):,}",
    "max_files": f"{_limits.max_number_of_files_per_delivery:,}".replace(",", "."),
    "max_delivery_size_gb": f"{_limits.max_delivery_size_gb:g}",
    "max_file_size_gb": f"{_limits.max_file_size_gb:g}",
}
myst_heading_anchors = 3

templates_path = ["_templates"]
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store", "__pycache__"]

pygments_style = "sphinx"
pygments_dark_style = "monokai"

# -- Options for HTML output -------------------------------------------------
# https://www.sphinx-doc.org/en/master/usage/configuration.html#options-for-html-output

html_theme = "furo"
html_title = "Copernicus Marine Delivery documentation"
html_static_path = ["_static"]
html_favicon = "_static/favicon_cmems.ico"
html_css_files = ["css/custom.css"]

# -- Options for the furo theme ----------------------------------------------
# https://pradyunsg.me/furo/customisation/

html_logo = "_static/favicon_cmems.ico"

html_theme_options = {
    "light_css_variables": {"color-brand-primary": "#607fad"},
}

html_sidebars = {
    "**": [
        "sidebar/brand.html",
        "sidebar/search.html",
        "sidebar/scroll-start.html",
        "sidebar/navigation.html",
        "sidebar/scroll-end.html",
        "sidebar/github.html",
    ]
}

# -- Hidden CLI options ------------------------------------------------------
# sphinx-click skips hidden options in the options list but still documents
# their environment variable (e.g. the operators-only `--pushing-entity-id`),
# linking to an option that doesn't exist. Remove hidden params from the docs.
from copernicusmarine_delivery.command_line_interface import cli  # noqa: E402


def _drop_hidden_params(command):
    command.params = [p for p in command.params if not getattr(p, "hidden", False)]
    for _sub in getattr(command, "commands", {}).values():
        _drop_hidden_params(_sub)


_drop_hidden_params(cli)
