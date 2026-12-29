# Benchmark

How good are the schedules JSSP finds? This folder measures it on public instances with known answers.

## What is measured

The ten flexible job shop instances of Brandimarte (1993), `Mk01`–`Mk10` in [data/fjs_data/Brandimarte](../data/fjs_data/Brandimarte).
For every instance, tabu search and the genetic algorithm are each run several times, and the makespan of
the best schedule is compared with the best makespan known from the literature.

The reference values are in [best_known.json](best_known.json), together with where they come from. The instance
files in this repository were compared with the reference source's copies operation by operation and are identical.
Results of JSSP 2.2.0 and older were compared with older values, which were too high for Mk06 and Mk10: a gap in an old
version of this table is therefore smaller than the same makespan gives now.

## Rules the benchmark follows

- **Fixed work, not fixed time.** Both algorithms stop after a fixed number of iterations (the parameters are at the
  top of [run_benchmark.py](run_benchmark.py)), so the amount of search is the same on a fast, slow or busy machine.
- **Nothing is reported that was not checked.** `verify_schedule` in `run_benchmark.py` parses the instance file
  itself and rebuilds the schedule from the solution's operation list, without importing JSSP. A run is aborted,
  not recorded, if the schedule is infeasible, if its makespan differs from what JSSP reported, or if it is better
  than a proven lower bound.
- **The evidence is stored.** [results/brandimarte.json](results/brandimarte.json) holds every run and the complete
  best schedule per instance and algorithm, so anyone can re-check the reported makespans:
  `python benchmarks/run_benchmark.py --verify-only` needs nothing but Python.
- **The text is generated.** The table, the summary sentences and the figure captions in the main README are written
  by [make_report.py](make_report.py) from the results file. CI fails if they do not match it.

## Reproducing

From the root of the repository:

```bash
pip install -e ".[benchmark]"
python benchmarks/run_benchmark.py        # about 5 minutes; --instances Mk01 --runs 1 for a quick look
python benchmarks/make_report.py          # table, figures, README section
```

`make_report.py` exports the figures with [kaleido](https://github.com/plotly/Kaleido), which needs Chrome installed.

`run_benchmark.py` passes the seed of every run, which is stored in the results file, to the solver. The same version
of JSSP therefore repeats a run exactly, tabu search included. Expect different numbers from another version: the
algorithms are randomized, and a seed does not mean the same random choices in every version. JSSP 2.2.0 and older had
no seed parameter. The benchmark seeded the global random generators for them, which repeated the genetic algorithm
but not tabu search, whose worker processes seeded themselves.

## Limits of this benchmark

- One instance family, five runs each. It shows where the implementation stands, it is not a statistical study.
- The parameters are reasonable defaults, not tuned per instance.
- The reference values come from a secondary source that collects them from papers and solvers. It has no certificates for
  the lower bounds, and Mk10 is still open: a better schedule than the best known one may exist.
- Only makespan on standard flexible job shop instances is measured. Sequence dependent setup times, which
  JSSP also supports, are not part of these instances.
