# JSSP: guide for AI agents

JSSP is a Python package with Cython extensions that schedules flexible job shops with sequence dependent
setup times, using parallel tabu search and a genetic algorithm. It is maintained by one person.
Read this file before changing anything; `ROADMAP.md` lists work worth doing.

## Working agreement

- **The maintainer merges and releases. You do not.** Never merge a pull request, push to `master`, create or
  push a tag, create or publish a release, or upload to PyPI. Do not post on issues or pull requests in the
  maintainer's name unless they ask for it in the session.
- **Small pull requests, one concern each.** A bug fix, a refactor and a new feature are three pull requests.
- **Say what you verified and what you did not.** "Tests pass on Windows, not run on macOS" is a good sentence.
  Never report a number (a makespan, a speed-up, a test count) that you did not measure in this session.
- **Public names keep working.** To change one, add the new spelling and keep the old one with a `DeprecationWarning`
  and a test (see `src/JSSP/_deprecation.py`). Old names are removed in a major version, when the maintainer decides so.
- **Do not change search behavior as a side effect.** A refactor must leave the algorithms' results alone; a
  change that is meant to affect results follows "Changing the algorithms" below.

## Setup

```bash
pip install -e ".[dev]"     # needs a C compiler (MSVC Build Tools on Windows)
```

The editable install compiles the four `.pyx` files in place. **It does not recompile them when they change:**
after editing a `.pyx` or `.pxd` file run `pip install -e .` again, otherwise you are testing the old binary.

## Commands

| What | Command | Time |
|---|---|---|
| Lint | `ruff check .` | seconds |
| Format | `ruff format .` (CI runs it with `--check`) | seconds |
| Types | `mypy` | seconds |
| Unit tests | `pytest -n 3 tests/unit` | about a minute |
| Functional tests | `pytest -n 3 tests/functional` | 1 to 3 minutes |
| Coverage, `.pyx` files included | `JSSP_LINETRACE=1 pip install -e ".[coverage]"`, then `coverage erase`, `coverage run -m pytest -n 3`, `python tools/combine_coverage.py`, `coverage report` (or `html`). Afterwards `pip install -e .` makes the extensions fast again | about 10 minutes |
| README and docs examples | `python tools/check_examples.py --readme --docs` | about 5 minutes |
| Notebooks | `python tools/check_examples.py --notebooks` | about 8 minutes |
| Docs build | `python -m sphinx -b html -W --keep-going docs docs/_build/html` | seconds |
| Benchmark, quick look | `python benchmarks/run_benchmark.py --instances Mk01 --runs 1 --output example_output/quick.json` | about a minute |
| Published results still consistent | `python benchmarks/run_benchmark.py --verify-only` and `python benchmarks/make_report.py --check` | seconds |

The tests run in random order (pytest-randomly) and, with `-n`, in parallel (pytest-xdist). Use at most `-n 3` or
`-n 4`: the tabu search tests start up to four processes each. pytest-randomly prints its seed at the top of the
output, and `pytest --randomly-seed=<that seed> <the test>` repeats the order. It also reseeds `random` and
`numpy.random` for every test, but JSSP does not use them: a search or a `SolutionFactory` without a `seed` takes
entropy from the operating system, so such a test does not repeat exactly. A test that needs the same random solutions
or the same search every time passes `seed=` (see "Randomness is explicit" below). `-p no:randomly` restores the order
in the files.

CI (`.github/workflows/ci.yml`, `wheels.yml`) runs all of this on Linux, macOS and Windows for Python 3.11 to 3.15,
plus once with the oldest dependency versions `pyproject.toml` allows, and builds and tests wheels.

## Layout

