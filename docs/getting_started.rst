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
To solve an instance without writing Python use the command ``jssp``, see :doc:`command_line`.

**Important Note** |br|
Job-tasks in jobTasks.csv and sequenceDependencyMatrix.csv need to be in ascending order according to (job_id, task_id),
and all ids and sequence numbers start at 0 and have no gaps. A ``ValueError`` names the file and the row if the input breaks these rules. |br|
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
                                       tabu_list_size=20,
                                       neighborhood_size=250,
                                       probability_change_machine=0.8,
                                       reset_threshold=100,
                                       )

**Note:** See the :mod:`JSSP.solver` module for more optimization functions and parameter options.

Every iteration of tabu search takes the operations of one critical path, a longest chain of operations that wait for each
other, out of the schedule one at a time, and looks where else they could go: on the same machine or on another one that
they can use. It makes the move that leaves the shortest chain through the moved operation, also if the schedule gets
longer. The parameters:

``tabu_list_size``
    The tabu tenure: the number of iterations for which an operation may not be put back on a machine that it was taken
    from, neither at its old place nor at another one. This is what keeps the search from undoing its moves. The default
    is 20. Much longer tenures leave small instances without moves that are allowed.

``neighborhood_size``
    The most evaluations in an iteration. Taking an operation out of the schedule is one evaluation, every position that
    is tried for it is another one. If the limit is reached, the rest of the critical path is not looked at in that
    iteration.

``probability_change_machine``
    The probability that another machine of an operation is looked at when the operation is taken out. Its own machine
    always is. With 0 no operation ever changes its machine.

``reset_threshold``
    The number of iterations without a new best solution after which the tabu tenure grows to twice, and after as many
    again to three times ``tabu_list_size``. Then it starts again with ``tabu_list_size``, as it does when a new best
    solution is found.

``num_solutions_per_process``
    Every process keeps this many of the best schedules it has seen, in ``ts_agent.all_solutions`` of the agents in
    ``solver.ts_agent_list``, the best first. They are different schedules. There are fewer if a search has not seen
    that many.

``neighborhood_wait`` has no effect any more and is deprecated; passing it raises a ``DeprecationWarning``.

The genetic algorithm (``solver.genetic_algorithm_time``, ``solver.genetic_algorithm_iter``) pairs all solutions of its
population in every generation. Two parents have two children, by crossover and mutation, and each child takes the
place of the parent that it is more similar to if it is at least as good. So the population stays diverse and the search
keeps improving for thousands of generations, but it starts slowly: run it for 1000 generations or more, which takes a
few seconds. The parameters:

``selection_method_enum``
    How the parents are chosen. Every solution is a parent once per generation, so this decides who is paired with whom
    and not who survives. The default, ``GASelectionEnum.RANDOM``, pairs them at random. ``GASelectionEnum.TOURNAMENT``
    pairs good solutions with each other and uses ``selection_size``, ``GASelectionEnum.FITNESS_PROPORTIONATE`` takes
    about twice as long per generation. You can also pass a function of your own.

``mutation_probability``
    The probability of each of the two mutations of a child: putting an operation on one of the machines that can run
    it, and moving an operation to another place in the schedule.

``population_size``
    The number of solutions, 200 by default, or pass your own as ``population``.

Reproducible Runs
~~~~~~~~~~~~~~~~~

The algorithms are randomized. Every search method takes a ``seed``: an int, a sequence of ints or a ``numpy.random.SeedSequence``.
The same seed, the same parameters and the same number of iterations return the same solution:

.. code-block:: python

    solution = solver.tabu_search_iter(iterations=500, num_processes=4, seed=2026)
    same_solution = solver.tabu_search_iter(iterations=500, num_processes=4, seed=2026)

Without a seed the solver draws one from the operating system. It keeps the seed of the last search in ``solver.seed``,
and ``verbose=True`` prints it, so a search that turned out well can be repeated:

.. code-block:: python

    solution = solver.genetic_algorithm_iter(iterations=1000)
    same_solution = solver.genetic_algorithm_iter(iterations=1000, seed=solver.seed)

What to know about seeds:

- The result does not depend on the platform, on how the worker processes of tabu search are started, or on which of them
  finishes first. Every worker has a seed of its own that is derived from the seed of the search.
- A search that runs for a certain time (``tabu_search_time``, ``genetic_algorithm_time``) does not repeat, because how far it
  gets depends on the speed and the load of the machine. The seed still decides its random initial solutions.
- A search that is bounded by iterations never looks at the clock. So ``solver.seed`` repeats a ``tabu_search_iter`` or
  ``genetic_algorithm_iter`` exactly, also one that was started without a seed.
- Initial solutions or a population that you pass in have to be the same, and so do the choices of your own selection method.
  A function that calls a member of ``GASelectionEnum`` does not repeat: only the genetic algorithm itself gives the member
  the random number generator of the search.
- Another version of JSSP may return another solution for the same seed.
- JSSP has random number generators of its own. ``random.seed()`` and ``numpy.random.seed()`` have no influence on it,
  and it does not change their state.

``SolutionFactory(data, seed=...)`` and the agents (``TabuSearchAgent``, ``GeneticAlgorithmAgent``) take a seed in the same way.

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

``start_time`` and ``end_time`` are the working hours of every day, weekends included. If they are left out the working day
is from 08:00 to 20:00. The operations are placed within them like this:

