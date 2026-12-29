import shutil
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

import pytest

from JSSP import Solver, benchmark_plotter


@pytest.fixture
def solver(csv_data):
    return Solver(csv_data)


def test_no_run(solver, tmp_path):
    with pytest.raises(UserWarning) as exc_info:
        solver.output_benchmark_results(tmp_path / 'benchmark')

    assert str(exc_info.value) == (
        'There are no benchmark results to show: tabu search has not finished a run, the genetic algorithm has not '
        'finished a run. Run one of them with benchmark=True first.'
    )


def test_no_benchmark_run(solver, tmp_path):
    solver.genetic_algorithm_iter(1)
    solver.tabu_search_iter(1)

    with pytest.raises(UserWarning) as exc_info:
        solver.output_benchmark_results(tmp_path / 'benchmark')

    assert str(exc_info.value) == (
        'There are no benchmark results to show: tabu search ran with benchmark=False, the genetic algorithm ran with '
        'benchmark=False. Run one of them with benchmark=True first.'
    )


@pytest.mark.parametrize(
    'ga_options, ts_options',
    [
        pytest.param({'benchmark': True}, None, id='ga_benchmark-ts_None'),
        pytest.param(None, {'benchmark': True}, id='ts_benchmark-ga_None'),
        pytest.param({'benchmark': True}, {}, id='ga_benchmark-ts_not_None'),
        pytest.param({}, {'benchmark': True}, id='ts_benchmark-ga_not_None'),
    ],
)
def test_output_benchmark_results(solver, tmp_path, ga_options, ts_options):
    output_dir = tmp_path / 'benchmark'
    assert not output_dir.exists()

    if ga_options is not None:
        solver.genetic_algorithm_iter(1, **ga_options)
    if ts_options is not None:
        solver.tabu_search_iter(1, **ts_options)
    solver.output_benchmark_results(output_dir, auto_open=False)

    assert output_dir.exists()
    shutil.rmtree(output_dir)  # fails on Windows if the package left a file open


def test_report_opens_in_the_browser_unless_told_otherwise(benchmark_solver, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(benchmark_plotter.webbrowser, 'open', opened.append)

    # a browser would cut the address at the #
    folder = tmp_path / 'benchmark #1 100%'
    benchmark_solver.output_benchmark_results(folder, title='Two short runs')

    (url,) = opened
    parts = urlsplit(url)
    assert (parts.scheme, parts.netloc, parts.fragment) == ('file', '', '')
    report = Path(url2pathname(parts.path))
    assert report == (folder / 'index.html').resolve()
    assert '<title>Two short runs</title>' in report.read_text(encoding='utf-8')
