Getting Started
===============

How to Install
--------------

JSSP requires Python 3.11 or newer. It is not on PyPI; it is installed from the
`GitHub repository <https://github.com/mcfadd/Job_Shop_Schedule_Problem>`_ in one of two ways.

**From a prebuilt wheel (no compiler needed).** Download the wheel that matches your Python version and platform from the
`latest release <https://github.com/mcfadd/Job_Shop_Schedule_Problem/releases/latest>`_ and install that file:

.. code-block:: bash

    pip install path/to/the-wheel-you-downloaded.whl

Wheels are published for CPython 3.11 to 3.15 on Linux (x86_64, aarch64), macOS (x86_64, arm64) and Windows (amd64).
In a file name, ``cp313`` means Python 3.13.

**From source.** This compiles the Cython extensions during the installation, so it needs a C compiler:

.. code-block:: bash

    pip install git+https://github.com/mcfadd/Job_Shop_Schedule_Problem.git

or, from a clone of the repository, ``cd`` to the directory where ``pyproject.toml`` is and run ``pip install .``

If you get an error about ``Python.h`` not being found try installing `python3-dev <https://stackoverflow.com/questions/31002091/what-is-python-dev-package-used-for>`_.
On Windows the compiler comes with the `Microsoft C++ Build Tools <https://visualstudio.microsoft.com/visual-cpp-build-tools/>`_.

How to Use
----------

After installation, JSSP can be imported as a normal python module.

**Important Note** |br|
Job-tasks in jobTasks.csv and sequenceDependencyMatrix.csv need to be in ascending order according to (job_id, task_id). |br|
(see the csv files on `GitHub <https://github.com/mcfadd/Job_Shop_Schedule_Problem/tree/master/data/setup_times_example>`_ for a reference)

For more information on the input data see the :doc:`input_data` section.

Read Data
~~~~~~~~~

To read in a partial flexible job shop schedule problem instance with sequence dependent setup times (i.e. ``.csv`` files), run the following:

.. code-block:: python

    from JSSP.data import SpreadsheetData

    data = SpreadsheetData('sequenceDependencyMatrix.csv',
                           'machineRunSpeed.csv',
                           'jobTasks.csv')

To read in a flexible job shop schedule problem instance (i.e. ``.fjs`` file), run the following:

.. code-block:: python

    from JSSP.data import FJSData

    data = FJSData('Brandimarte_Mk10.fjs')

Optimization
~~~~~~~~~~~~

To run an optimization algorithm first create a ``Solver`` instance:

.. code-block:: python

    from JSSP.solver import Solver

    solver = Solver(data)

Next, run the optimization algorithm:

.. code-block:: python

    # runs 4 parallel tabu search processes for 500 iterations each
    solution = solver.tabu_search_iter(iterations=500,
                                       num_processes=4,
                                       tabu_list_size=15,
                                       neighborhood_size=250,
                                       neighborhood_wait=0.1,
                                       probability_change_machine=0.8,
                                       reset_threshold=100,
                                       )

**Note:** See the :mod:`JSSP.solver` module for more optimization functions and parameter options.

.. important::

    Tabu search runs in worker processes, and those import your script again when they start.
    In a script (as opposed to a notebook or an interactive session) the code that calls the solver therefore
    has to be inside an ``if __name__ == '__main__':`` block, otherwise it fails on Windows, on macOS and on Python 3.14+.
    The :doc:`examples` show the complete pattern.

Output
~~~~~~

Now that you have a Solution object run the following to produce a production schedule (excel file):

.. code-block:: python

    import datetime

    solution.create_schedule_xlsx_file(output_path='./Schedule.xlsx',
                                       start_date=datetime.date.today(),
                                       start_time=datetime.time(8, 0),
                                       end_time=datetime.time(20, 0))

Below is only a portion of a ``Schedule.xlsx`` that was produced this way in 2020. |br|
To view the full schedule `download it <_static/Schedule.xlsx>`_.

