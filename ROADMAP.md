# Roadmap

Known weaknesses and worthwhile improvements, written so that each item can be picked up as one small pull
request. `CLAUDE.md` has the rules for working in this repository; read it first.

Every item says how to tell that it is done. "Evidence" is what was observed when the item was written
(December 2026); re-check it before starting, the code may have moved on.

## 1. Bugs

### 1.1 Working-hours schedules ignore the working hours
`Solution.get_operation_list_for_machine(..., continuous=False)` is meant to keep operations between
`start_time` and `end_time` and move to the next day otherwise. It calls `datetime.replace(...)` and throws the
result away, so the reset to the start of the next day never happens.
- Evidence: for a random solution of `data/given_data` with an 08:00 to 20:00 day, 125 of 222 operations started
  or ended outside those hours.
- Affects `create_schedule_xlsx_file`, `create_gantt_chart_html_file` and `iplot_gantt_chart` whenever
  `continuous=False`, which is their default.
- Decide first what should happen to an operation longer than one working day, and write that down in the docstring.
- Done when: a test asserts that no operation starts or ends outside the working hours (for operations that fit
  in a day), and it fails on the current code.

### 1.2 `Data.convert_fjs_to_csv` loses processing times
The converter writes one `Pieces` value per task (the time on the first listed machine) and gives every machine
speed 1, so every machine ends up with the same processing time for a task.
- Evidence: converting `Brandimarte_Mk01.fjs` and reading the csv files back changes 52 of the 115 real
  task-machine processing times. `tests/unit_tests/test_data.py` has a TODO that skips exactly this comparison.
- The csv format (pieces divided by machine speed) cannot represent arbitrary per-machine times. Either make the
  converter refuse instances it cannot represent, or extend the csv format. Do not silently produce a different instance.
- Done when: the commented-out `assert_array_equal` on `task_processing_times_matrix` in `test_data.py` is enabled
  and passes, or the converter raises a clear error for such instances and a test covers that.

### 1.3 `GASelectionEnum` has no members
Functions assigned in an `Enum` body are methods, not members. `list(GASelectionEnum)` is empty and
`GASelectionEnum.TOURNAMENT` is a plain function. Everything works only because the code calls it as a function.
- Done when: the three selection methods are real enum members (or the enum is replaced by something honest),
  `Solver` still accepts `GASelectionEnum.TOURNAMENT` and friends, and a test checks membership.

### 1.4 Unsorted input fails with an unhelpful error
`SpreadsheetData` needs the job-task rows sorted by (job, task) and job ids that start at 0 without gaps. Anything
else ends in an `IndexError` deep inside, or worse, in silently wrong data.
- Evidence: shuffling the rows of `jobTasks.csv` raises `IndexError: list index out of range`.
- Done when: bad input raises a `ValueError` that names the problem, or the rows are sorted on load, with tests.

### 1.5 Progress bar and time limits given as floats
`_run_progress_bar` does `range(seconds)`, so `tabu_search_time(1.5, progress_bar=True)` and a `timedelta` runtime
crash the progress bar process. That process is also never joined.
- Done when: float and `timedelta` runtimes work with `progress_bar=True`, covered by a test.

### 1.6 A crashed tabu search worker hangs the caller
`Solver._tabu_search` waits on `child_results_queue.get()` with no timeout and never joins its processes. If a
worker dies, the call blocks forever.
- Done when: a worker failure surfaces as an exception in the parent, with a test that kills or breaks a worker.

## 2. Algorithms

The benchmark in the README is the baseline. Follow "Changing the algorithms" in `CLAUDE.md` for every item here.

### 2.1 Reproducible runs
There is no way to seed a run. Both algorithms use the global `random` and `numpy.random` state, and tabu search
workers seed themselves. Results cannot be reproduced and tests cannot pin behavior.
- Add a `seed` parameter to the `Solver` methods and thread explicit generators through the agents, the factory
  and the Cython helpers; give each tabu search worker its own child seed.
- Done when: two runs with the same seed and the same iteration budget return the same solution, on spawn and on
  forkserver start methods, and a test asserts it. This unblocks most other algorithm work.

### 2.2 Neighborhood quality
Tabu search samples random "move one operation, maybe change its machine" neighbors and evaluates the full
makespan of each. Methods from the literature restrict moves to operations on a critical path, because moving
anything else cannot shorten the schedule.
- Done when: the benchmark shows a lower average gap at the same iteration budget, across all ten instances, with
  before and after results in the pull request.

### 2.3 Speed of the hot path
"Cython for speed" is only partly true. Each neighbor allocates through `np.copy`, `np.delete` and `np.insert`,
draws from `np.random` through the Python API, and constructs a Python `Solution`. `_makespan.pyx` is typed, but
is called once per candidate with a fresh allocation of its work arrays.
- Profile first (`cProfile` for the Python side, `cython -a` for the yellow lines), then fix what the profile shows.
- Done when: iterations per second at fixed parameters go up measurably on at least three instances, results at a
  fixed seed are unchanged (needs 2.1), and the numbers are in the pull request.

### 2.4 What "parallel" means
The tabu search processes never communicate; it is a multi-start search, one start per process. Sharing the best
solution between workers, or restarting stragglers from it, would make it a cooperative search.
- Done when: benchmark evidence as in 2.2. If it does not help, say so and close the item.

