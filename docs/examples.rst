Examples
========

This document contains examples for how to use JSSP.
For more in depth examples see the jupyter notebook files in the `examples <https://github.com/mcfadd/Job_Shop_Schedule_Problem/tree/master/examples>`_ folder on GitHub.

The examples are complete scripts. They read the data files with paths relative to the root of the repository, so that is where they have to be run from.
The solver calls are inside ``main()`` behind an ``if __name__ == '__main__':`` guard because tabu search runs in worker processes that import the script again
when they start; without the guard a script fails on Windows, on macOS and on Python 3.14+.

Tabu Search & Genetic Algorithm Example
---------------------------------------

The example below demonstrates how to utilize both parallel tabu search and the genetic algorithm to solve an instance of a job shop schedule problem.
In the example, after initializing the data object from the three csv files, 4 tabu search processes are ran in parallel with each returning 5 solutions.
Next the resulting solutions from parallel tabu search are added to the initial population for the genetic algorithm. The ``solver.genetic_algorithm_time``
function adds randomly generated solutions to the initial population until it has ``population_size`` solutions.
Lastly, an excel file of the production schedule (i.e. solution) is created in the ``./example_output`` directory.

.. code-block:: python

    from JSSP import Solver
    from JSSP.data import SpreadsheetData
    from JSSP.genetic_algorithm import GASelectionEnum


    def main():
        # initialize data
        data = SpreadsheetData('data/setup_times_example/sequenceDependencyMatrix.csv',
                               'data/setup_times_example/machineRunSpeed.csv',
                               'data/setup_times_example/jobTasks.csv')

        # create solver
        solver = Solver(data)

        # run tabu search
        solver.tabu_search_time(runtime=30,  # seconds
                                num_processes=4,
                                num_solutions_per_process=5,
                                tabu_list_size=15,
                                neighborhood_size=250,
                                neighborhood_wait=0.1,
                                probability_change_machine=0.8,
                                reset_threshold=80
                                )

        # add all tabu search solutions to population
        population = []
        for ts_agent in solver.ts_agent_list:
            population += ts_agent.all_solutions

        # run genetic algorithm
        solution = solver.genetic_algorithm_time(runtime=30,  # seconds
                                                 population=population,
                                                 population_size=100,
                                                 selection_method_enum=GASelectionEnum.FITNESS_PROPORTIONATE,
                                                 mutation_probability=0.1
                                                 )

        # create an excel file of the schedule
        solution.create_schedule_xlsx_file('./example_output/Schedule.xlsx')


    if __name__ == '__main__':
        main()

**Output**

`Schedule.xlsx <_static/Schedule.xlsx>`_ (a schedule that was made with this script)

The operations are within the default working hours, 08:00 to 20:00. See :doc:`getting_started` for how to change them.

Alternatively you can run either the genetic algorithm or parallel tabu search for a certain number of iterations instead of time - just use ``solver.tabu_search_iter()`` and/or ``solver.genetic_algorithm_iter()``.

Reproducible Runs Example
-------------------------

The example below runs tabu search twice with the same seed and gets the same solution, then repeats a genetic algorithm
run from the seed that the solver drew for it. See :doc:`getting_started` for what a seed does and does not guarantee.

.. code-block:: python

    from JSSP import Solver
    from JSSP.data import FJSData


    def main():
        data = FJSData('data/fjs_data/Brandimarte/Brandimarte_Mk01.fjs')

        # the same seed and the same number of iterations give the same solution
        first = Solver(data).tabu_search_iter(iterations=50, num_processes=2, seed=2026)
        second = Solver(data).tabu_search_iter(iterations=50, num_processes=2, seed=2026)
        assert first == second

        # without a seed the solver draws one from the operating system, and keeps it
        solver = Solver(data)
        solution = solver.genetic_algorithm_iter(iterations=20, population_size=50, verbose=True)
        print(f'makespan = {solution.makespan:.0f}, seed = {solver.seed}')

        # passing that seed repeats the run
        again = Solver(data).genetic_algorithm_iter(iterations=20, population_size=50, seed=solver.seed)
        assert again == solution


    if __name__ == '__main__':
        main()

