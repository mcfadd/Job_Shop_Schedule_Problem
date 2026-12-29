"""
Tests Solution.create_gantt_chart_figure, which returns the gantt chart as a plotly figure, and that the benchmark
report and benchmarks/make_report.py draw their gantt charts with it.

What the figure shows is tested in test_create_schedule.py, test_working_hours.py and test_gantt_chart_readability.py.
"""

import datetime
import importlib.util
import inspect
import json
import webbrowser

import plotly.graph_objects as go
import pytest

from JSSP import benchmark_plotter
from JSSP.solution import Solution, _schedule_creator
from tests.util import project_root

START_DATE = datetime.date(2026, 12, 30)


@pytest.fixture
def solution(csv_data_solution_factory):
    return csv_data_solution_factory.get_solution()


@pytest.fixture
def returned_figures(monkeypatch):
    """
    Lists (solution, parameters, figure) for every call of Solution.create_gantt_chart_figure.
    """
    calls = []
    original = Solution.create_gantt_chart_figure

    def create_gantt_chart_figure(self, **kwargs):
        figure = original(self, **kwargs)
        calls.append((self, kwargs, figure))
        return figure

    monkeypatch.setattr(Solution, 'create_gantt_chart_figure', create_gantt_chart_figure)
    return calls


@pytest.mark.parametrize(
    'options',
    [
        pytest.param({}, id='defaults'),
        pytest.param({'continuous': True}, id='continuous'),
        pytest.param(
            {'title': 'Night shift', 'start_time': datetime.time(22), 'end_time': datetime.time(6)}, id='night-shift'
        ),
    ],
)
def test_same_chart_as_html_file_and_notebook(solution, tmp_path, monkeypatch, options):
    figure = solution.create_gantt_chart_figure(start_date=START_DATE, **options)
    assert isinstance(figure, go.Figure)

    drawn = []
    monkeypatch.setattr(_schedule_creator, 'plot', lambda fig, **kwargs: drawn.append(fig))
    monkeypatch.setattr(_schedule_creator, 'iplot', lambda fig, **kwargs: drawn.append(fig))
    solution.create_gantt_chart_html_file(tmp_path / 'chart.html', start_date=START_DATE, **options)
    solution.iplot_gantt_chart(start_date=START_DATE, **options)

    assert drawn == [figure, figure]


def test_same_defaults_as_html_file():
    parameters = inspect.signature(Solution.create_gantt_chart_figure).parameters
    assert list(parameters) == [
        'self',
        'title',
        'start_date',
        'start_time',
        'end_time',
        'continuous',
        'highlight_jobs',
    ]

    html_file_parameters = inspect.signature(Solution.create_gantt_chart_html_file).parameters
    for name, parameter in parameters.items():
        assert parameter.default == html_file_parameters[name].default, name


def test_figure_is_neither_saved_nor_shown(solution, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(webbrowser, 'open', opened.append)
    monkeypatch.chdir(tmp_path)

    solution.create_gantt_chart_figure()

    assert not opened
    assert not list(tmp_path.iterdir())


def test_restyling_a_figure_leaves_the_next_one_alone(solution):
    figure = solution.create_gantt_chart_figure(title='first', start_date=START_DATE)
    figure.update_layout(title='restyled', bargap=0.9)
    figure.update_traces(marker_color='black')

    next_figure = solution.create_gantt_chart_figure(title='first', start_date=START_DATE)
    assert next_figure.layout.title.text == 'first'
    assert next_figure.layout.bargap != 0.9
    assert all(trace.marker.color != 'black' for trace in next_figure.data)


def test_benchmark_report_uses_the_figure(benchmark_solver, tmp_path, monkeypatch, returned_figures):
    written = {}
    monkeypatch.setattr(
        benchmark_plotter, 'plot', lambda figure, filename, **kwargs: written.update({filename: figure})
    )
    benchmark_solver.output_benchmark_results(tmp_path, auto_open=False)

    best_ts_solution = min(agent.best_solution for agent in benchmark_solver.ts_agent_list)
    (ts_solution, ts_parameters, ts_figure), (ga_solution, ga_parameters, ga_figure) = returned_figures
    assert ts_solution is best_ts_solution
    assert ga_solution is benchmark_solver.ga_agent.best_solution
    assert ts_parameters == ga_parameters == {'continuous': True}
    assert written[str(tmp_path / 'ts_gantt_chart.html')] is ts_figure
    assert written[str(tmp_path / 'ga_gantt_chart.html')] is ga_figure


def test_benchmark_report_in_notebook_uses_the_figure(benchmark_solver, monkeypatch, returned_figures):
    shown = []
    monkeypatch.setattr(benchmark_plotter, 'iplot', shown.append)
    benchmark_solver.iplot_benchmark_results()

    best_ts_solution = min(agent.best_solution for agent in benchmark_solver.ts_agent_list)
    (ts_solution, ts_parameters, ts_figure), (ga_solution, ga_parameters, ga_figure) = returned_figures
    assert ts_solution is best_ts_solution
    assert ga_solution is benchmark_solver.ga_agent.best_solution
    assert ts_parameters == ga_parameters == {'continuous': True}
    # three plots and the gantt chart of tabu search, then one plot and the gantt chart of the genetic algorithm
    assert len(shown) == 6
    assert shown[3] is ts_figure
    assert shown[5] is ga_figure


def test_make_report_uses_the_figure(tmp_path, monkeypatch, returned_figures):
    # benchmarks/ is a folder of scripts, not a package, so the module is loaded from its path
    spec = importlib.util.spec_from_file_location('make_report', project_root / 'benchmarks' / 'make_report.py')
    make_report = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(make_report)

    # the export needs kaleido and Chrome, so only the figure that would be exported is checked
    exported = {}
    monkeypatch.setattr(go.Figure, 'write_image', lambda self, path, **kwargs: exported.update({path: self}))
    monkeypatch.setattr(make_report, 'RESULTS_DIR', tmp_path)

    make_report.write_gantt_figure(json.loads(make_report.RESULTS_FILE.read_text(encoding='utf-8')))

    ((_, _, figure),) = returned_figures
    assert exported == {tmp_path / 'mk08_gantt.png': figure}
    # every operation is drawn as two bars: its setup and its run
    assert sum(len(trace.y) for trace in figure.data) == 2 * 225