### 2.5 Genetic algorithm
In the benchmark the genetic algorithm keeps up with tabu search on the smaller instances and falls well behind
on the largest ones (Mk08 to Mk10). It rebuilds the population with repeated `not in` list scans, which compare
whole arrays.
- Done when: benchmark evidence as in 2.2, or a measured speed-up with unchanged results at a fixed seed.

## 3. Interface and output

### 3.1 Return figures, not only files
`Solution.create_gantt_chart_html_file` writes a file and `iplot_gantt_chart` shows one. A public method that
returns the plotly figure (the private `make_gantt_chart_figure` already builds it) lets users restyle or export it.
- Done when: the method exists, is documented and tested, and the benchmark report uses it instead of the private one.

### 3.2 Gantt chart readability
Job colors are evenly spaced hues, which stops being readable beyond roughly a dozen jobs, and bars are not
labeled. Options: label bars with job and task where they are wide enough, show details on hover, optionally
highlight one job.
- Done when: a chart of `data/given_data` (50 jobs) is readable at README size; include before and after images.

### 3.3 Command line interface
Solving an instance needs a Python script with a `__main__` guard. A small `jssp` command
(`jssp solve instance.fjs --tabu-search --time 30 --gantt out.html`) would make the package usable in one line.
- Done when: the command is installed by `pip install`, documented in the README, and covered by a test that
  runs it on a small instance.

### 3.4 Smaller html output
Every html file written by JSSP embeds all of plotly.js (about 4.7 MB). Offer loading it from a CDN.
- Done when: a parameter controls it, the default keeps today's self-contained behavior, and a test checks the size.

### 3.5 API conventions
Java-style getters (`get_job_id()`), `UserWarning` raised as an exception, a `benchmark=True` flag that changes
what the agents record, `Solution` defines `__eq__` but not `__hash__` (so it cannot be put in a set, hence the
hand-written `_SolutionSet`), and no type hints anywhere.
- Changing public names is a breaking change: add the new spelling, keep the old one working with a
  `DeprecationWarning`, and bump the major version only when the maintainer decides to remove the old names.
- Done when (per pull request): one convention fixed, old spelling still works, tests for both.

## 4. Code and test quality

### 4.1 Tests that check more than "it ran"
Most functional tests assert that a result is not `None` and that a file exists. There is no test that a schedule
written to Excel or drawn in a Gantt chart matches the solution it came from, which is how 1.1 survived.
- Done when: the independent checker idea from `benchmarks/run_benchmark.py` (`verify_schedule`) is used in the
  test suite to validate solver output, including with setup times.

### 4.2 Test isolation
`tests/util.py` creates one temporary directory at import and several test classes delete it in `tearDown`. The
tests pass in order but cannot run in parallel and can interfere with each other. Shared data is loaded at import.
- Done when: tests use pytest's `tmp_path` and fixtures, and pass in parallel (`pytest-xdist`) and in random order.

### 4.3 Type hints and static checking
No annotations. Add them module by module, starting with `data.py` and `solver.py`, and add a type-check job to CI
once the package passes.
- Done when: the chosen checker runs clean in CI on the annotated modules.

### 4.4 Coverage
Coverage is not measured, and the Cython code would not be counted by default.
- Done when: CI reports coverage including the `.pyx` files (Cython line tracing in a dedicated job), and the
  number is in the README.

### 4.5 Formatting and line length
`ruff` checks correctness rules only. Line length (E501) is off and no formatter runs.
- One pull request that applies `ruff format` and nothing else, so the diff is reviewable as "formatting only".
  Add the commit to a `.git-blame-ignore-revs` file.

## 5. Documentation

### 5.1 Explain the method
The docs describe the problem and the API, not the algorithms: how a neighbor is generated, what the tabu list
holds, how crossover keeps a child feasible, what the reset threshold does. Add a "How it works" page with
references to the literature the methods come from.
- Done when: the page exists, every statement matches the code, and it is linked from the README.

### 5.2 Regenerate the example output
`docs/_static` holds 22 MB of html output generated in 2020 by a plotting function that no longer exists.
Replace it with static images or small CDN-backed html (needs 3.4) generated by a script.
- Done when: the docs show current output, the script that makes it is in the repository, and the old files are gone.

### 5.3 Docstrings
Docstrings repeat every parameter three times across public and private functions, and some are wrong. Once type
hints exist (4.3), the `:type:` lines can go.

## 6. Project

These need the maintainer's decision; do not start them unasked.

- **Release.** The version is still 2.1.0 although Python older than 3.11 is no longer supported. A release needs a
  version bump, a changelog, and a decision on whether to publish to PyPI (no package named `JSSP` exists there as of
  December 2026, but it is not a conventional lowercase package name).
- **`Development Status :: 5 - Production/Stable`** in `pyproject.toml` overstates things while section 1 is open.
- **Wheels for free-threaded Python** are skipped because the extensions have not been reviewed for it.
- **The `develop` branch** holds one unmerged commit from March 2021 (moving `_SolutionSet` to `util.py`).
  Merge it, redo it, or delete the branch.
- **CI cost.** Every pull request runs about 45 jobs. The notebook job and the wheel matrix could run only on
  `master` if that becomes a nuisance.
