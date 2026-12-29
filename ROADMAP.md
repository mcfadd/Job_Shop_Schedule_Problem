# Roadmap

Known weaknesses and worthwhile improvements, written so that each item can be picked up as one small pull
request. `CLAUDE.md` has the rules for working in this repository; read it first.

Every item says how to tell that it is done. "Evidence" is what was observed when the item was written
(December 2026); re-check it before starting, the code may have moved on.
Finished items are removed. The numbers of the others stay the same, because items refer to each other.

## 1. Bugs

None known.

## 2. Algorithms

The benchmark in the README is the baseline. Follow "Changing the algorithms" in `CLAUDE.md` for every item here.

### 2.6 More benchmark instances
The benchmark has ten instances, all without setup times, although setup times are what JSSP is made for. Candidates,
as looked up in December 2026 (nothing was downloaded, so check formats and terms again):

| Set | Instances | Why | To clear up first |
|---|---|---|---|
| SDST-HUdata (Oddi, Rasconi, Cesta, Smith 2011) | 20, with setup times | The set that the literature compares on. It is reported to be Hurink la01 to la20 with a setup time that follows from the two jobs, so it can probably be computed from `data/fjs_data`. Best known values: González, Vela, Varela (2013), table 1. | Whether the first operation on a machine has a setup, which JSSP does not have. Reproduce the makespan of a published schedule first. |
| Hurink, Barnes, Dauzère-Pérès and Paulli | in `data/fjs_data` already | Only best known values are missing. [FJSPLib](https://scheduleopt.github.io/benchmarks/fjsplib) has them. | Its files are under CC BY-SA 4.0. |
| Mk11 to Mk15 | 5, 30 jobs | The larger half of the set the benchmark uses. In [SchedulingLab/fjsp-instances](https://github.com/SchedulingLab/fjsp-instances) (MIT). | |
| Behnke, Geiger (2012) | 60, up to 100 jobs and 60 machines | Size. Also in SchedulingLab/fjsp-instances. | |
| Fattahi with setup times | 20, small | Setup times. | They have one setup matrix for each machine, JSSP has one for all machines. |

- Done when: `run_benchmark.py` can run at least one set with setup times, `best_known.json` has a source for every
  value, and the report shows the new set.

### 2.7 More algorithms
Each of these is an item of its own. A new algorithm is worth keeping if it beats the ones that are there on some kind
of instance or budget, or if it says something that they cannot.
- **Tabu search inside the genetic algorithm** (a memetic algorithm): a short tabu search improves every child.
  González, Vela and Varela (2013) report it for flexible job shops with setup times, and both parts exist here.
- **Constraint programming** with an external solver such as OR-Tools CP-SAT as an optional extra. It gives lower
  bounds and can prove that a schedule is optimal, which no search in this package can.
- **Simulated annealing or iterated greedy** on the moves of the tabu search, as simple algorithms to compare with.
- Done when: it is a method of `Solver` like the others (time or iterations, seed, benchmark report, command line),
  its schedules pass the independent checker, and the pull request has benchmark evidence against both algorithms.

## 4. Code and test quality

### 4.3 Type hints and static checking
mypy runs in CI in strict mode, but not for `solver.py`, `tabu_search/` and `genetic_algorithm/`, which have no
annotations yet. `[tool.mypy]` in `pyproject.toml` has the list and says what to do when it is empty. The type checkers of
other projects use our annotations only then, because the file `py.typed` is missing until `Solver` has some.
- Done when: the list is gone and `src/JSSP/py.typed` is there.

## 5. Documentation

### 5.1 Explain the method
The docs describe the problem and the API, not the algorithms: how a neighbor is generated, what the tabu list
holds, how crossover keeps a child feasible, what the reset threshold does. Add a "How it works" page with
references to the literature the methods come from.
- Done when: the page exists, every statement matches the code, and it is linked from the README.

### 5.3 Docstrings
The `:type:` lines repeat the signature. They are gone where there are type hints, and can go in the modules that 4.3
names together with that item.

## 6. Project

These need the maintainer's decision; do not start them unasked.

- **PyPI.** Releases are published on GitHub only. Whether to publish to PyPI is undecided (no package named `JSSP`
  exists there as of December 2026, but it is not a conventional lowercase package name).
- **`Development Status :: 5 - Production/Stable`** in `pyproject.toml` was an overstatement while section 1 listed bugs.
  Whether it is right now is a judgment on the project, not a fact to look up.
- **Wheels for free-threaded Python** are skipped because the extensions have not been reviewed for it.
- **The `develop` branch** holds one unmerged commit from March 2021. It moves a class to `util.py` that does not exist
  any more, so the branch can be deleted.
- **CI cost.** Every pull request runs about 45 jobs. The notebook job and the wheel matrix could run only on
  `master` if that becomes a nuisance.

## 7. Tried without success

Written down so that nobody measures the same thing again without a new idea.

- **Tabu searches that exchange solutions** (December 2026). The processes of a tabu search work on their own; the best
  of their results is returned. Four ways to change that were simulated with equal numbers of iterations and the same
  seeds: workers that are behind restart from the best solution, and restarts from a solution between two members of a
  pool of good solutions, which was either shared or one for each worker. On 20 instances with 200 to 387 operations
  that nothing was tuned on, schedules became 0.06 % to 0.14 % shorter with about 10 seconds of search, and 0.02 % to
  0.16 % with about 60 seconds on 8 of them. The bar was 0.3 %, set before the runs. Not tried: more than four workers,
  a pool that keeps its members apart, and searches of many minutes.
