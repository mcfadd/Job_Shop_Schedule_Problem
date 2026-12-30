Command Line
============

The command ``jssp`` solves an instance without a Python script. It is installed together with the package, and
``python -m JSSP`` does the same.
The examples use files of the `repository <https://github.com/mcfadd/Job_Shop_Schedule_Problem>`_, with paths relative to its root.

Solve an Instance
-----------------

Run tabu search for 10 seconds and draw a gantt chart:

.. code-block:: bash

    jssp solve data/fjs_data/Brandimarte/Brandimarte_Mk01.fjs --time 10 --gantt output/gantt.html

The instance is a ``.fjs`` file, or a folder with the files ``jobTasks.csv``, ``machineRunSpeed.csv`` and
``sequenceDependencyMatrix.csv``. Without the last one all setup times are 0. See :doc:`input_data` for the formats.

The schedule within working hours, as an Excel file that starts on a certain day:

.. code-block:: bash

    jssp solve data/setup_times_example --time 10 --excel output/schedule.xlsx --start-date 2027-01-04 --working-hours 08:00-20:00

The search does not know working hours, see :doc:`getting_started`. Without ``--working-hours`` work goes on around the clock,
so that the length of the schedule is the makespan. That is different from the default of the Python functions.

A search that ends after a number of iterations can be repeated. The command prints the seed for that:

.. code-block:: bash

    jssp solve data/fjs_data/Brandimarte/Brandimarte_Mk01.fjs --genetic-algorithm --iterations 1000 --seed 2026

With another version of JSSP the same seed may lead to another schedule.
All parameters of the algorithms that have no option have the default values of the :mod:`Solver <JSSP.solver>`. To change them use Python.

All options:

.. command-help:: solve

Result as JSON
--------------

``--json FILE.json`` writes the result for other programs. With ``--json -`` it is all that goes to stdout:

.. code-block:: bash

    jssp solve data/fjs_data/Brandimarte/Brandimarte_Mk01.fjs --iterations 20 --seed 2026 --json -

========================  ==============================================================================================
Key                       Value
========================  ==============================================================================================
``jssp_version``          version of JSSP
``instance``              path of the instance, on Windows with backslashes
``algorithm``             ``tabu-search`` or ``genetic-algorithm``
``parameters``            ``time`` in seconds or ``iterations``, the other one is null, and the number of ``processes``
``seed``                  seed of the search, also if none was given
``makespan``              makespan in minutes
``operations``            list of the operations in scheduling order
========================  ==============================================================================================

An operation has its ``job``, ``task`` and ``sequence`` number and its ``machine``, all counted from 0. ``start``, ``setup_end`` and ``end``
are minutes from the start of the schedule. The setup is from ``start`` to ``setup_end``, the run from ``setup_end`` to ``end``.
Working hours do not change these times. ``[job, task, sequence, machine]`` is a row of the array that ``Solution`` takes.

Convert a .fjs File
-------------------

Write the csv files for a ``.fjs`` file, e.g. to add setup times to it:

.. code-block:: bash

    jssp convert data/fjs_data/Brandimarte/Brandimarte_Mk01.fjs output/Mk01

Files that are there already are not overwritten.

.. command-help:: convert

Exit Codes and Output
---------------------

====  ================================================================================================
Code  Meaning
====  ================================================================================================
0     success
1     the command failed, e.g. because the instance is invalid or a file cannot be written
2     a mistake in the arguments
130   interrupted with Ctrl-C
143   ended by the signal ``SIGTERM``, e.g. by ``kill`` or ``timeout``. Windows does not have this signal.
====  ================================================================================================

Results go to stdout, errors and notes to stderr. If stderr is a terminal, a search that ends after a time shows a progress bar there.
Whether the files can be written is checked before the search starts. An interrupted search has no result.
