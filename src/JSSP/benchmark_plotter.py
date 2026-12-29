import datetime
import math
import statistics
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TypeAlias

import numpy as np
import numpy.typing as npt
import plotly.graph_objs as go
from jinja2 import Environment, PackageLoader
from plotly.offline import iplot, plot

from ._types import IncludePlotlyjs, StrPath
from .exception import NoBenchmarkResultsException
from .genetic_algorithm import GeneticAlgorithmAgent
from .solution._schedule_creator import _JOB_COLORS
from .tabu_search import TabuSearchAgent
from .util import check_include_plotlyjs

template_env = Environment(loader=PackageLoader('JSSP', 'templates'), autoescape=True)

benchmark_template = 'benchmark.html'

# Most points of the trace of a tabu search in a plot. A search makes tens of thousands of iterations per second, and a
# plot with millions of points takes a browser minutes to open, if it opens.
MAX_POINTS_PER_TRACE = 2000

# Most points of the line that shows the mean of a series. The values go up and down from one iteration to the next, and
# only smooth lines of several searches can be told apart.
MAX_POINTS_PER_MEAN = 100

# Colors of the searches, the same in all plots. The colors of the Gantt chart can be told apart with a color vision
# deficiency, the blue and the purple of plotly cannot.
_TRACE_COLORS = [color for color, _ in _JOB_COLORS]

# plotly takes a dict for the layout of a figure
_Layout: TypeAlias = dict[str, Any]

# iterations and values of a trace
_Points: TypeAlias = tuple[npt.NDArray[Any], npt.NDArray[Any]]


def _select_agents(
    ts_agent_list: Sequence[TabuSearchAgent] | None, ga_agent: GeneticAlgorithmAgent | None
) -> tuple[Sequence[TabuSearchAgent] | None, GeneticAlgorithmAgent | None]:
    """
    Selects the agents that have benchmark results.

    :type ts_agent_list: [TabuSearchAgent]
    :param ts_agent_list: list of TabuSearchAgent instances, or None

    :type ga_agent: GeneticAlgorithmAgent
    :param ga_agent: GeneticAlgorithmAgent instance, or None

    :rtype: ([TabuSearchAgent], GeneticAlgorithmAgent)
    :returns: the parameters, with None for an algorithm that has no benchmark results

    :raise: NoBenchmarkResultsException if neither algorithm has benchmark results
    """

    def get_reason_against(agents: Sequence[TabuSearchAgent] | Sequence[GeneticAlgorithmAgent] | None) -> str | None:
        # Solver keeps the agent of a genetic algorithm that was interrupted, e.g. by Ctrl-C in a notebook
        if not agents or any(agent.best_solution is None for agent in agents):
            return 'has not finished a run'
        if not all(agent.benchmark for agent in agents):
            return 'ran with benchmark=False'
        return None

    ts_reason = get_reason_against(ts_agent_list)
    ga_reason = get_reason_against(None if ga_agent is None else [ga_agent])
    if ts_reason and ga_reason:
        raise NoBenchmarkResultsException(
            f'There are no benchmark results to show: tabu search {ts_reason}, the genetic algorithm {ga_reason}. '
            'Run one of them with benchmark=True first.'
        )
    return None if ts_reason else ts_agent_list, None if ga_reason else ga_agent