Gantt Chart Example
-------------------

The example below demonstrates how to create a gantt chart given a Solution, such as the one returned by the solver in the example above.

.. code-block:: python

    # create a gantt chart html file
    solution.create_gantt_chart_html_file('./example_output/gantt_chart.html', continuous=True)

    # alternatively you can plot a gantt chart in an ipython notebook
    solution.iplot_gantt_chart(continuous=True)

With ``continuous=True`` work goes on around the clock. Without it the chart is made for a working day from ``start_time`` to ``end_time``
(08:00 to 20:00 by default), like the excel file.

.. image:: _static/gantt_chart.png
   :alt: Gantt chart of a schedule for data/setup_times_example
   :width: 900

The chart has one row per machine. The numbers in a bar are the job and, below it, the task. The gray bars without numbers are the setups.

- A bar that is too narrow for its numbers has none. Drag the mouse over a period of time to zoom in, and double-click to zoom out again.
- The start, the end, the setup time and the run time of an operation are shown when the mouse is over its bar.
- There are eight colors, which can also be told apart with a color vision deficiency. With more than eight jobs some jobs share a color, so go by the
  number. Jobs that follow each other on a machine have different colors as far as possible.
- With up to eight jobs there is a legend, and a click on a job in it hides or shows the job. With more jobs the legend would not tell which
  job is which. Use ``highlight_jobs`` to follow some jobs through the schedule:

.. code-block:: python

    # jobs 3 and 18 in color, all others in gray
    solution.create_gantt_chart_html_file('./example_output/two_jobs.html', continuous=True, highlight_jobs=[3, 18])

The background is white. For a dark one, e.g. in a dark notebook, choose a dark template of plotly before the chart is made:

.. code-block:: python

    import plotly.io

    plotly.io.templates.default = 'plotly_dark'

``create_gantt_chart_figure`` takes the same parameters and returns the chart as a plotly ``Figure`` instead of writing or showing it.
Use it to change how the chart looks, or to export it as an image:

.. code-block:: python

    figure = solution.create_gantt_chart_figure(title='Schedule', continuous=True)

    # change how it looks
    figure.update_layout(font_size=16, plot_bgcolor='whitesmoke')
    figure.update_xaxes(gridcolor='lightgray')
    figure.update_traces(marker_color='black', insidetextfont_color='white', selector={'name': 'Job 3'})

    # save the changed figure as html or as an image
    figure.write_html('restyled_gantt_chart.html')
    figure.write_image('restyled_gantt_chart.png', width=1200)

The height of the chart follows the number of machines. If you set a height, leave at least 45 pixels for every machine and about 130 for
the title and the time axis. All labels disappear when the rows are too low for them.

Every job is a trace with the name ``Job 0``, ``Job 1`` and so on, and all setups are in the trace ``setup``.
This puts all of them into a legend that can be scrolled, also if there are more than eight jobs:

.. code-block:: python

    figure.update_traces(showlegend=True)
    figure.update_layout(legend={'orientation': 'v', 'x': 1, 'xanchor': 'left', 'y': 1, 'yanchor': 'top'})

``write_image`` needs the package `kaleido <https://github.com/plotly/Kaleido>`_, see
`static image export <https://plotly.com/python/static-image-export/>`_ in the documentation of plotly.

Benchmark Example
-----------------

The example below demonstrates how to run a benchmark (i.e. create plots & statistical information for run) for both parallel tabu search and the genetic algorithm.

