# Changelog

Notable changes to JSSP. Versions follow [Semantic Versioning](https://semver.org/).

## Unreleased

### Added

- `jobTasks.csv` can have an optional column `Processing_Times` with the minutes on each usable machine, for
  processing times that do not follow from pieces and run speeds. `Task.processing_times` has them.
- `GeneticAlgorithmAgent.start` takes an optional `callback` that is called once per pair of parents.
- `Solution.create_gantt_chart_figure` returns the gantt chart as a plotly figure, to restyle it or to export it as an
  image.
- `Solution.create_gantt_chart_html_file` and `Solver.output_benchmark_results` have a parameter `include_plotlyjs`
  for smaller html files. `'cdn'` loads plotly.js (about 4.7 MB) from the internet, `'directory'` from one
  `plotly.min.js` next to the html files. The default, `True`, still writes self-contained files.
- `highlight_jobs`, a parameter of `Solution.create_gantt_chart_figure`, `create_gantt_chart_html_file` and
  `iplot_gantt_chart`: a list of job ids that stay in color while all other jobs are gray. An unknown id raises a
  `ValueError`.
- `seed` parameter for `Solver.tabu_search_time`, `tabu_search_iter`, `genetic_algorithm_time`,
  `genetic_algorithm_iter`, for `TabuSearchAgent`, `GeneticAlgorithmAgent` and `SolutionFactory`. The same seed, the
  same parameters and the same number of iterations return the same solution, on every platform and for every start
  method of the worker processes. A seed is an int, a sequence of ints or a `numpy.random.SeedSequence`.
- `Solver.seed` has the seed of the last search, also if it was drawn from the operating system, and `verbose=True`
  prints it.
- `Task` and `Job` have properties instead of getters: `job_id`, `task_id`, `sequence`, `usable_machines`, `pieces`,
  `processing_times` and `job_id`, `tasks`, `number_of_tasks`, `max_sequence`. `Job.max_sequence` can be assigned, the
  others are read-only.
- `UnsupportedFileTypeException` (a `ValueError`) for an input file that is neither .csv nor .xlsx, and
  `NoBenchmarkResultsException` (a `RuntimeError`) if there are no benchmark results to show. Both are still a
  `UserWarning`, which was raised before.
- The command `jssp` (also `python -m JSSP`). `jssp solve instance.fjs --time 30 --gantt out.html` solves a .fjs file
  or a folder with csv files, and can write a gantt chart, an Excel file and a JSON file. `jssp convert` makes csv
  files of a .fjs file.
- `Solution` has a hash that agrees with `==`, so solutions can be put in a set and used as keys of a dict.
- Type hints for all of JSSP, checked with mypy. The file `py.typed` makes the type checkers of other projects use them,
  so they find a call of `Solver` with a wrong argument.
- The page "How It Works" in the docs explains how a schedule is encoded, how the tabu search and the genetic
  algorithm work, what their parameters do, and which parts come from the literature.

### Changed

- The verbose output and the benchmark report show the selection method as `TOURNAMENT` instead of
  `_tournament_selection`.
- `GASelectionEnum` can no longer be subclassed, because Python does not allow extending an enum that has members.
  Pass your own selection function instead.
- With `continuous=False`, an operation longer than a working day starts at the beginning of a day and runs through.
  An `end_time` earlier than `start_time` is a shift over midnight, an equal one means around the clock.
- With `continuous=False`, `Operation.wait` is the time the machine is idle in calendar time, nights included.
- `SpreadsheetData` checks its input and raises a `ValueError` that names the table, the row and what was expected.
  Before, unsorted rows, gaps in the ids, run speeds of 0 or a setup-time matrix of the wrong size, missing columns or
  unreadable values ended in an `IndexError`, in wrong data or in a crash. Rows of different jobs that are interleaved
  used to load and are now refused.
- The progress bar is drawn by the process that calls the solver instead of a child process, so in a notebook it
  appears in the output of the cell.
- `Solver.ts_agent_list` is in the order of the initial solutions instead of the order in which the workers finished.
- `SpreadsheetData` raises a `ValueError` for setup times and `Pieces` that are not whole numbers, which were cut to
  integers without a message, so another instance was solved. Whole numbers written as `2.0` stay valid.
- `SpreadsheetData` raises a `ValueError` if `Usable_Machines` lists a machine more than once. If the list had more
  entries than there are machines, it was cut, and the search never moved the task to the machines that were cut.
- `FJSData` and `Data.convert_fjs_to_csv` check the `.fjs` file and raise a `ValueError` that names the file and the
  line. Before, a machine number above the count in the header ended in an `IndexError`, a machine number of 0 became
  the last machine, and a job line of the wrong length or a wrong number of jobs could load as another instance. The
  converter writes no files if it refuses one.
- The bars of Gantt charts are labeled with the job and, below it, the task where the bar is wide enough. Zooming in
  shows more labels. The hover text has the job, task, machine, sequence, start, end, setup and run time.
- Gantt charts use eight colors that can be told apart, also with a color vision deficiency. With more than eight jobs
  some jobs share a color, as far as possible not those that follow each other on a machine.
- The legend of a Gantt chart lists the jobs only if each of them has its own color (up to eight jobs, or up to eight
  highlighted ones). With more jobs a job can no longer be hidden with a click unless the legend is turned on again,
  see the docs.
- The height of a Gantt chart follows the number of machines, every machine has a row, a zoom only changes the time
  axis, and the background is white. If another default template of plotly is set, such as `plotly_dark`, the chart
  uses that.
- If `SolutionFactory` finds no feasible solution in 100 attempts it raises `InfeasibleSolutionException` with a
  message. It used to end in `RecursionError`, or to return a random solution from the processing-time methods. Those
  can raise it although a feasible solution exists, if the processing time rule leads to a dead end.
- JSSP draws its random numbers from generators of its own. `random.seed()` and `numpy.random.seed()` no longer
  influence JSSP, and JSSP no longer changes the global random state.
- The searches make their random initial solutions with a factory of their own and do not use
  `Solver.solution_factory` any more.
- The members of `GASelectionEnum` accept the random number generator of the search as an optional third argument.
- A seed means other random choices than in an earlier version, where a script seeded the global generators. Searches
  that run for a certain time (`tabu_search_time`, `genetic_algorithm_time`) are not repeatable, by design.
- CI measures the coverage of the tests, including the Cython code and the code that runs in worker processes, and
  fails below 95%. The new `coverage` extra installs what is needed to measure it locally.
- The `test` extra installs openpyxl, because reading `.xlsx` instances is tested now.
- A `selection_size` below 2 raises a `ValueError` instead of an `AssertionError`.
- An `InfeasibleSolutionException` always has a message that says what makes a solution infeasible.
- `import JSSP` imports pandas, plotly and the modules of the package when they are used for the first time.
- Tabu search is a new algorithm. It moves operations of a critical path and values a move from the longest paths
  before and after it, instead of building the schedule of random neighbors. In a measurement of both versions on one
  machine (4 searches x 1000 iterations, best of 5 runs) the average gap to the best known makespans of Mk01 to Mk10
  went from 7.9% to 2.5%, and an iteration takes well below a millisecond on the instances in `data/fjs_data`. A seed
  leads to other results than in earlier versions.
- `tabu_list_size` is the tabu tenure, the number of iterations for which an operation may not be put back on a
  machine that it left. Its default is 20 instead of 50.
- `neighborhood_size` is the most evaluations per iteration: taking an operation out of the schedule is one, every
  position valued for it is one.
- `reset_threshold` is the number of iterations without a new best solution after which the tabu tenure grows to twice
  and three times `tabu_list_size`; 0 keeps it fixed. `probability_change_machine` is the probability that another
  machine of an operation is looked at when it is moved.
- `TabuSearchAgent.all_solutions` has the best different schedules that the search has seen, the best first, and no
  schedule twice. It was sorted worst first and filled up with copies of the initial solution. It has fewer than
  `num_solutions_to_find` entries if the search has not seen that many.
- A tabu search that is bounded by iterations never looks at the clock, so `Solver.seed` repeats every
  `tabu_search_iter`, also one that was started without a seed.
- The searches of `tabu_search_time` stop within a few milliseconds of the runtime, and Ctrl-C stops a search on every
  instance size.
- With `benchmark=True`, `neighborhood_size_v_iter` is the number of evaluations per iteration and `tabu_size_v_iter`
  the number of moves that are tabu; these and `seed_solution_makespan_v_iter` are numpy arrays instead of lists. The
  plots of the benchmark report show at most 2000 points per tabu search, the lowest and highest value of every
  stretch of iterations, and have new titles.
- `tabu_list_size`, `neighborhood_size`, `reset_threshold`, `num_solutions_per_process` and `num_solutions_to_find` raise
  a `ValueError` if they are too small or not whole numbers, and so does a `probability_change_machine` outside [0, 1].
- `SpreadsheetData` raises a `ValueError` for setup times below -1. They used to mean the same as -1, not allowed.
- `Solution.operation_2d_array` is a read-only copy of the array that the solution is made from. Changing it in place
  raises `ValueError`; copy it and make a new `Solution` instead. Assigning another array to the attribute still
  works, it has to have an integer type.
- Comparing a `Solution` with something that is not one returns `False` instead of raising `AttributeError`.
- The genetic algorithm runs about 15 times as many generations per second (11 to 18 times, depending on instance and
  selection method). Results for a seed are the same.
- Comparing two `Solution` objects is faster.
- The plots of tabu search in the benchmark report have a line per search that can be followed: the best makespan so
  far, or the mean of a stretch of iterations. The values that were plotted before are pale behind it.
- The makespan plot leaves out the first iterations of a tabu search if they would flatten the rest; a double-click
  shows them. A search has the same color in every plot.
- The API documentation takes the types from the type hints. It now also shows them for properties and for the
  attributes `data`, `makespan` and `machine_makespans` of `Solution`, and says what makes a `Solution` infeasible.
- The genetic algorithm keeps its population diverse and finds shorter schedules in searches of about 1000 generations
  or more: on the Brandimarte instances they are about 7 % shorter on average after 1000 generations. A child now
  competes with the parent it is more similar to and takes its place if it is at least as good (deterministic
  crowding), instead of the best two of parents and children going on. Short searches got worse: after 100 generations
  the best schedule is about 10 % longer than before, after 300 about as long. Run it for 1000 generations or more,
  which takes a few seconds.
- The default selection method of `Solver.genetic_algorithm_time`, `Solver.genetic_algorithm_iter` and
  `GeneticAlgorithmAgent` is `GASelectionEnum.RANDOM` instead of `TOURNAMENT`. Every solution is now a parent once per
  generation, so the selection method decides who is paired with whom, not who survives. Pass
  `selection_method_enum=GASelectionEnum.TOURNAMENT` for the old pairing.
- `mutation_probability` of the genetic algorithm is the probability of each of two mutations: putting an operation on
  one of the machines that can run it, and (new) moving an operation to another place in the schedule.
- The docs show current output: an Excel schedule, a Gantt chart and a benchmark report that
  `tools/make_docs_output.py` makes. The report from 2020 is gone.
- `docs/make.bat` has the target `buildapi`, as the Makefile.
- The API documentation describes the attributes of `Solver` and `GeneticAlgorithmAgent` that have the results, and
  says what happens if `initial_solutions` or `population` has fewer or more solutions than `num_processes` or
  `population_size`.

### Deprecated

- The getters of `Task` and `Job`, e.g. `get_job_id()`, and `Job.set_max_sequence()`. They still work and give a
  `DeprecationWarning` that names the property. `Job.get_task(task_id)` and `Data.get_job(job_id)` are not deprecated.
- Overriding one of these getters in a subclass. JSSP still uses the override, defining the class gives a
  `DeprecationWarning`.
- `neighborhood_wait` of `Solver.tabu_search_time`, `Solver.tabu_search_iter` and `TabuSearchAgent` has no effect.
  Passing a value gives a `DeprecationWarning`.

### Fixed

- `GASelectionEnum` had no members. `TOURNAMENT`, `FITNESS_PROPORTIONATE` and `RANDOM` are now real enum members that
  can be iterated, looked up by name and pickled. They can still be called like functions.
- A selection method without a `__name__`, such as a `functools.partial` object, raised an `AttributeError` with
  `verbose=True`.
- Schedules and Gantt charts made with `continuous=False` (the default) ignored `start_time` and `end_time`.
  Operations are now kept within the working hours, an operation that is moved to the next day keeps its setup time,
  and the later tasks of its job wait for it on other machines too. The output for `continuous=True` has not changed.
- `Data.convert_fjs_to_csv` gave every machine of a task the same processing time. Files converted with an older
  version from an instance with different times per machine (all Brandimarte and half of the Dauzere instances in
  `data/fjs_data`) describe a different instance and have to be converted again.
- A list in `Usable_Machines` without its square brackets was read without its first and last character. It is now a
  `ValueError`.
- `.fjs` files whose first line has only the number of jobs and machines can be read and converted. The third number
  is optional.
- `progress_bar=True` works with runtimes given as floats, as `timedelta`, as numpy numbers, below one second and
  zero. The bar used to crash with a traceback on stderr.
- The progress bar fills up again, follows the clock, and ends together with the search, also if the search raises.
- The genetic algorithm no longer fails with an `UnboundLocalError` if the time is up before its first generation or
  its first feasible child.
- A tabu search worker process that raises an exception or dies no longer blocks the caller forever. The call raises
  the new `JSSP.exception.TabuSearchWorkerException` with the traceback or the exit code of the worker.
- Tabu search leaves no worker processes behind, also after an error or Ctrl-C.
- The list passed as `initial_solutions` is no longer modified.
- `SolutionFactory.get_shortest_process_time_first_solution` and `get_longest_process_time_first_solution` no longer
  raise `IndexError` on instances with setup times of -1, and their solutions follow the processing time rule for
  every operation.
- `SolutionFactory` respects every setup time of -1, also between tasks of different jobs, instead of raising
  `InfeasibleSolutionException` for a solution it built itself.
- `genetic_algorithm_time` and `genetic_algorithm_iter` no longer run forever if two parents have no child that
  differs from both, e.g. on an instance with only two solutions. The search for a child ends after 100 crossovers or
  when the time is up.
- The maximum in the iteration statistics of tabu search in the benchmark report was the minimum.
- `index.html` of the benchmark report is always UTF-8 and says so. On Windows a title with characters outside the
  code page raised a `UnicodeEncodeError`.
- The benchmark report links to its Excel schedules with relative paths, so the folder can be moved or sent to
  somebody.
- The benchmark report has no empty tabu search section any more if only the genetic algorithm ran with
  `benchmark=True`.
- The benchmark report did not open in the browser if the name of its folder has a `#` or a `%`.
- `Solver.iplot_benchmark_results` showed nothing and raised no error if only one algorithm had run, without
  `benchmark=True`.
- The benchmark report failed with an `IndexError` after a genetic algorithm with `benchmark=True` was interrupted.
- Ctrl-C during tabu search could end in a `TabuSearchWorkerException`, if a worker process reacted before the main
  process.
- On Linux a forked worker process of tabu search stayed behind if the main process ended while it started the
  workers.
- Tabu search never returned for an instance in which no operation can move, such as a single operation or a single
  job on fixed machines.
- A `.fjs` file that starts with a byte order mark, which some editors on Windows write, was refused.
- `Solution` accepted an operation on a machine that cannot run it and counted its run time as -1 minute. It now
  raises `InfeasibleSolutionException`, with the operation and the row in the message.
- `Solution` accepted a list with one operation twice in place of another, and a job, task or machine that does not
  exist (a negative job id could end the interpreter). These raise `InfeasibleSolutionException` now.
- `crossover` of two solutions of different instances raises a `ValueError`. It did not return, or ended the
  interpreter.
- `Solution` accepted operations with another sequence number than their task has, and computed the makespan from it.
  It raises `InfeasibleSolutionException` now. Operations with fewer than four numbers raise a `ValueError`; the
  compiled code read outside of the array.
- Docstrings that were wrong or incomplete, e.g. that `machine_speeds` is `None` for a `.fjs` file, that
  `get_setup_time` and `get_runtime` can return -1, and that the output functions replace another file extension.
- Comparing a `Task` or a `Job` with something else, e.g. `task == None`, raised an `AttributeError`. They are not
  equal now.
- `Heap[i]` in `JSSP.util` raised an `AttributeError` for a min heap.
- `GASelectionEnum.FITNESS_PROPORTIONATE` preferred the solutions with the longer makespan.
- With `TOURNAMENT`, the `selection_size` worst solutions of a population were never parents and stayed in it to the
  end.
- The machine mutation of the genetic algorithm chose some machines of a task more often than others if the number of
  its machines does not divide the number of all machines.
- The genetic algorithm raised a `ValueError` for an instance with a single operation.
- `GASelectionEnum.FITNESS_PROPORTIONATE` could return `None` in place of a solution if the makespans are fractions
  and the random number is within a rounding error of 1.
- Numbers with a small number type of numpy. The genetic algorithm ended at once with a runtime of type `np.float32`
  or `np.float16`, a `neighborhood_size` of type `np.int16` raised an `OverflowError`, and an unsigned
  `population_size` below the size of `population` asked for a huge number of solutions.

## 2.2.0 (2026-12-28)

The first release since 2020. It makes the package installable again on current Python versions.
The search algorithms are unchanged.

### Requirements

- Python 3.11 or newer is required. Python 3.6 to 3.10 are no longer supported.
- Dependencies are declared as minimum versions (numpy 1.26, pandas 2.1, plotly 5.18, jinja2 3.1, XlsxWriter 3.1)
  instead of exact pins.
- `progressbar` is replaced by `progressbar2`.
- Reading `.xlsx` input needs the optional `excel` extra: `pip install "JSSP[excel]"`.

### Fixed

- Memory leak: every candidate solution that was rejected as infeasible leaked about 4 KB.
- After `pip install .`, running a script from the root of the repository imported the uncompiled source folder and
  failed with `No module named 'JSSP.solution._makespan'` (#13). The package now lives under `src/`.
- Calls to APIs that were removed from NumPy (`np.float`), pandas (`Series.iteritems`) and plotly
  (`figure_factory.create_gantt`).
- The default `start_date` of the schedule and Gantt chart functions was fixed when JSSP was imported. It is now the
  day of the call.
- `Data` can no longer be instantiated directly, as documented. Use `SpreadsheetData` or `FJSData`.
- The docstring of `Data.get_setup_time` described its arguments in the wrong order.

### Changed

- Gantt charts are drawn with `plotly.express.timeline`. Machines are listed in numeric order, and job colors are
  distinct and the same on every call.
- Wheels are built for Linux (x86_64, aarch64), macOS (x86_64, arm64) and Windows (amd64) for CPython 3.11 to 3.15.

### Added

- A benchmark against best known solutions on the Brandimarte instances, with the results in the README
  (see `benchmarks/`).
- The documentation and the example notebooks match the current API, and are run in CI.