def iplot_benchmark_results(
    ts_agent_list: Sequence[TabuSearchAgent] | None = None, ga_agent: GeneticAlgorithmAgent | None = None
) -> None:
    """
    Plots the benchmark results in an ipython notebook.

    :type ts_agent_list: [TabuSearchAgent]
    :param ts_agent_list: list of TabuSearchAgent instances to plot the benchmark results for

    :type ga_agent: GeneticAlgorithmAgent
    :param ga_agent: GeneticAlgorithmAgent to plot the results for

    :returns: None

    :raise: NoBenchmarkResultsException if neither algorithm has benchmark results
    """
    ts_agent_list, ga_agent = _select_agents(ts_agent_list, ga_agent)

    if ts_agent_list is not None:
        best_makespans_per_ts_agent = []
        iterations_per_ts_agent = []
        for ts_agent in ts_agent_list:
            best_makespans_per_ts_agent.append(ts_agent.min_makespan_coordinates[1])
            iterations_per_ts_agent.append(ts_agent.benchmark_iterations)

        # create traces for plots
        makespans_traces, makespans_layout, nh_sizes_traces, nh_sizes_layout, tl_sizes_traces, tl_sizes_layout = (
            _make_ts_traces(ts_agent_list)
        )

        # create plots
        iplot(dict(data=makespans_traces, layout=makespans_layout))
        iplot(dict(data=nh_sizes_traces, layout=nh_sizes_layout))
        iplot(dict(data=tl_sizes_traces, layout=tl_sizes_layout))
        best_solution = min([ts_agent.best_solution for ts_agent in ts_agent_list])
        iplot(best_solution.create_gantt_chart_figure(continuous=True))

    if ga_agent is not None:
        # create traces for plot
        makespans_traces, makespans_layout = _make_ga_traces(ga_agent)

        # create plot
        iplot(dict(data=makespans_traces, layout=makespans_layout))
        iplot(ga_agent.best_solution.create_gantt_chart_figure(continuous=True))


def output_benchmark_results(
    output_dir: StrPath,
    ts_agent_list: Sequence[TabuSearchAgent] | None = None,
    ga_agent: GeneticAlgorithmAgent | None = None,
    title: str | None = None,
    auto_open: bool = True,
    include_plotlyjs: IncludePlotlyjs = True,
) -> None:
    """
    Outputs html files containing benchmark results in the output directory specified.

    :type ts_agent_list: [TabuSearchAgent]
    :param ts_agent_list: list of TabuSearchAgent instances to output the benchmark results for

    :type ga_agent: GeneticAlgorithmAgent
    :param ga_agent: GeneticAlgorithmAgent instance to output the benchmark results for

    :type output_dir: Path | str
    :param output_dir: path to the output directory to place the html files into

    :type title: str
    :param title: name of the benchmark run, default to current datetime

    :type auto_open: bool
    :param auto_open: if true the benchmark output is automatically opened in a browser

    :type include_plotlyjs: bool | str
    :param include_plotlyjs: True, 'cdn' or 'directory', see Solver.output_benchmark_results

    :returns: None

    :raise: NoBenchmarkResultsException if neither algorithm has benchmark results
    :raise: ValueError if include_plotlyjs has another value
    """
    check_include_plotlyjs(include_plotlyjs)
    ts_agent_list, ga_agent = _select_agents(ts_agent_list, ga_agent)

    if title is None:
        title = 'Benchmark Run {}'.format(datetime.datetime.now().strftime('%Y-%m-%d %H:%M'))

    output_dir = Path(output_dir)

    if not output_dir.exists():
        output_dir.mkdir(parents=True)

    def compute_stats(lst: Sequence[float]) -> dict[str, int]:
        return {
            'min': round(min(lst)),
            'median': round(statistics.median(lst)),
            'max': round(max(lst)),
            'std': round(statistics.stdev(lst)) if len(lst) > 1 else 0,
            'var': round(statistics.variance(lst)) if len(lst) > 1 else 0,
            'mean': round(statistics.mean(lst)),
        }

    # tabu search results
    if ts_agent_list is not None:
        _create_ts_plots(ts_agent_list, output_dir, include_plotlyjs)
        ts_result_makespans = []
        ts_initial_makespans = []
        ts_iterations = []
        for ts_agent in ts_agent_list:
            ts_result_makespans.append(ts_agent.best_solution.makespan)
            ts_initial_makespans.append(ts_agent.initial_solution.makespan)
            ts_iterations.append(ts_agent.benchmark_iterations)

        ts_result_makespans_stats = compute_stats(ts_result_makespans)
        ts_initial_makespans_stats = compute_stats(ts_initial_makespans)
        ts_iterations_stats = compute_stats(ts_iterations)

    else:
        ts_result_makespans_stats = None
        ts_initial_makespans_stats = None
        ts_iterations_stats = None

    # genetic algorithm results
    if ga_agent is not None:
        _create_ga_plots(ga_agent, output_dir, include_plotlyjs)
        ga_initial_makespans = [sol.makespan for sol in ga_agent.initial_population]
        ga_result_makespans = [sol.makespan for sol in ga_agent.result_population]

        ga_initial_makespans_stats = compute_stats(ga_initial_makespans)
        ga_result_makespans_stats = compute_stats(ga_result_makespans)

    else:
        ga_initial_makespans_stats = None
        ga_result_makespans_stats = None

    # render template
    template = template_env.get_template(benchmark_template)
    rendered_template = template.render(
        title=title,
        ts_agent_list=ts_agent_list,
        ts_initial_makespans_stats=ts_initial_makespans_stats,
        ts_result_makespans_stats=ts_result_makespans_stats,
        iterations_per_ts_agent_stats=ts_iterations_stats,
        max_points_per_ts_trace=MAX_POINTS_PER_TRACE,
        ga_agent=ga_agent,
        ga_initial_makespans_stats=ga_initial_makespans_stats,
        ga_result_makespans_stats=ga_result_makespans_stats,
    )

    # create index.html in the encoding that the template declares
    with open(output_dir / 'index.html', 'w', encoding='utf-8') as output_file:
        output_file.write(rendered_template)

    if auto_open:
        webbrowser.open((output_dir.resolve() / 'index.html').as_uri())


