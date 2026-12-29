"""Builds the Cython extensions. All other metadata lives in pyproject.toml."""

import os
from pathlib import Path

from Cython.Build import cythonize
from setuptools import Extension, setup

extensions = [
    Extension('JSSP._rng', ['src/JSSP/_rng.pyx']),
    Extension('JSSP.genetic_algorithm._ga_helpers', ['src/JSSP/genetic_algorithm/_ga_helpers.pyx']),
    Extension('JSSP.solution._makespan', ['src/JSSP/solution/_makespan.pyx']),
    Extension('JSSP.tabu_search._generate_neighbor', ['src/JSSP/tabu_search/_generate_neighbor.pyx']),
]

# JSSP_LINETRACE=1 builds extensions that report every line they run, so that coverage can count the .pyx files.
# They are many times slower, never release a build that was made with it.
linetrace = os.environ.get('JSSP_LINETRACE') == '1'
options = {}
if linetrace:
    for extension in extensions:
        extension.define_macros += [
            ('CYTHON_TRACE', '1'),
            ('CYTHON_TRACE_NOGIL', '1'),
            # From Python 3.13 on Cython reports to sys.monitoring, where the coverage plugin of Cython does not listen.
            ('CYTHON_USE_SYS_MONITORING', '0'),
        ]
    options['compiler_directives'] = {'linetrace': True}


def is_from_the_other_kind_of_build(extension):
    """
    Cython only looks at the age of a .c file, but one with trace calls must not end up in a normal build or vice versa.
    """
    c_file = Path(extension.sources[0]).with_suffix('.c')
    return c_file.exists() and ('__Pyx_TraceLine(' in c_file.read_text(encoding='utf-8')) != linetrace


if any(is_from_the_other_kind_of_build(extension) for extension in extensions):
    options['force'] = True

setup(ext_modules=cythonize(extensions, language_level='3', **options))
