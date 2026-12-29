Documentation
-------------

Project documentation is built using [Sphinx](https://www.sphinx-doc.org/), which uses [reST](https://docutils.sourceforge.io/rst.html) for markup.
This allows the docs to cover a vast amount of topics without using a thousand-line README file.

The API pages are generated from the docstrings by importing JSSP, so JSSP has to be installed first.
From the root of the repository run:

```bash
pip install -e ".[docs]"
```

This installs JSSP together with the requirements needed for generating the docs. Afterwards, in the `docs` folder, run:

```bash
make html
```

The output files are placed in the `_build/html/` directory and can be browsed (locally) with any browser.
`make html SPHINXOPTS="-W --keep-going"` turns warnings into errors, which is how the docs are built in CI.

If modules were added to or removed from the package, regenerate the files in `api/` with `make buildapi`.

The image of the gantt chart, which is also in the README of the project, is drawn by `python tools/make_docs_images.py`.
Run the script again after a change of how the chart looks. It needs the `benchmark` extra and a local Chrome.

The docs can also be found online at <https://job-shop-schedule-problem.readthedocs.io/>.
Read the Docs builds them from [.readthedocs.yaml](../.readthedocs.yaml) in the root of the repository.