def _create_ts_plots(
    ts_agent_list: Sequence[TabuSearchAgent], output_directory: Path, include_plotlyjs: IncludePlotlyjs
) -> None:
    """
    Formats TS benchmark results in an html file & creates plots (html files).

    :type ts_agent_list: [TabuSearchAgent]
    :param ts_agent_list: list of TabuSearchAgent instances to output the benchmark results for

    :type output_directory: Path
    :param output_directory: path to the directory to place the html files containing plots into

    :type include_plotlyjs: bool | str
    :param include_plotlyjs: True, 'cdn' or 'directory', see Solver.output_benchmark_results

    :rtype: str
    :returns: html containing benchmark results
    """

    # create traces for plots
    makespans_traces, makespans_layout, nh_sizes_traces, nh_sizes_layout, tl_sizes_traces, tl_sizes_layout = (
        _make_ts_traces(ts_agent_list)
    )

    # create plots
    plot(
        dict(data=makespans_traces, layout=makespans_layout),
        filename=str(output_directory / 'ts_makespans.html'),
        auto_open=False,
        include_plotlyjs=include_plotlyjs,
    )
    plot(
        dict(data=nh_sizes_traces, layout=nh_sizes_layout),
        filename=str(output_directory / 'neighborhood_sizes.html'),
        auto_open=False,
        include_plotlyjs=include_plotlyjs,
    )
    plot(
        dict(data=tl_sizes_traces, layout=tl_sizes_layout),
        filename=str(output_directory / 'tabu_list_sizes.html'),
        auto_open=False,
        include_plotlyjs=include_plotlyjs,
    )

    # create schedule
    best_solution = min([ts_agent.best_solution for ts_agent in ts_agent_list])
    best_solution.create_schedule_xlsx_file(str(output_directory / 'ts_schedule'), continuous=True)
    plot(
        best_solution.create_gantt_chart_figure(continuous=True),
        filename=str(output_directory / 'ts_gantt_chart.html'),
        auto_open=False,
        include_plotlyjs=include_plotlyjs,
    )