```
src/JSSP/
  __init__.py                imports the public classes when they are used, because `jssp --help` runs this file too
  _cli.py, __main__.py       the command `jssp` (`python -m JSSP`), a thin layer over the public API
  data.py                    instance data: SpreadsheetData (csv/xlsx, with setup times), FJSData (.fjs files)
  _rng.pyx, _rng.pxd         Rng, the random number generator of a search; the .pxd has the C helpers for the other .pyx files
  _types.py                  names for types that several modules use in their signatures, e.g. Seed
  *.pyi                      signatures of the compiled modules for mypy, which cannot read .pyx files
  py.typed                   empty, tells the type checkers of other projects that JSSP has annotations
  solver.py                  Solver, the public entry point: tabu_search_*, genetic_algorithm_*, benchmark output
  solution/solution.py       Solution: an operation list plus its makespan; schedule and Gantt chart methods
  solution/_makespan.pyx     makespan evaluation and feasibility check; the hot path of the genetic algorithm
  solution/factory.py        random, shortest- and longest-processing-time initial solutions
  solution/_schedule_creator.py   Excel schedule and plotly Gantt chart
  tabu_search/ts.py          TabuSearchAgent (one search): parameters, stopping, results; Solver runs several in worker processes
  tabu_search/_workers.py    starts the worker processes and collects their results or failures
  tabu_search/_critical_path.pyx   the search itself: moves operations of a critical path, runs without the GIL
  genetic_algorithm/ga.py    GeneticAlgorithmAgent and the selection methods
  genetic_algorithm/_ga_helpers.pyx    crossover, mutation, and which child competes with which parent
  benchmark_plotter.py, templates/     html report for runs made with benchmark=True
tests/conftest.py            fixtures that all tests share: the csv instance and a solution factory for it
tests/util.py                paths and the lists of .fjs instances to parametrize with
tests/schedule_checker.py    independent checker for solutions, excel schedules and gantt charts, does not use JSSP
tests/made_up_instances.py   writes small csv instances for tests of unusual cases, also random ones with forbidden pairs
tests/unit, tests/functional
data/setup_times_example     the csv instance with setup times that most tests use
data/fjs_data                public flexible job shop instances (Brandimarte, Hurink, Barnes, Dauzere)
examples/                    notebooks, committed without outputs
docs/                        Sphinx sources; docs/api/*.rst is generated by `make buildapi`
benchmarks/                  run_benchmark.py, make_report.py, best_known.json, results/
tools/make_docs_output.py    makes the example output in docs/_static: Gantt chart image, Excel schedule, benchmark report
tools/check_examples.py      runs the scripts, `jssp` commands and notebooks of README, docs and examples against the installed package
```

## Things that will bite you

- **Solution encoding.** A solution is a 2-D array with one row per operation, `[job, task, sequence, machine]`,
  and the row order is the scheduling order. It must be `dtype=np.intc` and C-contiguous, because the Cython
  code takes typed memoryviews. Tasks of a job with a lower sequence number must come first.
  A `Solution` keeps a read-only copy of the array and is compared and hashed by it: to change a schedule, copy
  `operation_2d_array` and make a new `Solution`. An array that is read-only already and not a view is not copied.
- **Setup-time matrix orientation.** Row = the job-task being scheduled, column = the job-task that ran on the
  machine before it. `-1` means "not allowed", and makes a solution infeasible.
- **Worker processes.** Tabu search runs in `multiprocessing` workers. They are started with spawn or forkserver
  on Windows, on macOS and, from Python 3.14, on Linux. Any script that calls tabu search needs
  `if __name__ == "__main__":`, and everything handed to a worker has to be picklable.
  Where they are forked (Linux before 3.14), Python 3.12 and 3.13 print a `DeprecationWarning` about `fork()` in a
  multi-threaded process when the tests run with `-n`: pytest-xdist keeps a thread of its own in every worker.
- **Randomness is explicit.** Nothing in `src/JSSP` may use the module-level `random` or `numpy.random` functions.
  Every random choice draws from an `Rng` (`_rng.pyx`) that is made from the `seed` parameter of the `Solver` method,
  agent or `SolutionFactory` and handed down, in Python and in Cython. The same seed and the same number of iterations
  give the same solution on every platform, start method and numpy version, tabu search included: each worker gets a
  child seed of its own. `tests/unit/test_seed.py` pins such results. If you change which random numbers are drawn or
  in which order, the pinned values change; say so in the pull request, and never draw from anything else "just here".
  What does not repeat: a search that stops after a time. A search that is bounded by iterations must never look at
  the clock, with or without a seed.
  A test must not assert on an outcome that is only *likely*: pass a seed, or build the case deterministically
  (see the `infeasible_operations` fixture; the test that uses it used to fail about once in 200 runs).
- **Tabu search has a model of its own.** `_critical_path.pyx` keeps a solution as machine sequences with heads and
  tails and never calls `_makespan.pyx`, but every solution it returns becomes a `Solution`, whose makespan
  `_makespan.pyx` computes. The two must stay the same model: setup times, `-1`, tasks that share a sequence number.
  `forward()` adds up the end of an operation in the order of `compute_machine_makespans` on purpose, so that both
  get the same double; `tests/unit/test_critical_path_search.py` compares them after every move, and the neighborhood
  with brute force. A change to one of the two files needs the other one looked at.
- **The search loop holds no GIL and cannot be interrupted from inside.** `TabuSearchAgent` calls it for a few
  milliseconds of iterations at a time; the result must not depend on how the iterations are split. A loop that
  does not end hangs the process, so a test of a new edge case belongs in
  `tests/unit/test_tabu_search_special_instances.py`, where the search runs in another process with a time limit.
