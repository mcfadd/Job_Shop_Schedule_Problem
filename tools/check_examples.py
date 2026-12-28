"""
Runs the documentation examples against the *installed* JSSP package, so they cannot silently rot.

- every ```python block in README.md is run as its own script from the repository root
- every complete script in docs/*.rst (a python code-block with a __main__ guard) is run the same way
- every notebook in examples/ is executed top to bottom (needs the `notebooks` extra)

Usage:
    pip install ".[notebooks]"
    python tools/check_examples.py              # everything
    python tools/check_examples.py --readme     # only the README blocks
    python tools/check_examples.py --docs       # only the scripts in docs/*.rst
    python tools/check_examples.py --notebooks  # only the notebooks
"""

import argparse
import re
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MARKDOWN_PYTHON_BLOCK = re.compile(r"^```python\n(.*?)^```", flags=re.DOTALL | re.MULTILINE)
# a reStructuredText code-block directive, a blank line, then the indented (or blank) lines that follow
RST_PYTHON_BLOCK = re.compile(r"^\.\. code-block:: python\n\n((?:[ \t]+.*\n|\n)+)", flags=re.MULTILINE)
MAIN_GUARD = "if __name__ == '__main__':"


def run_scripts(scripts):
    """
    Runs each (label, source code) pair as its own script from the repository root.

    The examples use data paths relative to the repository root. Each one is written to a real file
    because the worker processes that tabu search starts import the main module again.
    """
    with tempfile.TemporaryDirectory() as tmp_dir:
        for i, (label, source) in enumerate(scripts, start=1):
            script = Path(tmp_dir) / f'example_{i}.py'
            script.write_text(source, encoding='utf-8')
            print(f'{label} ...', flush=True)
            start = time.perf_counter()
            subprocess.run([sys.executable, str(script)], cwd=REPO_ROOT, check=True)
            print(f'  ok ({time.perf_counter() - start:.0f}s)', flush=True)


def run_readme_blocks():
    blocks = MARKDOWN_PYTHON_BLOCK.findall((REPO_ROOT / 'README.md').read_text(encoding='utf-8'))
    if not blocks:
        raise SystemExit('README.md has no ```python blocks, nothing was checked')

    run_scripts([(f'README.md python block {i} of {len(blocks)}', block) for i, block in enumerate(blocks, start=1)])


def run_docs_scripts():
    scripts = []
    for rst_file in sorted((REPO_ROOT / 'docs').glob('*.rst')):
        blocks = [textwrap.dedent(block) for block in RST_PYTHON_BLOCK.findall(rst_file.read_text(encoding='utf-8'))]
        # only complete scripts can be run; the other blocks are fragments that continue an earlier one
        complete = [block for block in blocks if MAIN_GUARD in block]
        scripts += [(f'docs/{rst_file.name} script {i} of {len(complete)}', block)
                    for i, block in enumerate(complete, start=1)]
    if not scripts:
        raise SystemExit('docs/*.rst has no complete python scripts, nothing was checked')

    run_scripts(scripts)


def run_notebooks():
    import nbformat
    from nbclient import NotebookClient

    notebooks = sorted((REPO_ROOT / 'examples').glob('*.ipynb'))
    if not notebooks:
        raise SystemExit('examples/ has no notebooks, nothing was checked')

    for notebook_path in notebooks:
        print(f'{notebook_path.relative_to(REPO_ROOT).as_posix()} ...', flush=True)
        start = time.perf_counter()
        notebook = nbformat.read(notebook_path, as_version=4)
        # the notebooks use paths relative to examples/; the executed copy is not written back
        client = NotebookClient(notebook, timeout=900, kernel_name='python3',
                                resources={'metadata': {'path': str(notebook_path.parent)}})
        client.execute()
        print(f'  ok ({time.perf_counter() - start:.0f}s)', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--readme', action='store_true', help='only run the README.md python blocks')
    parser.add_argument('--docs', action='store_true', help='only run the complete scripts in docs/*.rst')
    parser.add_argument('--notebooks', action='store_true', help='only run the notebooks in examples/')
    args = parser.parse_args()
    run_everything = not (args.readme or args.docs or args.notebooks)

    if args.readme or run_everything:
        run_readme_blocks()
    if args.docs or run_everything:
        run_docs_scripts()
    if args.notebooks or run_everything:
        run_notebooks()


if __name__ == '__main__':
    main()