def _create_ga_plots(
    ga_agent: GeneticAlgorithmAgent, output_directory: Path, include_plotlyjs: IncludePlotlyjs
) -> None:
    """
    Formats GA benchmark results in an html file & creates plots (html files).

    :type ga_agent: GeneticAlgorithmAgent
    :param ga_agent: GeneticAlgorithmAgent instance to output the benchmark results for

    :type output_directory: Path
    :param output_directory: path to the directory to place the html files containing plots

    :type include_plotlyjs: bool | str
    :param include_plotlyjs: True, 'cdn' or 'directory', see Solver.output_benchmark_results

    :rtype: str
    :returns: html containing benchmark results
    """

    # create trace for plot
    makespans_traces, makespans_layout = _make_ga_traces(ga_agent)

    # create plot
    plot(
        dict(data=makespans_traces, layout=makespans_layout),
        filename=str(output_directory / 'ga_makespans.html'),
        auto_open=False,
        include_plotlyjs=include_plotlyjs,
    )

    # create schedule
    ga_agent.best_solution.create_schedule_xlsx_file(str(output_directory / 'ga_schedule'), continuous=True)
    plot(
        ga_agent.best_solution.create_gantt_chart_figure(continuous=True),
        filename=str(output_directory / 'ga_gantt_chart.html'),
        auto_open=False,
        include_plotlyjs=include_plotlyjs,
    )


def _make_ts_traces(
    ts_agent_list: Sequence[TabuSearchAgent],
) -> tuple[list[go.Scatter], _Layout, list[go.Scatter], _Layout, list[go.Scatter], _Layout]:
    """
    Makes and returns traces and layouts of the benchmark results of the TabuSearchAgent instances in ts_agent_list.

    :type ts_agent_list: [TabuSearchAgent]
    :param ts_agent_list: list of TabuSearchAgent instances to make traces and layouts for

    :rtype: [trace, layout]
    :returns: list of traces and layouts
    """
    makespans, evaluations, tabu_moves = [], [], []
    for ts_agent in ts_agent_list:
        makespans.append((_thin_out(ts_agent.seed_solution_makespan_v_iter), _get_best_so_far(ts_agent)))
        evaluations.append(
            (_thin_out(ts_agent.neighborhood_size_v_iter), _get_means(ts_agent.neighborhood_size_v_iter))
        )
        tabu_moves.append((_thin_out(ts_agent.tabu_size_v_iter), _get_means(ts_agent.tabu_size_v_iter)))

    makespans_traces = _make_pale_and_strong_traces(makespans, strong_shape='hv')
    nh_sizes_traces = _make_pale_and_strong_traces(evaluations)
    tl_sizes_traces = _make_pale_and_strong_traces(tabu_moves)

    # the last trace, so that the lines do not hide it
    makespans_traces.append(
        go.Scatter(
            x=[ts_agent.min_makespan_coordinates[0] for ts_agent in ts_agent_list],
            y=[ts_agent.min_makespan_coordinates[1] for ts_agent in ts_agent_list],
            mode='markers',
            marker=dict(size=9, color=_get_colors(len(ts_agent_list)), line=dict(width=1.5, color='black')),
            name='best makespans',
        )
    )

    # create layouts for plots
    iterations = max(ts_agent.benchmark_iterations for ts_agent in ts_agent_list)
    pale = 'every iteration'
    if iterations > MAX_POINTS_PER_TRACE:
        # two points per stretch, see _thin_out
        pale = f'lowest and highest of about {math.ceil(2 * iterations / MAX_POINTS_PER_TRACE)} iterations'
    note = ''
    if iterations > MAX_POINTS_PER_MEAN:
        mean = f'mean of about {math.ceil(iterations / MAX_POINTS_PER_MEAN)} iterations'
        note = f'<br><sub>line: {mean}; pale: {pale}</sub>'

    makespans_layout: _Layout = dict(
        title=f'Makespan vs Iteration<br><sub>line: best so far; pale: current solution, {pale}</sub>',
        xaxis=dict(title='Iteration'),
        yaxis=dict(title='Makespans (minutes)'),
    )
    makespans_range = _get_makespans_range(ts_agent_list)
    if makespans_range is not None:
        makespans_layout['title'] += '<br><sub>the first iterations are higher, double-click to see them</sub>'
        makespans_layout['margin'] = dict(t=130)
        makespans_layout['yaxis']['range'] = makespans_range
    nh_sizes_layout = dict(
        title='Evaluations vs Iteration' + note,
        xaxis=dict(title='Iteration'),
        yaxis=dict(title='Evaluations in the iteration (at most neighborhood size)'),
    )
    tl_sizes_layout = dict(
        title='Tabu moves vs Iteration' + note,
        xaxis=dict(title='Iteration'),
        yaxis=dict(title='Moves that are tabu after the iteration'),
    )

    return makespans_traces, makespans_layout, nh_sizes_traces, nh_sizes_layout, tl_sizes_traces, tl_sizes_layout


