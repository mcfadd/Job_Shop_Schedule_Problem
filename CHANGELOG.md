# Changelog

Notable changes to JSSP. Versions follow [Semantic Versioning](https://semver.org/).

## Unreleased

### Changed

- The verbose output and the benchmark report show the selection method as `TOURNAMENT` instead of
  `_tournament_selection`.
- `GASelectionEnum` can no longer be subclassed, because Python does not allow extending an enum that has members.
  Pass your own selection function instead.

### Fixed

- `GASelectionEnum` had no members. `TOURNAMENT`, `FITNESS_PROPORTIONATE` and `RANDOM` are now real enum members that
  can be iterated, looked up by name and pickled. They can still be called like functions.
- A selection method without a `__name__`, such as a `functools.partial` object, raised an `AttributeError` with
  `verbose=True`.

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