- The setup and the run of an operation are one block that is not interrupted. If the block does not fit into what is left of
  the working day, the operation starts at the beginning of the next working day.
- An operation that is longer than a whole working day starts at the beginning of a working day and runs past ``end_time``
  until it is finished. The operations after it start within the working hours again.
- If ``end_time`` is earlier than ``start_time`` the working day is a shift that ends on the next day, e.g. 22:00 to 06:00.
- With ``continuous=True``, or an ``end_time`` that is equal to ``start_time``, work goes on around the clock.

The optimization does not know working hours. It minimizes the makespan of the continuous schedule,
so a schedule within working hours usually takes longer than the makespan of the solution.

Gantt charts take the same parameters and show the same times, see :doc:`examples`.

Below is the beginning of the ``Schedule.xlsx`` that the first script in :doc:`examples` made. |br|
To view the full schedule `download it <_static/Schedule.xlsx>`_.

===========  ======================  ===================  ===========  ======================  ===================
Machine 0                                                 Machine 1
Makespan =   6 days, 6:33:35.609756                       Makespan =   7 days, 4:02:15.517241
Job_Task     Start                   End                  Job_Task     Start                   End
===========  ======================  ===================  ===========  ======================  ===================
29_1 setup   2026-12-28 08:00:00     2026-12-28 08:00:00  11_0 setup   2026-12-28 08:00:00     2026-12-28 08:00:00
29_1 run     2026-12-28 08:00:00     2026-12-28 11:04:52  11_0 run     2026-12-28 08:00:00     2026-12-28 10:13:44
25_0 setup   2026-12-28 11:04:52     2026-12-28 11:07:52  39_0 setup   2026-12-28 10:13:44     2026-12-28 10:19:44
25_0 run     2026-12-28 11:07:52     2026-12-28 14:02:00  39_0 run     2026-12-28 10:19:44     2026-12-28 14:38:08
13_0 setup   2026-12-28 14:02:00     2026-12-28 14:03:00  28_1 setup   2026-12-28 14:38:08     2026-12-28 14:39:08
13_0 run     2026-12-28 14:03:00     2026-12-28 16:24:30  28_1 run     2026-12-28 14:39:08     2026-12-28 17:19:23
10_0 setup   2026-12-28 16:24:30     2026-12-28 16:25:30  2_2 setup    2026-12-29 08:00:00     2026-12-29 08:02:00
10_0 run     2026-12-28 16:25:30     2026-12-28 17:42:52  2_2 run      2026-12-29 08:02:00     2026-12-29 11:46:05
4_2 setup    2026-12-28 17:42:52     2026-12-28 17:45:52  6_0 setup    2026-12-29 11:46:05     2026-12-29 11:47:05
4_2 run      2026-12-28 17:45:52     2026-12-28 18:47:20  6_0 run      2026-12-29 11:47:05     2026-12-29 14:46:34
40_1 setup   2026-12-29 08:00:00     2026-12-29 08:03:00  34_2 setup   2026-12-29 14:46:34     2026-12-29 14:48:34
40_1 run     2026-12-29 08:03:00     2026-12-29 10:50:19  34_2 run     2026-12-29 14:48:34     2026-12-29 17:10:13
30_4 setup   2026-12-29 10:50:19     2026-12-29 10:51:19  8_0 setup    2026-12-29 17:10:13     2026-12-29 17:11:13
30_4 run     2026-12-29 10:51:19     2026-12-29 12:58:02  8_0 run      2026-12-29 17:11:13     2026-12-29 19:59:46
14_0 setup   2026-12-29 12:58:02     2026-12-29 13:03:02  2_1 setup    2026-12-30 08:00:00     2026-12-30 08:04:00
14_0 run     2026-12-29 13:03:02     2026-12-29 14:57:50  2_1 run      2026-12-30 08:04:00     2026-12-30 14:03:54
29_3 setup   2026-12-29 15:00:28     2026-12-29 15:03:28  37_3 setup   2026-12-30 14:03:54     2026-12-30 14:04:54
29_3 run     2026-12-29 15:03:28     2026-12-29 15:52:54  37_3 run     2026-12-30 14:04:54     2026-12-30 15:39:36
9_1 setup    2026-12-29 15:52:54     2026-12-29 15:54:54  6_1 setup    2026-12-31 08:00:00     2026-12-31 08:01:00
9_1 run      2026-12-29 15:54:54     2026-12-29 17:29:12  6_1 run      2026-12-31 08:01:00     2026-12-31 14:46:01
24_0 setup   2026-12-30 08:00:00     2026-12-30 08:02:00  4_0 setup    2026-12-31 14:46:01     2026-12-31 14:47:01
24_0 run     2026-12-30 08:02:00     2026-12-30 10:38:22  4_0 run      2026-12-31 14:47:01     2026-12-31 16:15:34
7_1 setup    2026-12-30 10:38:22     2026-12-30 10:39:22  21_5 setup   2027-01-01 08:00:00     2027-01-01 08:01:00
7_1 run      2026-12-30 10:39:22     2026-12-30 12:18:10  21_5 run     2027-01-01 08:01:00     2027-01-01 14:33:08
===========  ======================  ===================  ===========  ======================  ===================

.. |br| raw:: html

  <br/>