def _get_colors(number_of_searches: int) -> list[str]:
    """
    Gets a color for every search. They repeat if there are more than eight searches.
    """
    return [_TRACE_COLORS[i % len(_TRACE_COLORS)] for i in range(number_of_searches)]


def _make_pale_and_strong_traces(
    points_per_search: Sequence[tuple[_Points, _Points]], strong_shape: str = 'linear'
) -> list[go.Scatter]:
    """
    Makes two traces per search in the same color: a pale one with the values of the iterations, and a line that can be
    followed when many iterations are close together. A click on a search in the legend hides or shows both.

    :type points_per_search: [((nparray, nparray), (nparray, nparray))]
    :param points_per_search: iterations and values of the pale trace, then those of the line, for every search

    :type strong_shape: str
    :param strong_shape: how plotly connects the points of the lines

    :rtype: [go.Scatter]
    :returns: all pale traces, then all lines, so that no line is covered by the values of another search
    """
    colors = _get_colors(len(points_per_search))
    pale_traces, strong_traces = [], []
    for i, ((x, y), (strong_x, strong_y)) in enumerate(points_per_search):
        name = f'TS trace {i}'
        # no line goes through a single point, so a search of one iteration needs markers to be visible
        shared = dict(mode='lines' if len(x) > 1 else 'lines+markers', name=name, legendgroup=name)
        pale_traces.append(
            go.Scatter(x=x, y=y, line=dict(width=1, color=colors[i]), opacity=0.35, showlegend=False, **shared)
        )
        strong_traces.append(
            go.Scatter(x=strong_x, y=strong_y, line=dict(width=2, color=colors[i], shape=strong_shape), **shared)
        )
    return pale_traces + strong_traces


def _get_best_so_far(ts_agent: TabuSearchAgent) -> _Points:
    """
    Gets the lowest makespan that a search has seen up to every iteration, the initial solution included.

    :type ts_agent: TabuSearchAgent
    :param ts_agent: TabuSearchAgent instance with benchmark results

    :rtype: (nparray, nparray)
    :returns: the first and the last iteration and those with a new best makespan, at most MAX_POINTS_PER_TRACE of
        them, and the makespans
    """
    best = np.minimum(ts_agent.seed_solution_makespan_v_iter, ts_agent.initial_solution.makespan)
    iterations, best = _thin_out(np.minimum.accumulate(best))
    is_new = np.ones(len(best), dtype=bool)
    is_new[1:-1] = best[1:-1] < best[:-2]
    return iterations[is_new], best[is_new]


def _get_means(series: npt.ArrayLike, max_points: int = MAX_POINTS_PER_MEAN) -> _Points:
    """
    Cuts a series into stretches of about the same length and gets the mean of each of them.

    :type series: sequence
    :param series: one value per iteration

    :type max_points: int
    :param max_points: most stretches to make

    :rtype: (nparray, nparray)
    :returns: the iteration in the middle of every stretch, counted from 0, and the means
    """
    values = np.asarray(series, dtype=float)
    if len(values) <= max_points:
        return np.arange(len(values)), values

    edges = np.linspace(0, len(values), max_points + 1).astype(np.int64)
    return (edges[:-1] + edges[1:] - 1) / 2, np.add.reduceat(values, edges[:-1]) / np.diff(edges)


