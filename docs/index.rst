.. toctree::
   :maxdepth: 2
   :hidden:

   problem_description
   input_data
   getting_started
   command_line
   how_it_works
   examples
   api


Welcome to JSSP's Documentation!
================================

JSSP is an optimization package for the Job Shop Schedule Problem. |br|
For more information on the specific job shop schedule problem JSSP was designed to solve see the :doc:`problem_description` page.

JSSP has two different optimization algorithms: |br|

1. Parallel Tabu Search
2. Genetic Algorithm

:doc:`how_it_works` explains both, and what their parameters do.

========
Features
========

1. Find near optimal solutions to flexible job shop schedule problems with sequence dependency setup times.
2. Use of `Cython <https://cython.org/>`_ C extensions for fast execution of code.
3. Plot tabu search and/or genetic algorithm optimization using `plotly <https://plotly.com/python/>`_.
4. Create gantt charts using `plotly <https://plotly.com/python/>`_, as html files or as figures that you can restyle and export.
5. Create production schedule excel file.
6. Solve an instance with one command, see :doc:`command_line`.

Indices and Tables
==================

* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`

.. |br| raw:: html

  <br/>
