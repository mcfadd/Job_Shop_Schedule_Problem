# Configuration file for the Sphinx documentation builder.
#
# For the full list of options see:
# https://www.sphinx-doc.org/en/master/usage/configuration.html
#
# The API pages are built with autodoc, which imports JSSP. JSSP therefore has to be
# installed (pip install -e ".[docs]") before the docs are built.

from importlib.metadata import version as _installed_version

master_doc = 'index'

# -- Project information -----------------------------------------------------

project = 'JSSP'
copyright = '2019, Matt McFadden'
author = 'Matt McFadden'

# The full version, including alpha/beta/rc tags. Read from the installed package,
# so it cannot drift from pyproject.toml.
release = _installed_version('JSSP')
version = release


# -- General configuration ---------------------------------------------------

extensions = [
    'sphinx.ext.autodoc',
    'sphinx.ext.autosectionlabel',
    'sphinx_rtd_theme'
]

# Several pages have sections with the same title (e.g. "Submodules"), so labels are prefixed with the document name.
autosectionlabel_prefix_document = True

# The package __init__ files re-export classes from their submodules (see their __all__).
# Without this the re-exported classes would be documented twice, once per package page and
# once on the page of the module that defines them.
autodoc_default_options = {
    'ignore-module-all': True,
}

# Add any paths that contain templates here, relative to this directory.
templates_path = ['_templates']

# List of patterns, relative to source directory, that match files and
# directories to ignore when looking for source files.
# This pattern also affects html_static_path and html_extra_path.
exclude_patterns = ['_build', 'README.md']


# -- Options for HTML output -------------------------------------------------

# Add any paths that contain custom static files (such as style sheets) here,
# relative to this directory. They are copied after the builtin static files,
# so a file named "default.css" will overwrite the builtin "default.css".
html_static_path = ['_static']

html_theme = 'sphinx_rtd_theme'