def _get_makespans_range(ts_agent_list: Sequence[TabuSearchAgent]) -> list[float] | None:
    """
    Gets the makespans that the plot shows when it is opened.

    A search starts far above the makespans that it spends most of its time with, and an axis for all of them flattens
    these to a line. So the axis ends at the highest makespan after the first tenth of the iterations, if everything
    above that would take more than half of the height.

    :type ts_agent_list: [TabuSearchAgent]
    :param ts_agent_list: list of TabuSearchAgent instances with benchmark results

    :rtype: [float]
    :returns: lowest and highest value of the axis, or None if everything fits
    """
    all_series = [np.asarray(ts_agent.seed_solution_makespan_v_iter) for ts_agent in ts_agent_list]
    all_series = [series for series in all_series if len(series) > 0]
    if not all_series:
        return None

    lowest = min(ts_agent.min_makespan_coordinates[1] for ts_agent in ts_agent_list)
    highest = max(series.max() for series in all_series)
    highest_later = max(series[len(series) // 10 :].max() for series in all_series)
    if highest - lowest <= 2 * (highest_later - lowest):
        return None
    # if the makespan did not change any more there is only a line to show
    margin = 0.05 * ((highest_later - lowest) or (highest - lowest))
    return [lowest - margin, highest_later + margin]


def _thin_out(
    series: npt.ArrayLike, max_points: int = MAX_POINTS_PER_TRACE
) -> tuple[npt.NDArray[np.integer], npt.NDArray[Any]]:
    """
    Picks the points of a series to plot, if it has more than max_points.

    The series is cut into stretches of the same length. Of every stretch the first lowest and the first highest value
    are kept, so that the plot shows every minimum and how far the values spread, and so are the first and the last
    value of the series.

    :type series: sequence
    :param series: one value per iteration

    :type max_points: int
    :param max_points: most points to keep

    :rtype: (nparray, nparray)
    :returns: the iterations that are kept, counted from 0, and their values
    """
    values = np.asarray(series)
    if len(values) <= max_points:
        return np.arange(len(values)), values

    kept = {0, len(values) - 1}
    edges = np.linspace(0, len(values), max(1, (max_points - 2) // 2) + 1).astype(np.int64)
    for start, end in zip(edges[:-1], edges[1:], strict=True):
        kept.add(int(start + np.argmin(values[start:end])))
        kept.add(int(start + np.argmax(values[start:end])))
    iterations = np.array(sorted(kept))
    return iterations, values[iterations]


def _make_ga_traces(ga_agent: GeneticAlgorithmAgent) -> tuple[list[go.Scatter], _Layout]:
    """
    Makes and returns traces and layouts of the benchmark results of ga_agent.

    :type ga_agent: GeneticAlgorithmAgent
    :param ga_agent: GeneticAlgorithmAgent instance to make traces and layouts for

    :rtype: (trace, layout)
    :returns: tuple containing (trace, layout)
    """
    # create traces for plot
    makespans_traces = [
        go.Scatter(
            x=[ga_agent.min_makespan_coordinates[0]],
            y=[ga_agent.min_makespan_coordinates[1]],
            mode='markers',
            name='best makespan',
        ),
        go.Scatter(
            x=list(range(ga_agent.benchmark_iterations)),
            y=ga_agent.best_solution_makespan_v_iter,
            name='Best makespan trace',
        ),
        go.Scatter(
            x=list(range(ga_agent.benchmark_iterations)),
            y=ga_agent.avg_population_makespan_v_iter,
            name='Avg population makespan',
        ),
    ]

    # create layouts for plot
    makespans_layout: _Layout = dict(
        title='Makespans vs Iterations', xaxis=dict(title='Iteration'), yaxis=dict(title='Makespans (minutes)')
    )

    return makespans_traces, makespans_layout
