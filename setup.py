"""Builds the Cython extensions. All other metadata lives in pyproject.toml."""

from Cython.Build import cythonize
from setuptools import Extension, setup

extensions = [
    Extension('JSSP._rng', ['src/JSSP/_rng.pyx']),
    Extension('JSSP.genetic_algorithm._ga_helpers', ['src/JSSP/genetic_algorithm/_ga_helpers.pyx']),
    Extension('JSSP.solution._makespan', ['src/JSSP/solution/_makespan.pyx']),
    Extension('JSSP.tabu_search._generate_neighbor', ['src/JSSP/tabu_search/_generate_neighbor.pyx']),
]

setup(ext_modules=cythonize(extensions, language_level='3'))
