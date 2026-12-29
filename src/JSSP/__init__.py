import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from . import benchmark_plotter, data, exception, genetic_algorithm, solution, solver, tabu_search, util  # noqa: F401
    from .data import FJSData, SpreadsheetData
    from .solution import SolutionFactory
    from .solver import Solver

__all__ = ['FJSData', 'SpreadsheetData', 'SolutionFactory', 'Solver']

# Everything is imported when it is used for the first time. With pandas and plotly it takes seconds, and whatever is
# imported from this package runs this file before, also the command line interface when it only has to print its help.
_MODULES_OF_CLASSES = {
    'FJSData': 'data',
    'SpreadsheetData': 'data',
    'SolutionFactory': 'solution',
    'Solver': 'solver',
}
# `import JSSP` is enough to use these, e.g. JSSP.solver.Solver
_SUBMODULES = (
    'benchmark_plotter',
    'data',
    'exception',
    'genetic_algorithm',
    'solution',
    'solver',
    'tabu_search',
    'util',
)


# With this function a type checker would accept every name, also a misspelled one. It knows the names from the imports.
if not TYPE_CHECKING:

    def __getattr__(name: str) -> Any:
        if name in _MODULES_OF_CLASSES:
            value = getattr(importlib.import_module(f'.{_MODULES_OF_CLASSES[name]}', __name__), name)
            globals()[name] = value  # so that this function is not called again for it
            return value
        if name in _SUBMODULES:
            return importlib.import_module(f'.{name}', __name__)
        raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__, *_SUBMODULES})
