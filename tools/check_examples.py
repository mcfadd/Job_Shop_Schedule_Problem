"""
Runs the documentation examples against the *installed* JSSP package, so they cannot silently rot.

- every ```python block in README.md is run as its own script from the repository root
- every notebook in examples/ is executed top to bottom (needs the `notebooks` extra)

Usage:
    pip install ".[notebooks]"
    python tools/check_examples.py              # both
    python tools/check_examples.py --readme     # only the README blocks
    python tools/check_examples.py --notebooks  # only the notebooks
"""

import argparse
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON_BLOCK = re.compile(r"^```python\n(.*?)^```", flags=re.DOTALL | re.MULTILINE)


def run_readme_blocks():
    blocks = PYTHON_BLOCK.findall((REPO_ROOT / 'README.md').read_text(encoding='utf-8'))
    if not blocks:
        raise SystemExit('README.md has no ```python blocks, nothing was checked')

    with tempfile.TemporaryDirectory() as tmp_dir:
        for i, block in enumerate(blocks, start=1):
            # a real file, because the worker processes that tabu search starts re-import the main module
            script = Path(tmp_dir) / f'readme_block_{i}.py'
            script.write_text(block, encoding='utf-8')
            print(f'README.md python block {i} of {len(blocks)} ...', flush=True)
            start = time.perf_counter()
            # the README examples use paths relative to the repository root
            subprocess.run([sys.executable, str(script)], cwd=REPO_ROOT, check=True)
            print(f'  ok ({time.perf_counter() - start:.0f}s)', flush=True)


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
    parser.add_argument('--notebooks', action='store_true', help='only run the notebooks in examples/')
    args = parser.parse_args()
    run_everything = not (args.readme or args.notebooks)

    if args.readme or run_everything:
        run_readme_blocks()
    if args.notebooks or run_everything:
        run_notebooks()


if __name__ == '__main__':
    main()