.. code-block:: python

    from JSSP import Solver
    from JSSP.data import FJSData
    from JSSP.genetic_algorithm import GASelectionEnum
    from JSSP.solution import SolutionFactory


    def main():
        # initialize fjs data
        data = FJSData('data/fjs_data/Brandimarte/Brandimarte_Mk10.fjs')

        # ts parameters
        ts_iterations = 200
        num_solutions_per_process = 20
        num_processes = 5
        tabu_list_size = 15
        neighborhood_size = 300
        neighborhood_wait = 0.15
        probability_change_machine = 0.8

        # ga parameters
        ga_iterations = 200
        population_size = 400
        selection_method = GASelectionEnum.FITNESS_PROPORTIONATE
        selection_size = 10
        mutation_probability = 0.2

        # create solver
        solver = Solver(data)

        # run tabu search
        solver.tabu_search_iter(ts_iterations,
                                num_solutions_per_process=num_solutions_per_process,
                                num_processes=num_processes,
                                tabu_list_size=tabu_list_size,
                                neighborhood_size=neighborhood_size,
                                neighborhood_wait=neighborhood_wait,
                                probability_change_machine=probability_change_machine,
                                verbose=True,
                                benchmark=True
                                )

        # add all ts solutions to population
        population = []
        for ts_agent in solver.ts_agent_list:
            population += ts_agent.all_solutions

        solution_factory = SolutionFactory(data)

        # add 25% spt solutions to population
        population += solution_factory.get_n_shortest_process_time_first_solution(int(.25 * population_size))

        # add 25% lpt solutions to population
        population += solution_factory.get_n_longest_process_time_first_solution(int(.25 * population_size))

        # add 25% random solutions to population
        population += solution_factory.get_n_solutions(int(.25 * population_size))

        # run genetic algorithm
        solver.genetic_algorithm_iter(ga_iterations,
                                      population=population,
                                      population_size=population_size,
                                      selection_method_enum=selection_method,
                                      mutation_probability=mutation_probability,
                                      selection_size=selection_size,
                                      verbose=True,
                                      benchmark=True
                                      )

        # output benchmark results
        solver.output_benchmark_results('./example_output/example_benchmark', title='Example Benchmark', auto_open=False)

        # alternatively you can output the results in an ipython notebook
        # solver.iplot_benchmark_results()


    if __name__ == '__main__':
        main()

**Output**

::

    Running benchmark of TS
    Parameters:
    stopping_condition = 200 iterations
    time_condition = False
    num_solutions_per_process = 20
    num_processes = 5
    tabu_list_size = 15
    neighborhood_size = 300
    neighborhood_wait = 0.15
    probability_change_machine = 0.8
    reset_threshold = 100

    Initial Solution's makespans:
    [613, 730, 684, 671, 633]

    child TS process started. pid = 6453
    child TS process started. pid = 6454
    child TS process started. pid = 6462
    child TS process started. pid = 6463
    child TS process started. pid = 6464
    child TS process finished. pid = 6453
    child TS process finished. pid = 6454
    child TS process finished. pid = 6462
    child TS process finished. pid = 6463
    child TS process finished. pid = 6464
    Running benchmark of GA
    Parameters:
    stopping_condition = 200 iterations
    time_condition = False
    population_size = 400
    selection_method = FITNESS_PROPORTIONATE
    mutation_probability = 0.2


The report is about the searches that ran with ``benchmark=True``. If there is none, ``output_benchmark_results`` and
``iplot_benchmark_results`` raise a ``NoBenchmarkResultsException``.

To view benchmark results that were produced this way with JSSP 2.1.0 in 2020 see `example_benchmark <_static/example_benchmark/index.html>`_.

Size of the Html Files
----------------------

The gantt chart and the plots of the benchmark report are drawn by plotly.js, which is about 4.7 MB. By default every html file
contains all of it, so it can be opened without an internet connection. ``create_gantt_chart_html_file`` and
``output_benchmark_results`` have the parameter ``include_plotlyjs`` to make the files smaller:

.. code-block:: python

    # about 100 kB, but it needs an internet connection every time it is opened
    solution.create_gantt_chart_html_file('./example_output/gantt_chart.html', include_plotlyjs='cdn')

    # one copy of plotly.js for the whole folder, no internet connection needed
    solver.output_benchmark_results('./example_output/example_benchmark', auto_open=False, include_plotlyjs='directory')

``True``
    The default. plotly.js is in every html file.

``'cdn'``
    The html files load plotly.js from the internet.

``'directory'``
    The html files load plotly.js from the file ``plotly.min.js`` in the same folder and only work together with it.
    JSSP writes the file if it is not there. One that is there is kept, so delete it after an update of plotly.

Everything else raises a ``ValueError``.
