# Changelog

Notable changes to JSSP. Versions follow [Semantic Versioning](https://semver.org/).

## 2.3.0 (2026-12-29)

Tabu search is a new algorithm and the genetic algorithm is reworked. Both find better schedules in a fraction of the
time. Searches with a fixed number of iterations can be repeated with a seed, and there is a command line. Schedules
within working hours, converted `.fjs` files and the progress bar, which were wrong or broken, are fixed.

In the benchmark in the README, with the same number of iterations as before, the average gap of the best of five runs to
the best known makespans of Mk01 to Mk10 is 2.9 % instead of 9.0 % for tabu search, and 5.6 % instead of 12.8 %
for the genetic algorithm. A run takes a few seconds instead of 13 to 40.

### Upgrading from 2.2.0

No public class, function or parameter was removed, and old names give a `DeprecationWarning`. These changes can still
affect your code:

- **Parameters of tabu search have another meaning.** `tabu_list_size` is the number of iterations for which an operation
  may not be put back on a machine that it left; its default is 20 instead of 50. `neighborhood_size` is the most
  evaluations per iteration. `reset_threshold` is the number of iterations without a new best solution after which moves
  stay tabu longer. `probability_change_machine` is the probability that another machine of an operation is looked at.
  `neighborhood_wait` has no effect. Parameters that were tuned for 2.2.0 should be tried again.
- **The genetic algorithm needs about 1000 generations or more**, which take a few seconds. With 100 generations its
  schedules are about 10 % longer than those of the old algorithm with 100. With setup times it can need more: on
  `data/setup_times_example` it takes about 3000 to be as good as the old one with 1000, in a fifth of the time. The
  default selection method is `GASelectionEnum.RANDOM` instead of `TOURNAMENT`.
- **Schedules and Gantt charts have other times** unless you make them with `continuous=True`, because the working hours
  were wrong in 2.2.0. Make them again.
- `TabuSearchAgent.all_solutions` has the best solution first. It was the last one before.
- **Wrong input is refused.** `SpreadsheetData`, `FJSData` and `Data.convert_fjs_to_csv` raise a `ValueError` that names the
  file or table and the row. This includes input that was read as another instance before: numbers cut to integers, a
  machine that is listed twice, a machine number 0 in a `.fjs` file. Some input that 2.2.0 could read is refused too: rows
  of several jobs that are interleaved (sort them by job and task) and setup times below -1 (write -1 instead).
- **Search parameters that are out of range raise a `ValueError`** that names them. Sizes have to be whole numbers, so
  `neighborhood_size=250.0` is refused too.
- **`Solution` checks its operations.** It raises `InfeasibleSolutionException` for an operation on a machine that cannot
  run it, for repeated or unknown operations and for wrong sequence numbers. `Solution.operation_2d_array` is a read-only
  copy: copy it and make a new `Solution` instead of changing it in place.
- **Files converted with `Data.convert_fjs_to_csv` have to be converted again** if the processing time of a task depends on
  the machine. All machines got the same time, so the csv files describe another instance. New files have the times in the
  column `Processing_Times` and nothing in `Pieces`, so 2.2.0 cannot read them.
- `random.seed()` and `numpy.random.seed()` no longer influence JSSP. Use the parameter `seed`.
- `GASelectionEnum` can no longer be subclassed. Pass your own function as the selection method instead.
- In a clone of the repository `data/given_data` is `data/setup_times_example` now, the notebooks have other names, and the
  tests are in `tests/unit` and `tests/functional`.

### Added

- The command `jssp`, also `python -m JSSP`. `jssp solve instance.fjs --time 30 --gantt out.html` solves a `.fjs` file or a
  folder with csv files and can write a Gantt chart, an Excel file and a JSON file. `jssp convert` makes csv files of a
  `.fjs` file.
- `seed` parameter for the searches of `Solver`, for `TabuSearchAgent`, `GeneticAlgorithmAgent` and `SolutionFactory`. The
  same seed, parameters and number of iterations return the same solution on every platform, but another version of JSSP
  may return another one. Searches that run for a certain time cannot be repeated exactly. `Solver.seed` has the seed of
  the last search, also if you did not pass one.
- `Solution.create_gantt_chart_figure` returns the Gantt chart as a plotly figure, to restyle it or to export it as an image,
  which needs the package kaleido.
- `highlight_jobs`, a parameter of the Gantt chart functions: only the jobs in this list are drawn in color, the others are
  gray.
- `include_plotlyjs`, a parameter of `Solution.create_gantt_chart_html_file` and `Solver.output_benchmark_results` for smaller
  html files. `'cdn'` loads plotly.js (about 4.7 MB) from the internet, `'directory'` from one file next to the html files. The
  default still writes files that need nothing else.
- `jobTasks.csv` can have an optional column `Processing_Times` with the minutes on each usable machine, for processing
  times that do not follow from pieces and run speeds. It is used instead of `Pieces`.
- `Task` has the properties `job_id`, `task_id`, `sequence`, `usable_machines`, `pieces` and `processing_times`. `Job` has
  `job_id`, `tasks`, `number_of_tasks` and `max_sequence`, of which only the last one can be assigned.
- `Solution` has a hash that agrees with `==`, so solutions can be put in a set and used as keys of a dict.
- New exceptions in `JSSP.exception`: `UnsupportedFileTypeException` (a `ValueError`) for an input file that is neither .csv
  nor .xlsx, `NoBenchmarkResultsException` (a `RuntimeError`) if no search ran with `benchmark=True`, and
  `TabuSearchWorkerException` if a worker process failed. The first two are still a `UserWarning`, which was raised before.
- `GeneticAlgorithmAgent.start` takes an optional `callback` that is called once per pair of parents.
- Type hints for all of JSSP. The file `py.typed` makes the type checkers of other projects use them.
- The page "How It Works" in the docs explains how a schedule is encoded, how both algorithms work, what their parameters
  do, and which parts come from the literature.

### Changed

Algorithms

- Tabu search moves operations of a critical path and values a move from the longest paths before and after it, instead
  of building the schedules of random neighbors.
- In the genetic algorithm a child competes with the parent it is more similar to (deterministic crowding), which keeps the
  population diverse. Every solution is a parent once per generation (one is left over if their number is odd), so the
  selection method decides who is paired with whom. `mutation_probability` is the probability of each of two mutations:
  another machine for an operation, and (new) another place in the schedule. A generation takes about a fifteenth of the
  time.
- `TabuSearchAgent.all_solutions` has the best different schedules that the search has seen. It was filled up with copies of
  the initial solution, and can now have fewer than `num_solutions_to_find` entries.
- The searches of `tabu_search_time` stop within a few milliseconds of the runtime. The time to start the worker processes is
  not part of it, as before.
- The searches make their random initial solutions themselves and do not use `Solver.solution_factory` any more.
- `Solver.ts_agent_list` is in the order of the initial solutions instead of the order in which the workers finished.
- `SolutionFactory` raises an `InfeasibleSolutionException` with a message if it finds no feasible solution in 100 attempts.
  It used to give up after one attempt without a message, or to end in a `RecursionError`.

Output

- The bars of Gantt charts are labeled with the job and task where they are wide enough. The charts have eight colors that can
  be told apart with a color vision deficiency, a row for every machine, and a height that follows the number of machines.
  With more than eight jobs some share a color, and the legend does not list the jobs.
- The plots of tabu search in the benchmark report have a line per search that can be followed. `neighborhood_size_v_iter` of an
  agent has the evaluations per iteration, and `tabu_size_v_iter` the number of moves that are tabu. These and
  `seed_solution_makespan_v_iter` are numpy arrays instead of lists.
- `verbose=True` also prints the seed, and the name of the selection method, e.g. `RANDOM`.
- With `continuous=False`, the default, an operation that is longer than a working day starts at the beginning of a day and
  runs through. An `end_time` before `start_time` is a shift over midnight, an equal one means around the clock.
  `Operation.wait` includes the nights.
- The progress bar is drawn by the process that calls the solver, so in a notebook it appears in the output of the cell.
- `import JSSP` alone is much faster, because pandas and plotly are imported when you use a class of JSSP for the first time.
  `from JSSP import Solver` takes about as long as before.

Benchmark

- The reference values are those of FJSPLib, as of December 2026. The best known makespans of Mk06 and Mk10 are lower than in
  2.2.0, and the gaps of 2.2.0 above are recomputed with the new ones.
- The genetic algorithm runs with its new default selection method instead of tournaments of 5.

### Deprecated

- The getters of `Task` and `Job`, e.g. `get_job_id()`, and `Job.set_max_sequence()`: use the properties. `Job.get_task` and
  `Data.get_job` are not deprecated. Overriding a getter in a subclass still works and is deprecated too.
- `neighborhood_wait` of `Solver.tabu_search_time`, `Solver.tabu_search_iter` and `TabuSearchAgent`. It has no effect, and an
  agent no longer has it as an attribute.

### Fixed

Schedules and files

- Schedules and Gantt charts made with `continuous=False`, the default, did not keep to `start_time` and `end_time`, and an
  operation that was moved to the next day lost its setup time. Operations are now kept within the working hours, except
  those longer than a working day, and the later tasks of a job wait for an operation that moved.
- `Data.convert_fjs_to_csv` gave every machine of a task the same processing time, see above.
- A list in `Usable_Machines` without its square brackets was read without its first and last character. It is refused now.
- `.fjs` files whose first line has only the number of jobs and machines, and files that start with a byte order mark, can
  be read.

Searches

- A tabu search worker process that raised an exception or died blocked the caller forever, for example in a script without
  `if __name__ == '__main__':` on Windows. The call raises a `TabuSearchWorkerException` now.
- Tabu search leaves no worker processes behind, also after an error or Ctrl-C.
- Tabu search never returned for some very small instances, such as a single job whose tasks run one after the other, or two
  jobs with one task each.
- The genetic algorithm could run forever if two parents have no child that differs from both, or if the runtime is nan. It
  failed with an `UnboundLocalError` if the time was up early, and with a `ValueError` for an instance with a single
  operation.
- `GASelectionEnum` had no members. `TOURNAMENT`, `FITNESS_PROPORTIONATE` and `RANDOM` are real members now that can be
  iterated, looked up by name and pickled.
- `GASelectionEnum.FITNESS_PROPORTIONATE` preferred the solutions with the longer makespan, and could return `None`.
- With `TOURNAMENT`, the worst `selection_size - 1` solutions of a population were never parents.
- The machine mutation chose some machines of a task more often than others.
- `SolutionFactory` respects every setup time of -1. It raised an `InfeasibleSolutionException` for solutions that it had
  built itself. Its solutions by processing time follow the rule for every operation, and the methods for them no longer
  raise an `IndexError` for spreadsheet data.
- Runtimes and other numbers with a small number type of numpy, e.g. `np.float32`, work. A search with such a runtime ended at
  once or up to a minute too late.
- The list passed as `initial_solutions` is no longer modified.

Progress bar and benchmark report

- `progress_bar=True` works with runtimes given as floats, as `timedelta`, below one second and zero. The bar follows the
  clock and ends together with the search.
- The benchmark report showed the minimum number of iterations as the maximum. It failed on Windows if the title had
  characters outside the code page, linked to its Excel files with absolute paths, and had an empty section for a tabu
  search that ran without `benchmark=True`.
- `Solver.iplot_benchmark_results` showed nothing and raised no error if only one algorithm had run, without
  `benchmark=True`. It raises a `NoBenchmarkResultsException` now.

Other

- Comparing a `Solution`, a `Task` or a `Job` with something else, e.g. `task == None`, raised an `AttributeError`.
- Wrong operations in a `Solution` could end the interpreter, read outside of an array or give a wrong makespan. A machine that
  cannot run the operation counted as a run time of -1 minute.
- `Heap[i]` in `JSSP.util` raised an `AttributeError` for a min heap.
- Docstrings that were wrong or incomplete.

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