- **Tests must not depend on each other.** They run in random order and in parallel. Write files only below
  `tmp_path` (pytest deletes it unless the test fails), do not modify the shared `csv_data` fixture (it is compared
  with the files at the end of the session), and never choose parameters at random: all pytest-xdist workers have to
  collect the same tests.
- **A result that exists is not a result that is right.** A test that runs a search or writes a schedule checks what
  comes out with `tests/schedule_checker.py`. It reads the instance files itself and rebuilds the schedule with
  `rebuild_schedule` from `benchmarks/run_benchmark.py`, including setup times and shared sequence numbers. Do not
  import JSSP in it or take values from `solution.data`, else a mistake in the package is on both sides.
- **Do not make slow tests fast by asserting less.** The functional tests and notebooks run real, time-boxed
  searches on purpose.
- **Generated text.** The block between `<!-- benchmark:start -->` and `<!-- benchmark:end -->` in `README.md`
  and all of `benchmarks/results/brandimarte.md` are written by `benchmarks/make_report.py`. Edit the script or
  re-run it; CI fails if they drift from `benchmarks/results/brandimarte.json`.
- **Users see the annotations.** mypy checks `src/JSSP` in strict mode, and because of `py.typed` the type checkers of
  other projects use the annotations too. They say what the code really takes and returns: ids that come from a matrix
  are numpy integers, for which `_types.py` has `AnyInt`. Use `int()` or `float()` before you calculate with such a
  parameter, because the result has the type of numpy too: a time plus a `np.float32` is wrong by up to a minute.
  mypy does not find a parameter whose type is too narrow, only the caller does. So every way to call the public API
  that has to work is also in `tests/unit/test_typed_calls.py`, which mypy checks and pytest runs; add a new parameter
  there.
  The signature has the types, so the docstring does not repeat them in `:type:` lines; Sphinx shows both together.
  Annotate an attribute in `__init__` if a parameter has the same name: from the body of the class Sphinx would take its
  type for the parameter. After a change of a `.pyx` signature change the `.pyi` file next to it.
  mypy checks for the Python version that it runs with, and CI uses 3.11.
- **Notebooks carry no outputs.** Clear them before committing.
- **Windows and macOS are first-class.** No file names that differ only in case, no POSIX-only calls.
- **The command line is a thin layer.** `_cli.py` passes on what the user set and leaves the rest to the defaults of
  `Solver`, so do not repeat a default there. It imports whatever needs numpy, pandas or plotly inside of functions, so
  that `jssp --help` is fast; a test checks this. The docs page runs `--help` when it is built. After a change of the entry
  point in `pyproject.toml` run `pip install -e .` again.
- **Dependencies have lower bounds only**, and CI tests those bounds. If you start using an API that is newer
  than a declared bound, raise the bound in `pyproject.toml` in the same pull request.
- **The version** is written in `pyproject.toml` and in `README.md`, and each release has a section in
  `CHANGELOG.md`. Bumping it is part of a release, which is the maintainer's call.

## Changing the algorithms

An improvement to solution quality or speed is a claim, and it needs evidence a reviewer can check.

1. Measure before you change anything: `python benchmarks/run_benchmark.py --output before.json`
   (use `--instances` and `--runs` to keep it short while iterating, but compare like with like).
2. Make the change, rebuild (`pip install -e .`), and run the same command with `--output after.json`.
3. Compare best and mean makespan per instance and the seconds per run. The algorithms are randomized, so a
   difference on one instance or within the spread of five runs is not a result. Report all instances you ran,
   including the ones that got worse. The benchmark passes a seed per run, so a change that is meant to leave the
   search alone (a refactor, a speed-up) can be checked exactly: the makespans of every run must be identical.
4. `run_benchmark.py` refuses to record a schedule that its independent checker cannot reproduce. If that
   check fails after your change, the change is wrong, not the checker. Do not weaken `verify_schedule`
   and `rebuild_schedule`, the test suite relies on them too.
5. The published numbers in `benchmarks/results/` change only through a full run of `run_benchmark.py`
   followed by `make_report.py`, in a pull request that says so. Never edit the results by hand. If you change
   the benchmark's parameters, say that the new numbers are not comparable with the old ones.

## Definition of done

- `ruff check .`, `ruff format --check .`, `mypy` and both test folders pass locally.
- If you touched `README.md`, `docs/`, `examples/` or a public signature: `tools/check_examples.py` and the
  docs build pass.
- New behavior comes with a test that fails without the change. A bug fix comes with a test that reproduces
  the bug.
- A change that users of the package can notice adds a line to `CHANGELOG.md`, under an `Unreleased` heading at
  the top (create the heading if it is not there).
- The pull request description says what changed, why, how it was verified, and what was not verified.
