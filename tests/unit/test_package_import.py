"""
Tests of the package itself, which imports its modules when they are used for the first time.
"""

import subprocess
import sys

import pytest

import JSSP

CLASSES = {'FJSData': 'data', 'SpreadsheetData': 'data', 'SolutionFactory': 'solution', 'Solver': 'solver'}
MODULES = (
    'benchmark_plotter',
    'data',
    'exception',
    'genetic_algorithm',
    'solution',
    'solver',
    'tabu_search',
    'util',
)


def run_python(source):
    # in a new process, because in this one everything is imported already
    process = subprocess.run([sys.executable, '-c', source], capture_output=True, text=True, timeout=120)
    assert process.returncode == 0, process.stderr


def test_import_is_cheap():
    run_python("""
import sys
import JSSP
assert not {'numpy', 'pandas', 'plotly'} & set(sys.modules)
""")


def test_import_of_everything():
    run_python(
        'from JSSP import *; import JSSP; assert Solver(FJSData).data is FJSData; assert JSSP.solver.Solver is Solver'
    )


@pytest.mark.parametrize('name', CLASSES)
def test_class(name):
    # called like this because a name is not looked up a second time
    assert JSSP.__getattr__(name) is getattr(sys.modules[f'JSSP.{CLASSES[name]}'], name)


@pytest.mark.parametrize('name', MODULES)
def test_module_without_an_import_of_its_own(name):
    assert JSSP.__getattr__(name) is sys.modules[f'JSSP.{name}']


def test_dir():
    assert set(dir(JSSP)) >= {*CLASSES, *MODULES}


def test_unknown_name():
    assert not hasattr(JSSP, 'Slover')
    with pytest.raises(ImportError, match="cannot import name 'Slover' from 'JSSP'"):
        from JSSP import Slover  # noqa: F401
