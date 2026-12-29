# Contributing

Before suggesting a new change please see the [open issues](https://github.com/mcfadd/Job_Shop_Schedule_Problem/issues) and [open pull requests](https://github.com/mcfadd/Job_Shop_Schedule_Problem/pulls) for work that is already planned or in progress.

When contributing to this repository, discuss the change you wish to make via issue,
email, or pull request conversation.

[ROADMAP.md](https://github.com/mcfadd/Job_Shop_Schedule_Problem/blob/master/ROADMAP.md) lists known weaknesses and
improvements that would be welcome, each small enough for one pull request.
[CLAUDE.md](https://github.com/mcfadd/Job_Shop_Schedule_Problem/blob/master/CLAUDE.md) is written for AI coding agents,
but it is also the quickest overview of the code base, the commands and the pitfalls for a human contributor.

If you would like to become a collaborator so you have direct write access, contact the repository owner at mrfadd8@gmail.com

### Code of Conduct
We have a code of conduct for this project [here](https://github.com/mcfadd/Job_Shop_Schedule_Problem/blob/master/CODE_OF_CONDUCT.md).

### Pull Request Process

1. Create a fork of the repository
2. Make your changes to the fork
3. Create a pull request from the fork by following [this guide][fork pull request]

[fork pull request]:https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/proposing-changes-to-your-work-with-pull-requests/creating-a-pull-request-from-a-fork

### Versioning

JSSP is versioned using [Semantic Versioning 2.0.0](https://semver.org/).

Given a version number MAJOR.MINOR.PATCH, increment the:   

- MAJOR version when you make incompatible API changes,  
- MINOR version when you add functionality in a backwards compatible manner, and  
- PATCH version when you make backwards compatible bug fixes.   

Additional labels for pre-release and build metadata are available as extensions to the MAJOR.MINOR.PATCH format.  
    
### Releasing

When releasing a new version make sure to increment the versions in the following files:
- README.md
- pyproject.toml

and give the release its section in [CHANGELOG.md](https://github.com/mcfadd/Job_Shop_Schedule_Problem/blob/master/CHANGELOG.md).

To prepare a release create an annotated git tag with the name of the version (i.e. MAJOR.MINOR.PATCH) and push it.
The [Wheels workflow](https://github.com/mcfadd/Job_Shop_Schedule_Problem/actions/workflows/wheels.yml) then builds
and tests wheels for Linux, macOS and Windows plus a source distribution, and attaches them to a **draft** GitHub release.
Nothing is public until a maintainer reviews that draft and publishes it from the
[releases page](https://github.com/mcfadd/Job_Shop_Schedule_Problem/releases).

### Continuous Integration

Every pull request runs two GitHub Actions workflows:

- [CI](https://github.com/mcfadd/Job_Shop_Schedule_Problem/actions/workflows/ci.yml) lints the code with
  [ruff](https://docs.astral.sh/ruff/), checks that it is formatted with `ruff format`, checks the type annotations with
  [mypy](https://mypy.readthedocs.io/), and runs the unit and functional tests on
  Linux, macOS and Windows for every supported Python version, and once more with the oldest dependency versions that
  `pyproject.toml` allows. It also installs JSSP the way a user would and runs the python blocks and `jssp` commands in
  `README.md` and the docs, and every notebook in `examples/` (`python tools/check_examples.py`), so a change that
  breaks an example fails the build. One more job measures the coverage of the tests, Cython code included, and fails
  below the threshold in `pyproject.toml`. The table is in the summary of the run, the html report is one of its
  artifacts.
- [Wheels](https://github.com/mcfadd/Job_Shop_Schedule_Problem/actions/workflows/wheels.yml) builds a wheel for every
  supported platform with [cibuildwheel](https://cibuildwheel.pypa.io/) and runs the unit tests against each installed wheel.

To run the checks locally, install everything they need and see the command table in
[CLAUDE.md](https://github.com/mcfadd/Job_Shop_Schedule_Problem/blob/master/CLAUDE.md):

```bash
pip install -e ".[dev]"
ruff check .
ruff format .
mypy
pytest -n 3
```

To see which lines the tests miss, build the extensions with line tracing (`JSSP_LINETRACE=1 pip install -e ".[coverage]"`),
run `coverage erase`, `coverage run -m pytest -n 3`, `python tools/combine_coverage.py` and `coverage html`, and then
`pip install -e .` to get the fast extensions back. `coverage erase` deletes the data of a run that failed or was stopped,
which would otherwise be mixed into the next one. In PowerShell set the variable with `$env:JSSP_LINETRACE = '1'`, and
remove it with `Remove-Item Env:JSSP_LINETRACE` before the last step.