==========  =================== =================== ==========  =================== ===================
Machine 0                                           Machine 1
Makespan =  15 days, 19:24:51                       Makespan =  9 days, 19:05:14
Job_Task    Start               End                 Job_Task    Start               End
48_0 setup  2020-02-29 08:00:00	2020-02-29 08:00:00 28_1 setup	2020-02-29 08:00:00 2020-02-29 08:00:00
48_0 run    2020-02-29 08:00:00	2020-02-29 10:20:36 28_1 run	2020-02-29 08:00:00 2020-02-29 10:40:15
4_2 setup   2020-02-29 10:20:36	2020-02-29 10:21:36 19_0 setup	2020-02-29 10:40:15 2020-02-29 10:45:15
4_2 run	    2020-02-29 10:21:36	2020-02-29 11:23:04 19_0 run	2020-02-29 10:45:15 2020-02-29 17:33:45
11_2 setup  2020-02-29 11:23:04	2020-02-29 11:24:04 40_0 setup	2020-03-01 17:33:45 2020-03-01 17:33:45
11_2 run    2020-02-29 11:24:04	2020-02-29 13:18:12 40_0 run	2020-03-01 17:33:45 2020-03-01 23:11:31
31_0 setup  2020-02-29 13:18:12	2020-02-29 13:21:12 30_0 setup	2020-03-03 23:11:31 2020-03-03 23:11:31
31_0 run    2020-02-29 13:21:12	2020-02-29 16:33:53 30_0 run	2020-03-03 23:11:31 2020-03-04 01:17:44
8_0 setup   2020-02-29 16:33:53	2020-02-29 16:34:53 4_0 setup	2020-03-04 01:17:44 2020-03-04 01:18:44
8_0 run	    2020-02-29 16:34:53	2020-02-29 17:54:21 4_0 run     2020-03-04 01:18:44 2020-03-04 02:47:17
10_0 setup  2020-02-29 17:54:21	2020-02-29 17:56:21 10_1 setup	2020-03-04 02:47:17 2020-03-04 02:48:17
10_0 run    2020-02-29 17:56:21	2020-02-29 19:13:43 10_1 run	2020-03-04 02:48:17 2020-03-04 05:36:09
49_1 setup  2020-03-01 19:13:43	2020-03-01 19:13:43 45_1 setup	2020-03-04 05:36:09 2020-03-04 05:37:09
49_1 run    2020-03-01 19:13:43	2020-03-01 22:25:26 45_1 run	2020-03-04 05:37:09 2020-03-04 07:08:35
32_1 setup  2020-03-03 22:25:26	2020-03-03 22:25:26 37_3 setup	2020-03-04 07:08:35 2020-03-04 07:11:35
32_1 run    2020-03-03 22:25:26	2020-03-03 23:45:17 37_3 run	2020-03-04 07:11:35 2020-03-04 08:46:16
25_0 setup  2020-03-05 23:45:17	2020-03-05 23:45:17 29_0 setup	2020-03-04 08:46:16 2020-03-04 08:47:16
25_0 run    2020-03-05 23:45:17	2020-03-06 02:39:25 29_0 run	2020-03-04 08:47:16 2020-03-04 10:29:46
13_0 setup  2020-03-06 02:39:25	2020-03-06 02:40:25 44_1 setup	2020-03-04 10:29:46 2020-03-04 10:32:46
13_0 run    2020-03-06 02:40:25	2020-03-06 05:01:55 44_1 run	2020-03-04 10:32:46 2020-03-04 13:39:18
28_3 setup  2020-03-06 05:01:55	2020-03-06 05:05:55 6_0 setup	2020-03-04 13:39:18 2020-03-04 13:43:18
28_3 run    2020-03-06 05:05:55	2020-03-06 07:01:30 6_0 run     2020-03-04 13:43:18 2020-03-04 16:42:47
5_3 setup   2020-03-06 07:01:30	2020-03-06 07:02:30 28_4 setup	2020-03-05 16:42:47 2020-03-05 16:42:47
5_3 run	    2020-03-06 07:02:30	2020-03-06 09:00:23 28_4 run	2020-03-05 16:42:47 2020-03-05 20:44:03
9_1 setup   2020-03-06 09:00:23	2020-03-06 09:01:23 12_2 setup	2020-03-07 20:44:03 2020-03-07 20:44:03
9_1 run	    2020-03-06 09:01:23	2020-03-06 10:35:41 12_2 run	2020-03-07 20:44:03 2020-03-08 00:39:12
22_1 setup  2020-03-06 10:35:41	2020-03-06 10:36:41 48_4 setup	2020-03-08 00:39:12 2020-03-08 00:40:12
22_1 run    2020-03-06 10:36:41	2020-03-06 12:06:51 48_4 run	2020-03-08 00:40:12 2020-03-08 03:07:43
==========  =================== =================== ==========  =================== ===================

.. |br| raw:: html

  <br/>
