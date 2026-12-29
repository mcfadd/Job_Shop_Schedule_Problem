"""
Puts the data files that `coverage run` leaves behind together, one per process. Use it instead of `coverage combine`.

- Tabu search kills its workers when one of them fails, and the tests make them fail. A worker that is killed while it
  saves its coverage leaves an incomplete file, and `coverage combine` gives up on some of those ("Conflicting file
  tracer name"). They are left out here. That loses nothing but the last lines of a worker that was killed.
- A .pyx file that was not traced is not reported as uncovered. It is missing from the report, which makes the total
  look better. Here that is an error.

Usage:
    JSSP_LINETRACE=1 pip install -e ".[coverage]"
    coverage erase    # else the data of a run that was not combined is mixed into this one
    coverage run -m pytest -n 3
    python tools/combine_coverage.py
    coverage report
"""

import sys
from pathlib import Path

from coverage import Coverage, CoverageData
from coverage.exceptions import CoverageException

REPO_ROOT = Path(__file__).resolve().parent.parent


def is_complete(data_file):
    """
    Returns whether a process got to the end of saving its data.
    """
    data = CoverageData(basename=str(data_file))
    try:
        data.read()
        # coverage saves the lines first and then the names of the plugins that traced them
        return all(
            data.lines(file) is not None and (data.file_tracer(file) or not file.endswith(('.pyx', '.pxd')))
            for file in data.measured_files()
        )
    except CoverageException:
        return False
    finally:
        data.close()


def main():
    for data_file in sorted(REPO_ROOT.glob('.coverage.*')):
        if not is_complete(data_file):
            print(f'{data_file.name} is incomplete, its process was killed. Left out.')
            data_file.unlink()

    coverage = Coverage(data_file=str(REPO_ROOT / '.coverage'), config_file=str(REPO_ROOT / 'pyproject.toml'))
    coverage.combine([str(REPO_ROOT)], strict=True)
    coverage.save()

    traced = {Path(file) for file in coverage.get_data().measured_files()}
    not_traced = [file.name for file in sorted(REPO_ROOT.glob('src/**/*.pyx')) if file not in traced]
    if not_traced:
        sys.exit(f'Not traced: {", ".join(not_traced)}. Were the extensions built with JSSP_LINETRACE=1?')


if __name__ == '__main__':
    main()
