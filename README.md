# Job Shop Schedule Problem (JSSP)

[![CI](https://github.com/mcfadd/Job_Shop_Schedule_Problem/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/mcfadd/Job_Shop_Schedule_Problem/actions/workflows/ci.yml)
[![Wheels](https://github.com/mcfadd/Job_Shop_Schedule_Problem/actions/workflows/wheels.yml/badge.svg?branch=master)](https://github.com/mcfadd/Job_Shop_Schedule_Problem/actions/workflows/wheels.yml)
[![Documentation Status](https://readthedocs.org/projects/job-shop-schedule-problem/badge/?version=latest)](https://job-shop-schedule-problem.readthedocs.io/en/latest/?badge=latest)

#### Version 2.1.0 

JSSP is an optimization package for the Job Shop Schedule Problem.  
JSSP has two different optimization algorithms:  

- Parallel Tabu Search
- Genetic Algorithm

### Features 

1. Find near optimal solutions to flexible job shop schedule problems with sequence dependency setup times.
2. Use of [Cython](https://cython.org/) C extensions for fast execution of code.
3. Plot tabu search and/or genetic algorithm optimization using [Plotly](https://plotly.com/python/).
4. Create gantt charts using [Plotly](https://plotly.com/python/).
5. Create production schedule excel file.

For more information as well as examples, [read the docs](https://job-shop-schedule-problem.readthedocs.io/en/latest/).

## How to Install

JSSP requires Python 3.11 or newer and a C compiler, because the Cython extensions are compiled when the package is installed.

After cloning this repo, change directories to where `pyproject.toml` exists and run 
```bash
pip install .
```
JSSP is not on PyPI. To install it without cloning, point pip at this repository:
```bash
pip install git+https://github.com/mcfadd/Job_Shop_Schedule_Problem.git
```
If you get an error about `Python.h` not being found try installing [python3-dev](https://stackoverflow.com/questions/31002091/what-is-python-dev-package-used-for).
On Windows the compiler comes with the [Microsoft C++ Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/).

To work on JSSP, install it in editable mode instead. This compiles the `.pyx` files in place under `src/JSSP`, so edits to the Python code take effect without reinstalling:
```bash
pip install -e ".[test]"
pytest
```

## How to Use

After installation, JSSP can be imported as a normal python module.  
For examples on how to use JSSP see the jupyter notebooks in the [examples](https://github.com/mcfadd/Job_Shop_Schedule_Problem/tree/master/examples) folder or [see the docs](https://job-shop-schedule-problem.readthedocs.io/en/latest/examples.html).

The notebooks are stored without output. To run them, install [JupyterLab](https://jupyter.org/install) next to JSSP and open the `examples` folder:
```bash
pip install jupyterlab
jupyter lab examples
```

**Important Note**

Job-Tasks in [jobTasks.csv](https://github.com/mcfadd/Job_Shop_Schedule_Problem/blob/master/data/given_data/jobTasks.csv) and [sequenceDependencyMatrix.csv](https://github.com/mcfadd/Job_Shop_Schedule_Problem/blob/master/data/given_data/sequenceDependencyMatrix.csv) need to be in ascending order according to (job_id, task_id).  

### Example

The following example minimally demonstrates how to run parallel tabu search to find a solution to the problem instance in [data/given_data](https://github.com/mcfadd/Job_Shop_Schedule_Problem/tree/master/data/given_data).

```python
from JSSP.data import SpreadsheetData
from JSSP.solver import Solver


def main():
    # initialize data
    data = SpreadsheetData('data/given_data/sequenceDependencyMatrix.csv',
                           'data/given_data/machineRunSpeed.csv',
                           'data/given_data/jobTasks.csv')

    # run parallel Tabu Search
    solver = Solver(data)
    solution = solver.tabu_search_iter(iterations=500,
                                       num_processes=4,
                                       tabu_list_size=20,
                                       neighborhood_size=250)
    print(f'makespan = {solution.makespan:.0f} minutes')

    # create Schedule
    solution.create_schedule_xlsx_file('output/Schedule.xlsx')


# Tabu search runs in worker processes, which import this file again when they start.
# Without this guard the script fails on Windows, on macOS and on Python 3.14+.
if __name__ == '__main__':
    main()
```

Save it as a file in the root of this repo (the data paths are relative) and run it with `python`. It finishes in well under a minute.

**Flexible Job Shop**

To read in a flexible job shop problem instance from a .fjs file (see [data/fjs_data](https://github.com/mcfadd/Job_Shop_Schedule_Problem/tree/master/data/fjs_data)) do the following:
```python
from JSSP.data import FJSData

data = FJSData('data/fjs_data/Barnes/Barnes_mt10c1.fjs')
```

## How to Contribute

If you would like to contribute to this project please see [CONTRIBUTING.md](https://github.com/mcfadd/Job_Shop_Schedule_Problem/blob/master/CONTRIBUTING.md).

## License

JSSP is licensed under the [ISC License](https://github.com/mcfadd/Job_Shop_Schedule_Problem/blob/master/LICENSE):
```text
ISC License

Copyright (c) 2019, Matthew McFadden

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
```


